"""Notion client: reads the tracker, and writes back only what you approve.

The first app was deliberately read-only. This one can write, so the write
path is built defensively:

* every write is a :class:`Action` in a plan the user approves first;
* the database schema is fetched once and used to *validate* values before
  sending -- a status value that isn't one of the column's options is refused
  locally rather than 400-ing at the API;
* only properties on an explicit allowlist may be written at all.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional

import requests

from .plan import KIND_NOTION_SET, Action, ExecutorRegistry

NOTION_API = "https://api.notion.com/v1"
NOTION_VERSION = "2022-06-28"


class NotionError(Exception):
    """Any Notion connectivity / schema / validation problem, with a clear message."""


def normalize_database_id(raw: str) -> str:
    """Accept a bare id, a dashed UUID, or a pasted Notion URL.

    The database id lives in the URL *path*; a view id (``?v=...``) is also 32
    hex characters, so the query string is dropped before extracting.
    """
    if not raw:
        return ""
    path = raw.strip().split("?", 1)[0]
    ids = re.findall(r"[0-9a-fA-F]{32}", path.replace("-", ""))
    return ids[-1].lower() if ids else raw.strip()


# --- property reading -----------------------------------------------------

def plain_value(prop: Optional[dict]):
    """Python value for any property type the tracker uses."""
    if not prop:
        return None
    ptype = prop.get("type")
    if ptype in ("title", "rich_text"):
        text = "".join(p.get("plain_text", "") for p in (prop.get(ptype) or [])).strip()
        return text or None
    if ptype in ("select", "status"):
        node = prop.get(ptype) or {}
        return node.get("name")
    if ptype == "multi_select":
        return [o.get("name") for o in (prop.get(ptype) or [])]
    if ptype == "checkbox":
        return bool(prop.get("checkbox"))
    if ptype == "number":
        return prop.get("number")
    if ptype == "url":
        return prop.get("url")
    if ptype == "date":
        return (prop.get("date") or {}).get("start")
    if ptype == "files":
        return [f.get("name") for f in (prop.get("files") or [])]
    return None


def build_property_payload(ptype: str, value) -> dict:
    """Wrap a Python value in the shape the Notion API expects."""
    if ptype == "status":
        return {"status": {"name": value}}
    if ptype == "select":
        return {"select": {"name": value} if value else None}
    if ptype == "checkbox":
        return {"checkbox": bool(value)}
    if ptype in ("rich_text", "title"):
        text = "" if value is None else str(value)
        return {ptype: [{"type": "text", "text": {"content": text}}]} if text else {ptype: []}
    if ptype == "number":
        return {"number": None if value in ("", None) else float(value)}
    if ptype == "url":
        return {"url": value or None}
    if ptype == "multi_select":
        values = value if isinstance(value, (list, tuple)) else [value]
        return {"multi_select": [{"name": v} for v in values if v]}
    raise NotionError(f"Writing '{ptype}' properties is not supported.")


def split_multi(text: Optional[str], separator: str = ",") -> List[str]:
    """Split a free-text cell that holds several values.

    Real tracker data has both ``"BG_27A, BG_27B"`` and typos with stray
    internal spaces (``"BG_ 08"``), so whitespace is stripped *inside* each
    token, not just around it.
    """
    if not text:
        return []
    return [re.sub(r"\s+", "", part) for part in text.split(separator) if part.strip()]


def _title_of(result: dict) -> str:
    """Best-effort display title for a /search result."""
    props = result.get("properties", {})
    for prop in props.values():
        if prop.get("type") == "title":
            return plain_value(prop) or "(untitled)"
    title = result.get("title")
    if isinstance(title, list):
        return "".join(t.get("plain_text", "") for t in title) or "(untitled)"
    return "(untitled)"


@dataclass
class NotionRow:
    """One tracker row, with the raw properties kept for generic access."""

    page_id: str
    title: str                       # raw Shot# text, e.g. "SH_A00036B"
    base_code: Optional[str]         # "A00036"
    asset_letter: Optional[str]      # "B"
    url: str = ""
    props: Dict[str, object] = field(default_factory=dict)   # name -> python value

    def get(self, prop: str):
        """Return this row's value for property *prop*, or ``None``."""
        return self.props.get(prop)


