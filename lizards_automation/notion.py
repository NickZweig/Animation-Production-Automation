"""Read-only Notion integration.

The app never writes back to Notion. It queries one database and builds an
index keyed by base shot code (asset letter stripped) so the scanner can
cross-reference filesystem shots against Notion status / BG assignment.

All column names/values live in ``ProjectProfile.notion`` (NotionFieldMap).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Optional

import requests

from .models import NotionInfo
from .project_profile import DEFAULT_PROFILE, NotionFieldMap

NOTION_API = "https://api.notion.com/v1"
NOTION_VERSION = "2022-06-28"


class NotionError(Exception):
    """Raised for any Notion connectivity/parse problem, with a clear message."""


def normalize_database_id(raw: str) -> str:
    """Accept a bare id, a dashed UUID, or a pasted Notion URL and return the
    32-char database id.

    The database id lives in the URL *path*; a view id (``?v=…``) lives in the
    query string, so the query is dropped before extracting to avoid grabbing
    the wrong id.
    """
    if not raw:
        return ""
    raw = raw.strip()
    path = raw.split("?", 1)[0]           # drop query (view id lives there)
    ids = re.findall(r"[0-9a-fA-F]{32}", path.replace("-", ""))
    return ids[-1].lower() if ids else raw


@dataclass
class NotionRow:
    """One tracker row: the raw shot code, its parts, BGs and comp statuses."""

    shot_raw: str
    base_code: str
    asset_letter: Optional[str]
    bgs: List[str]
    bg_animated: bool
    queue_value: Optional[str]
    ae_comp_value: Optional[str]
    edit_ready_value: Optional[str]


def _plain_text(prop: dict) -> Optional[str]:
    """Extract a plain string from a title/rich_text/select/status property."""
    if not prop:
        return None
    ptype = prop.get("type")
    if ptype in ("title", "rich_text"):
        parts = prop.get(ptype) or []
        text = "".join(p.get("plain_text", "") for p in parts).strip()
        return text or None
    if ptype == "select":
        return (prop.get("select") or {}).get("name")
    if ptype == "status":
        return (prop.get("status") or {}).get("name")
    if ptype == "checkbox":
        return "true" if prop.get("checkbox") else "false"
    return None


def _checkbox(prop: dict) -> bool:
    """Return the boolean value of a Notion checkbox property."""
    return bool(prop and prop.get("type") == "checkbox" and prop.get("checkbox"))


class NotionClient:
    """Read-only Notion client for the Lizards tracker (query + parse rows)."""

    def __init__(
        self,
        token: str,
        database_id: str,
        fields: NotionFieldMap = DEFAULT_PROFILE.notion,
        notion_version: str = NOTION_VERSION,
        timeout: int = 20,
    ):
        """Create a client for one database.

        Parameters
        ----------
        token : str
            The Notion integration token.
        database_id : str
            The database id or URL (normalised internally).
        fields : NotionFieldMap, optional
            Property-name mapping for this project.
        notion_version : str, optional
            The ``Notion-Version`` header to send.
        timeout : int, optional
            Per-request timeout in seconds.

        Raises
        ------
        NotionError
            If the token or database id is empty.
        """
        if not token:
            raise NotionError("No Notion token configured.")
        if not database_id:
            raise NotionError("No Notion database id configured.")
        self.token = token
        self.database_id = normalize_database_id(database_id)
        self.fields = fields
        self._code_re = re.compile(fields.shot_regex)
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Bearer {token}",
                "Notion-Version": notion_version,
                "Content-Type": "application/json",
            }
        )

    # ----- low level -------------------------------------------------------
    def _query_all(self) -> List[dict]:
        """Return every page in the database, following pagination."""
        results: List[dict] = []
        payload: dict = {"page_size": 100}
        url = f"{NOTION_API}/databases/{self.database_id}/query"
        while True:
            try:
                resp = self.session.post(url, json=payload, timeout=self.timeout)
            except requests.RequestException as e:
                raise NotionError(f"Notion unreachable: {e}") from e
            if resp.status_code != 200:
                raise NotionError(self._error_message(resp))
            data = resp.json()
            results.extend(data.get("results", []))
            if not data.get("has_more"):
                break
            payload["start_cursor"] = data["next_cursor"]
        return results

    @staticmethod
    def _error_message(resp: requests.Response) -> str:
        """Turn a failed API response into an actionable error message."""
        try:
            msg = resp.json().get("message") or resp.text
        except ValueError:
            msg = resp.text
        if resp.status_code == 401:
            return "Notion auth failed (401) — check the integration token."
        if resp.status_code == 404:
            return (
                "Notion database not found (404) — check the database id and "
                "that the integration is shared with the database."
            )
        return f"Notion API error {resp.status_code}: {msg}"

    # ----- public ----------------------------------------------------------
    def test_connection(self) -> str:
        """Return a one-line summary confirming the database is reachable."""
        try:
            resp = self.session.get(
                f"{NOTION_API}/databases/{self.database_id}", timeout=self.timeout
            )
        except requests.RequestException as e:
            raise NotionError(f"Notion unreachable: {e}") from e
        if resp.status_code != 200:
            raise NotionError(self._error_message(resp))
        title = "".join(
            t.get("plain_text", "") for t in resp.json().get("title", [])
        )
        return f"Connected to Notion database: {title or self.database_id}"

    def _split_bgs(self, text: Optional[str]) -> List[str]:
        """Split a BG cell into tokens, stripping whitespace within each."""
        if not text:
            return []
        # Remove internal whitespace too, so a typo like "BG_ 08" matches the
        # "BG_08" library folder.
        out = []
        for p in text.split(self.fields.bg_separator):
            token = re.sub(r"\s+", "", p)
            if token:
                out.append(token)
        return out

    def fetch_rows(self) -> List[NotionRow]:
        """Query the database and return a parsed :class:`NotionRow` per shot."""
        f = self.fields
        rows: List[NotionRow] = []
        for page in self._query_all():
            props = page.get("properties", {})
            shot_raw = (_plain_text(props.get(f.shot_prop, {})) or "").strip()
            m = self._code_re.match(shot_raw)
            if not m:
                continue
            rows.append(
                NotionRow(
                    shot_raw=shot_raw,
                    base_code=m.group("base").upper(),
                    asset_letter=(m.group("asset") or "").upper() or None,
                    bgs=self._split_bgs(_plain_text(props.get(f.bg_prop, {}))),
                    bg_animated=_checkbox(props.get(f.bg_animated_prop, {})),
                    queue_value=_plain_text(props.get(f.queue_status_prop, {})),
                    ae_comp_value=_plain_text(props.get(f.ae_comp_prop, {})),
                    edit_ready_value=_plain_text(props.get(f.edit_ready_status_prop, {})),
                )
            )
        return rows

    def build_index(self) -> Dict[str, NotionInfo]:
        """Aggregate rows by base shot code (all assets share one BG set)."""
        f = self.fields
        index: Dict[str, NotionInfo] = {}
        for row in self.fetch_rows():
            info = index.get(row.base_code)
            if info is None:
                info = NotionInfo(found=True)
                index[row.base_code] = info
            for bg in row.bgs:
                if bg not in info.bgs:
                    info.bgs.append(bg)
            info.bg_animated = info.bg_animated or row.bg_animated
            # A shot queues if any of its asset rows is at the ready value.
            if row.queue_value == f.queue_ready_value:
                info.queue_value = row.queue_value
                info.queued = True
            elif info.queue_value is None:
                info.queue_value = row.queue_value
            # Ready-for-edit: ready if any asset row is at the ready value.
            if row.edit_ready_value == f.edit_ready_value:
                info.edit_ready_value = row.edit_ready_value
                info.edit_ready = True
            elif info.edit_ready_value is None:
                info.edit_ready_value = row.edit_ready_value
            # AE_COMP: Done wins over In progress wins over anything else.
            if row.ae_comp_value == "Done":
                info.ae_comp_value = "Done"
            elif row.ae_comp_value == "In progress" and info.ae_comp_value != "Done":
                info.ae_comp_value = "In progress"
            elif info.ae_comp_value is None:
                info.ae_comp_value = row.ae_comp_value
        return index
