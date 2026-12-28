# Notion Integration — Build Guide & Gotchas

A focused, reusable writeup of how to integrate a **read-only Notion database**
into an app, distilled from a working build. Drop this into a chat as context
for wiring up Notion in another tool. Language-agnostic in spirit; code samples
are Python + `requests`, but the patterns port anywhere.

Scope: **reading** a Notion database (statuses, assignments, metadata) and
cross-referencing it with local state. The app never writes back — all editing
happens in Notion itself.

---

## 0. The mental model

- One **internal integration** (token) + one **database id**.
- Query the database, parse each row's properties by type, and build an **index
  keyed by whatever you join on** (an id/code in a title property).
- Treat Notion as **read-only source of truth for status**; keep your own
  side (filesystem/db) as the source of truth for "what exists."

---

## 1. The two setup gotchas that will cost you an hour (design for them up front)

### 1a. Users paste a URL, not an ID
Notion's "Copy link" gives something like
`https://www.notion.so/<32-hex>?v=<view-32-hex>` (or `app.notion.com/p/<id>?v=…`).
People paste the whole thing into your "database id" field and every API call
400s with `invalid_request_url`.

**Fix — normalize any input to the bare 32-char id.** The database id is in the
*path*; the `?v=…` view id is *also* 32 hex, so drop the query string first.

```python
import re
def normalize_database_id(raw: str) -> str:
    raw = raw.strip()
    path = raw.split("?", 1)[0]                      # drop query (view id lives there)
    ids = re.findall(r"[0-9a-fA-F]{32}", path.replace("-", ""))
    return ids[-1].lower() if ids else raw           # also handles dashed UUIDs
```

Apply it both when saving settings and inside the client, so any form works.

### 1b. The integration must be *shared with* the database
A **valid token** still returns `404 "Could not find database … Make sure the
relevant pages and databases are shared with your integration"` until the user
adds the integration to that database. This is a manual step in Notion the user
must do; you can't script it:

> Open the database as a full page → **•••** → **Connections** → **+ Add
> connections** → pick the integration → **confirm** the access dialog.

Watch for: (a) they connected a *linked view* instead of the source database;
(b) the database is in a different **workspace** than the integration;
(c) they missed the confirm dialog.

---

## 2. Auth & headers

- Use an **internal integration token**. Never hardcode it — load from an env
  var or a gitignored local config file (chmod 600). Env should win over file.
- Every request needs:
  - `Authorization: Bearer <token>`
  - `Notion-Version: 2022-06-28` (pin a version; newer versions changed
    databases to have "data sources")
  - `Content-Type: application/json` for POSTs.

---

## 3. Querying (with pagination)

`POST /v1/databases/{id}/query`, page through `has_more` / `next_cursor`:

```python
def query_all(session, database_id, timeout=20):
    results, payload = [], {"page_size": 100}
    url = f"https://api.notion.com/v1/databases/{database_id}/query"
    while True:
        resp = session.post(url, json=payload, timeout=timeout)
        if resp.status_code != 200:
            raise NotionError(error_message(resp))   # see §7
        data = resp.json()
        results.extend(data.get("results", []))
        if not data.get("has_more"):
            return results
        payload["start_cursor"] = data["next_cursor"]
```

---

## 4. Parse properties BY TYPE (they all differ)

Each property is `{"type": "...", "<type>": <payload>}`. Handle the types you
use with one helper:

```python
def plain_text(prop: dict):
    if not prop: return None
    t = prop.get("type")
    if t in ("title", "rich_text"):
        return "".join(p.get("plain_text", "") for p in (prop.get(t) or [])).strip() or None
    if t == "select":  return (prop.get("select")  or {}).get("name")
    if t == "status":  return (prop.get("status")  or {}).get("name")
    if t == "checkbox":return "true" if prop.get("checkbox") else "false"
    return None

def checkbox(prop): return bool(prop and prop.get("type") == "checkbox" and prop.get("checkbox"))
```

Note `select` vs `status` are different property types with the same shape —
a "Status" column is type `status`, not `select`.

---

## 5. The real schema NEVER matches the spec — make field names config

Do not hardcode property names in logic. Put them in one config object so a
rename is a one-line change (this happened repeatedly on the real build — e.g. a
column got renamed mid-project). Example field map:

```python
@dataclass
class NotionFieldMap:
    id_prop: str = "Shot#"                 # the title property you join on
    assignment_prop: str = "BG"            # some rich_text / select value
    flag_prop: str = "BG_animation"        # a checkbox
    status_prop: str = "READY FOR COMP"    # a status column
    status_ready_value: str = "Done"       # which value means "ready"
    secondary_status_prop: str = "AE_COMP" # another status column
    id_regex: str = r"^(?:PREFIX_)?(?P<key>[A-Z]\d{5})(?P<sub>[A-Z])?$"
    multi_separator: str = ","
```

Real-world surprises to expect and handle:

- **Title includes a prefix** you didn't expect (e.g. `SH_A00016`, not
  `A00016`) — parse leniently and strip it to your join key.
- **A "single value" field holds several** (e.g. `"BG_27A, BG_27B"`) — split on
  a separator.
- **Data entry typos** — stray internal spaces (`"BG_ 08"`). Strip whitespace
  *inside* tokens, not just around them.
- **There is no single "Status" property** — status is spread across many
  per-stage columns (`READY FOR PSD`, `READY FOR COMP`, `AE_COMP`, …), each
  with values like `Not started / In progress / Done` (+ `CUT` / `N/A`). Your
  app's notion of "status" is *derived* from one or more of these (see §6).

```python
def split_multi(text, sep):
    if not text: return []
    return [re.sub(r"\s+", "", p) for p in text.split(sep) if p.strip()]
```

---

## 6. Deriving one app-level status from several Notion columns

When status lives across columns, compute a single derived status with an
explicit priority order. Example (two columns, "done wins over in-progress"):

```python
def comp_status(ready_for_comp, ae_comp):
    if ae_comp == "Done":         return "Done"
    if ae_comp == "In progress":  return "In progress"
    if ready_for_comp == "Done":  return "Ready"
    if ready_for_comp == "In progress": return "In progress"
    return "Not ready"
```

Confirm the mapping with the user — which column/value means each state is a
product decision, not something to guess.

**Aggregation across multiple rows per key:** if several Notion rows map to the
same join key (e.g. per-asset rows under one shot), aggregate deliberately —
"any row is Done ⇒ Done", union the multi-values, `or` the flags:

```python
if row_status == "Done":          info.status = "Done"
elif info.status is None:         info.status = row_status
info.flag = info.flag or row_flag
for v in row_values:
    if v not in info.values: info.values.append(v)
```

---

## 7. Clear error messages + a diagnostic recipe

Map status codes to actionable text; a raw 404 wastes everyone's time:

```python
def error_message(resp):
    msg = (resp.json().get("message") if resp.headers.get("content-type","").startswith("application/json") else resp.text)
    if resp.status_code == 401: return "Auth failed (401) — check the integration token."
    if resp.status_code == 404: return "Database not found (404) — check the id AND that the integration is shared with it."
    return f"Notion API error {resp.status_code}: {msg}"
```

When "it can't find my database," diagnose in this order (all read-only):

1. `GET /v1/users/me` → is the **token** valid? Returns the integration name +
   workspace name (rules out a wrong-workspace mismatch).
2. `POST /v1/search` with `{}` → what can the integration **actually see**?
   Returns 0 objects until something is shared — that's your "not shared" tell.
3. `GET /v1/databases/{id}` → resolves once shared; its title confirms you have
   the right database. If it 404s but search shows the object as a **page**, the
   id you have is a page containing the DB, not the DB itself.

---

## 8. A compact, reusable client shape

```python
class NotionClient:
    def __init__(self, token, database_id, fields=NotionFieldMap()):
        if not token: raise NotionError("No token.")
        self.database_id = normalize_database_id(database_id)
        self.fields = fields
        self.id_re = re.compile(fields.id_regex)
        self.s = requests.Session()
        self.s.headers.update({
            "Authorization": f"Bearer {token}",
            "Notion-Version": "2022-06-28",
            "Content-Type": "application/json",
        })

    def test_connection(self):          # -> friendly string or raise
        r = self.s.get(f"https://api.notion.com/v1/databases/{self.database_id}", timeout=20)
        if r.status_code != 200: raise NotionError(error_message(r))
        return "Connected: " + "".join(t.get("plain_text","") for t in r.json().get("title", []))

    def build_index(self):              # -> {join_key: aggregated info}
        index = {}
        for page in query_all(self.s, self.database_id):
            props = page.get("properties", {})
            raw = (plain_text(props.get(self.fields.id_prop, {})) or "").strip()
            m = self.id_re.match(raw)
            if not m: continue          # skip rows without a parseable key
            key = m.group("key").upper()
            # ... parse the other props, aggregate into index[key] ...
        return index
```

---

## 9. Checklist for wiring Notion into a new tool

- [ ] Token from env/config, never source. Pin `Notion-Version`.
- [ ] `normalize_database_id()` on all id input (accept pasted URLs).
- [ ] `test_connection()` button/command with a clear success/failure message.
- [ ] Field names in a config object, not inline.
- [ ] Parse each property by its `type`; know `select` ≠ `status`.
- [ ] Paginate the query.
- [ ] Leniently parse the join key (unexpected prefixes/suffixes).
- [ ] Handle multi-value cells + whitespace typos.
- [ ] Derive app status from the real columns; confirm the mapping with a human.
- [ ] Aggregate deliberately when multiple rows share a key.
- [ ] Diagnostic path for the inevitable "can't find my database" (users/me →
      search → retrieve).
- [ ] Read-only: never write back; all edits happen in Notion.