class NotionClient:
    """Minimal Notion database client: schema, read, validate and write."""

    def __init__(
        self,
        token: str,
        database_id: str,
        timeout: int = 20,
        notion_version: str = NOTION_VERSION,
    ):
        """Create a client for one database.

        Parameters
        ----------
        token : str
            The Notion integration token.
        database_id : str
            The database id or URL (normalised internally).
        timeout : int, optional
            Per-request timeout in seconds.
        notion_version : str, optional
            The ``Notion-Version`` header to send.

        Raises
        ------
        NotionError
            If the token or database id is empty.
        """
        if not token:
            raise NotionError("No Notion token configured.")
        if not database_id:
            raise NotionError("No Notion database id configured.")
        self.token = token.strip()
        self.database_id = normalize_database_id(database_id)
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Bearer {self.token}",
                "Notion-Version": notion_version,
                "Content-Type": "application/json",
            }
        )
        self._schema: Optional[Dict[str, dict]] = None

    # ----- low level ------------------------------------------------------
    @staticmethod
    def _error_message(resp: requests.Response) -> str:
        """Turn an API failure into something the user can act on.

        A bare "404" sends people hunting for a wrong id when the real cause is
        almost always that the integration has not been shared with the
        database -- a manual step in Notion that cannot be scripted.
        """
        try:
            body = resp.json()
            message = body.get("message") or body.get("code") or resp.text
        except ValueError:
            message = resp.text
        hints = {
            401: "Authentication failed -- check the integration token "
                 "(Settings... -> Notion token).",
            403: "The integration is not allowed to do this -- check its "
                 "capabilities in Notion (it needs read AND update content).",
            404: "Not found -- check the database id, and that the integration "
                 "has been shared with it: open the database in Notion, "
                 "... -> Connections -> add your integration. "
                 "Run 'python -m prod_manager notion-doctor' to find out which.",
            429: "Rate limited -- wait a moment and try again.",
        }
        hint = hints.get(resp.status_code, "")
        return f"Notion API {resp.status_code}: {message}" + (f"  ({hint})" if hint else "")

    def _request(self, method: str, path: str, **kwargs) -> dict:
        """Make one API call and return the parsed JSON, raising on failure.

        Parameters
        ----------
        method : str
            HTTP method (``GET``, ``POST``, ``PATCH``...).
        path : str
            API path appended to the Notion base URL.
        **kwargs
            Passed through to :meth:`requests.Session.request`.

        Returns
        -------
        dict
            The decoded JSON response.

        Raises
        ------
        NotionError
            On a network error or a non-OK response.
        """
        try:
            resp = self.session.request(
                method, f"{NOTION_API}{path}", timeout=self.timeout, **kwargs
            )
        except requests.RequestException as exc:
            raise NotionError(f"Could not reach Notion: {exc}") from exc
        if not resp.ok:
            raise NotionError(self._error_message(resp))
        return resp.json()

    # ----- schema ---------------------------------------------------------
    def schema(self, refresh: bool = False) -> Dict[str, dict]:
        """``{property name: property definition}`` for the database."""
        if self._schema is None or refresh:
            data = self._request("GET", f"/databases/{self.database_id}")
            self._schema = data.get("properties", {})
        return self._schema

    def property_type(self, prop: str) -> str:
        """Return the Notion type of property *prop*.

        Raises
        ------
        NotionError
            If no such property exists in the database.
        """
        definition = self.schema().get(prop)
        if not definition:
            raise NotionError(f"No property named '{prop}' in the database.")
        return definition["type"]

    def status_options(self, prop: str) -> List[str]:
        """Allowed option names for a status/select property (``[]`` otherwise)."""
        definition = self.schema().get(prop) or {}
        ptype = definition.get("type")
        if ptype not in ("status", "select"):
            return []
        return [o["name"] for o in (definition.get(ptype, {}).get("options") or [])]

    def validate_value(self, prop: str, value) -> None:
        """Refuse a bad write before it reaches the API."""
        ptype = self.property_type(prop)
        if ptype in ("status", "select") and value is not None:
            options = self.status_options(prop)
            if options and value not in options:
                raise NotionError(
                    f"'{value}' is not a valid {prop} option "
                    f"(allowed: {', '.join(options)})."
                )

    def diagnose(self) -> List[str]:
        """Work out *why* the database can't be reached, read-only.

        Three probes in order, because each rules out a different cause:
        the token, what the integration can see at all, then the database.
        """
        report: List[str] = []

        try:
            me = self._request("GET", "/users/me")
            name = me.get("name") or me.get("bot", {}).get("owner", {}).get("type", "?")
            workspace = me.get("bot", {}).get("workspace_name", "?")
            report.append(f"OK   token valid -- integration '{name}', workspace '{workspace}'")
        except NotionError as exc:
            report.append(f"FAIL token -- {exc}")
            return report      # nothing else can succeed

        try:
            found = self._request("POST", "/search", json={"page_size": 10})
            results = found.get("results", [])
            if not results:
                report.append(
                    "FAIL the integration can see NOTHING. Share the database "
                    "with it in Notion: ... -> Connections -> add your integration."
                )
            else:
                kinds = ", ".join(
                    f"{r.get('object')}:{_title_of(r)}" for r in results[:5]
                )
                report.append(f"OK   integration can see {len(results)} object(s) -- {kinds}")
        except NotionError as exc:
            report.append(f"WARN search failed -- {exc}")

        try:
            data = self._request("GET", f"/databases/{self.database_id}")
            title = "".join(t.get("plain_text", "") for t in data.get("title", []))
            report.append(
                f"OK   database {self.database_id} resolves -- '{title}' "
                f"({len(data.get('properties', {}))} properties)"
            )
        except NotionError as exc:
            report.append(f"FAIL database {self.database_id} -- {exc}")
            report.append(
                "     If search above listed it as a 'page', the id you have is "
                "the page containing the database, not the database itself."
            )
        return report

    def test_connection(self) -> str:
        """Return a one-line summary confirming the database is reachable."""
        data = self._request("GET", f"/databases/{self.database_id}")
        title = "".join(t.get("plain_text", "") for t in data.get("title", []))
        count = len(data.get("properties", {}))
        return f"Connected to '{title or self.database_id}' ({count} properties)."

    # ----- reading --------------------------------------------------------
    def query_all(self) -> List[dict]:
        """Return every page in the database, following pagination."""
        pages: List[dict] = []
        payload: Dict[str, object] = {"page_size": 100}
        while True:
            data = self._request(
                "POST", f"/databases/{self.database_id}/query", json=payload
            )
            pages.extend(data.get("results", []))
            if not data.get("has_more"):
                return pages
            payload["start_cursor"] = data["next_cursor"]

    def fetch_rows(self, shot_prop: str, shot_regex: str) -> List[NotionRow]:
        """Read every page into a :class:`NotionRow`, parsing the shot code.

        Parameters
        ----------
        shot_prop : str
            The title property holding the shot code (e.g. ``"Shot#"``).
        shot_regex : str
            Pattern with ``base``/``asset`` groups used to parse the code.

        Returns
        -------
        list of NotionRow
            One row per page, with parsed code and flattened property values.
        """
        pattern = re.compile(shot_regex)
        rows: List[NotionRow] = []
        for page in self.query_all():
            props = page.get("properties", {})
            title = plain_value(props.get(shot_prop)) or ""
            match = pattern.match(title.strip()) if title else None
            rows.append(
                NotionRow(
                    page_id=page["id"],
                    title=title,
                    base_code=(match.group("base").upper() if match else None),
                    asset_letter=((match.group("asset") or "").upper() or None) if match else None,
                    url=page.get("url", ""),
                    props={name: plain_value(prop) for name, prop in props.items()},
                )
            )
        return rows

    # ----- writing --------------------------------------------------------
    def set_property(self, page_id: str, prop: str, value) -> str:
        """Write one property. Validates against the schema first."""
        self.validate_value(prop, value)
        ptype = self.property_type(prop)
        payload = {"properties": {prop: build_property_payload(ptype, value)}}
        self._request("PATCH", f"/pages/{page_id}", json=payload)
        return f"{prop} = {value!r}"


