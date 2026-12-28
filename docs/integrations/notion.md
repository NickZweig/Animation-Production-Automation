# Notion integration

Notion is the **read-only** source of truth for shot status and background
assignments. The apps never require a shot database of their own — they index
the tracker and join it to what is on disk.

## Token & storage

- Create an **internal integration** in Notion and copy its token.
- Lizards Automation stores it at `~/.lizards_automation/config.json` (chmod
  600); Production Manager at `~/.animprod/prod_manager.json`. **Never in
  source.**
- Setting the `NOTION_TOKEN` environment variable overrides the stored file.
- Multiple projects can each carry their own token and database id.

## Sharing the database with the integration

A valid token still returns **nothing** until the database is shared with the
integration: open the database in Notion → **•••** → **Connections** → add the
integration. This step cannot be scripted — a valid token 404s on the database
until someone does it.

## Database id vs. URL

Paste either the bare 32-character database id **or** a full Notion URL — the
app normalises it automatically. The `?v=` view id is also 32 hex characters,
so the query string is dropped first.

## Schema mapping

Field names are configured in `ProjectProfile.notion` (Lizards Automation).
For the *Lizards* tracker:

| Field | Type | Meaning |
| --- | --- | --- |
| `Shot#` | title | Includes the `SH_` prefix (`SH_A00016`, `SH_A00036B`); the app strips it and any asset letter to the base code. |
| `BG` | rich_text | May list several BGs (`BG_27A, BG_27B`); each is resolved separately. Stray internal spaces (`BG_ 08`) are auto-cleaned. |
| `BG_animation` | checkbox | Checked = animated BG → skip static BG import. |
| `READY FOR COMP` | status | Value **Done** queues the shot for processing. |
| `AE_COMP` | status | Drives the derived comp status (Done / In progress). |

## Diagnosing connection problems

Production Manager ships a doctor that runs three read-only probes in the order
that isolates the cause:

```bash
.venv/bin/python -m prod_manager notion-doctor
```

1. `GET /users/me` — is the token valid? Names the integration and workspace
   (catches a wrong-workspace mismatch).
2. `POST /search` — what can the integration actually see? Zero results is the
   tell that the database has not been shared with it.
3. `GET /databases/{id}` — resolves once shared; its title confirms it is the
   right database. If search listed it as a *page*, the id is the page
   containing the database, not the database itself.

Reading needs the integration's **Read content** capability; the Update Notion
phase also needs **Update content**, which shows up as a 403 on the first real
write.