def make_notion_executor(
    client: NotionClient, allowed_props: Optional[List[str]] = None
):
    """Executor for ``notion_set`` actions, restricted to an allowlist."""

    def execute(action: Action):
        """Apply one ``notion_set`` action, returning a message and undo record."""
        page_id = action.payload["page_id"]
        prop = action.payload["prop"]
        value = action.payload["value"]
        if allowed_props is not None and prop not in allowed_props:
            raise NotionError(f"Writing '{prop}' is not allowed by this app's allowlist.")
        message = client.set_property(page_id, prop, value)
        return message, {
            "op": "notion_set",
            "page_id": page_id,
            "prop": prop,
            "previous": action.payload.get("previous"),
        }

    return execute


def register_notion_executor(
    registry: ExecutorRegistry, client: NotionClient,
    allowed_props: Optional[List[str]] = None,
) -> ExecutorRegistry:
    """Register the ``notion_set`` executor on *registry* and return it.

    Parameters
    ----------
    registry : ExecutorRegistry
        The registry to populate.
    client : NotionClient
        The client the executor writes through.
    allowed_props : list of str, optional
        If given, only these properties may be written.

    Returns
    -------
    ExecutorRegistry
        The same registry, for chaining.
    """
    registry.register(KIND_NOTION_SET, make_notion_executor(client, allowed_props))
    return registry
