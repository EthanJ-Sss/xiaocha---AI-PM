"""Feishu document reader — reads docs, sheets, bitable, and wiki via lark_oapi."""
from __future__ import annotations

import json
import logging
import os
import re
from typing import Any
from urllib.request import Request, urlopen

logger = logging.getLogger(__name__)

_FEISHU_URL_PATTERNS = [
    (r"(?:https?://)?[\w.-]*\.?feishu\.cn/docx/([A-Za-z0-9]+)", "docx"),
    (r"(?:https?://)?[\w.-]*\.?feishu\.cn/sheets/([A-Za-z0-9]+)", "sheets"),
    (r"(?:https?://)?[\w.-]*\.?feishu\.cn/base/([A-Za-z0-9]+)", "bitable"),
    (r"(?:https?://)?[\w.-]*\.?feishu\.cn/wiki/([A-Za-z0-9]+)", "wiki"),
    (r"(?:https?://)?[\w.-]*\.?feishu\.cn/minutes/([A-Za-z0-9]+)", "minutes"),
    # Lark international
    (r"(?:https?://)?[\w.-]*\.?larksuite\.com/docx/([A-Za-z0-9]+)", "docx"),
    (r"(?:https?://)?[\w.-]*\.?larksuite\.com/sheets/([A-Za-z0-9]+)", "sheets"),
    (r"(?:https?://)?[\w.-]*\.?larksuite\.com/base/([A-Za-z0-9]+)", "bitable"),
    (r"(?:https?://)?[\w.-]*\.?larksuite\.com/wiki/([A-Za-z0-9]+)", "wiki"),
]

_MAX_CONTENT_CHARS = 8000


def parse_feishu_url(url: str) -> tuple[str, str] | None:
    """Parse a Feishu URL and return (doc_type, token) or None."""
    for pattern, doc_type in _FEISHU_URL_PATTERNS:
        m = re.search(pattern, url)
        if m:
            return (doc_type, m.group(1))
    return None


def find_feishu_urls(text: str) -> list[tuple[str, str, str]]:
    """Find all Feishu doc URLs in text. Returns [(url, type, token)]."""
    results: list[tuple[str, str, str]] = []
    url_pattern = re.compile(
        r"https?://[\w.-]*\.?(?:feishu\.cn|larksuite\.com)/(?:docx|sheets|base|wiki|minutes)/[A-Za-z0-9]+"
    )
    for match in url_pattern.finditer(text):
        url = match.group(0)
        parsed = parse_feishu_url(url)
        if parsed:
            doc_type, token = parsed
            results.append((url, doc_type, token))
    return results


class FeishuDocReader:
    """Read Feishu documents using lark_oapi SDK."""

    def __init__(
        self,
        app_id: str | None = None,
        app_secret: str | None = None,
        domain: str = "feishu",
    ) -> None:
        self._app_id = app_id or os.getenv("FEISHU_APP_ID", "")
        self._app_secret = app_secret or os.getenv("FEISHU_APP_SECRET", "")
        self._domain = domain or os.getenv("FEISHU_DOMAIN", "feishu")
        self._client = None
        self._access_token: str | None = None

    def _ensure_client(self):
        """Lazily build the lark client."""
        if self._client is not None:
            return
        try:
            import lark_oapi as lark
            from lark_oapi.core.const import FEISHU_DOMAIN, LARK_DOMAIN
        except ImportError:
            raise RuntimeError("lark_oapi is not installed")

        domain = FEISHU_DOMAIN if self._domain != "lark" else LARK_DOMAIN
        self._client = (
            lark.Client.builder()
            .app_id(self._app_id)
            .app_secret(self._app_secret)
            .domain(domain)
            .log_level(lark.LogLevel.WARNING)
            .build()
        )

    def _get_tenant_token(self) -> str:
        """Get tenant_access_token via raw HTTP (avoids SDK dependency for sheets v2)."""
        base = "https://open.feishu.cn" if self._domain != "lark" else "https://open.larksuite.com"
        payload = json.dumps({
            "app_id": self._app_id,
            "app_secret": self._app_secret,
        }).encode("utf-8")
        req = Request(
            f"{base}/open-apis/auth/v3/tenant_access_token/internal",
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        with urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        token = data.get("tenant_access_token", "")
        if not token:
            raise RuntimeError(f"Failed to get tenant_access_token: {data}")
        return token

    def read_document(self, doc_token: str) -> str:
        """Read a Feishu document and return its text content."""
        self._ensure_client()
        from lark_oapi.api.docx.v1 import RawContentDocumentRequest

        req = (
            RawContentDocumentRequest.builder()
            .document_id(doc_token)
            .lang(0)
            .build()
        )
        resp = self._client.docx.v1.document.raw_content(req)
        if not resp.success():
            return f"[Error reading document {doc_token}: {resp.code} {resp.msg}]"

        content = getattr(resp.data, "content", "") or ""
        if len(content) > _MAX_CONTENT_CHARS:
            content = content[:_MAX_CONTENT_CHARS] + "\n\n... (content truncated)"
        return content

    def read_spreadsheet(
        self,
        token: str,
        sheet_name: str | None = None,
        max_rows: int = 200,
    ) -> str:
        """Read a Feishu spreadsheet and return as Markdown table."""
        self._ensure_client()

        # Step 1: get sheet list to find sheet_id
        from lark_oapi.api.sheets.v3 import QuerySpreadsheetSheetRequest

        query_req = (
            QuerySpreadsheetSheetRequest.builder()
            .spreadsheet_token(token)
            .build()
        )
        query_resp = self._client.sheets.v3.spreadsheet_sheet.query(query_req)
        if not query_resp.success():
            return f"[Error querying sheets: {query_resp.code} {query_resp.msg}]"

        sheets = getattr(query_resp.data, "sheets", None) or []
        if not sheets:
            return "[No sheets found in spreadsheet]"

        target_sheet = sheets[0]
        if sheet_name:
            for s in sheets:
                if getattr(s, "title", "") == sheet_name:
                    target_sheet = s
                    break

        sheet_id = getattr(target_sheet, "sheet_id", "")
        title = getattr(target_sheet, "title", "Sheet1")

        # Step 2: read cell values via v2 API (SDK v3 doesn't expose this)
        range_str = f"{sheet_id}!A1:Z{max_rows}"
        access_token = self._get_tenant_token()
        base = "https://open.feishu.cn" if self._domain != "lark" else "https://open.larksuite.com"
        url = f"{base}/open-apis/sheets/v2/spreadsheets/{token}/values/{range_str}"
        req = Request(url, headers={"Authorization": f"Bearer {access_token}"})

        try:
            with urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            return f"[Error reading sheet data: {e}]"

        values = (
            data.get("data", {})
            .get("valueRange", {})
            .get("values", [])
        )
        if not values:
            return f"[Sheet '{title}' is empty]"

        return _values_to_markdown_table(values, title)

    def read_bitable(
        self,
        app_token: str,
        table_id: str,
        page_size: int = 100,
    ) -> str:
        """Read Feishu bitable records and return as Markdown table."""
        self._ensure_client()
        from lark_oapi.api.bitable.v1 import ListAppTableRecordRequest

        req = (
            ListAppTableRecordRequest.builder()
            .app_token(app_token)
            .table_id(table_id)
            .page_size(page_size)
            .build()
        )
        resp = self._client.bitable.v1.app_table_record.list(req)
        if not resp.success():
            return f"[Error reading bitable: {resp.code} {resp.msg}]"

        items = getattr(resp.data, "items", None) or []
        if not items:
            return "[No records found in bitable]"

        # Extract field names from first record
        all_fields: list[str] = []
        for item in items:
            fields = getattr(item, "fields", {}) or {}
            for key in fields:
                if key not in all_fields:
                    all_fields.append(key)

        rows: list[list[str]] = []
        for item in items:
            fields = getattr(item, "fields", {}) or {}
            row = [_stringify(fields.get(f, "")) for f in all_fields]
            rows.append(row)

        return _build_markdown_table(all_fields, rows)

    def read_wiki_node(self, node_token: str) -> str:
        """Read a Feishu wiki node. Resolves to the underlying document."""
        self._ensure_client()
        from lark_oapi.api.wiki.v2 import GetNodeSpaceRequest

        req = (
            GetNodeSpaceRequest.builder()
            .token(node_token)
            .build()
        )
        resp = self._client.wiki.v2.space.get_node(req)
        if not resp.success():
            return f"[Error reading wiki node: {resp.code} {resp.msg}]"

        node = getattr(resp.data, "node", None)
        if not node:
            return "[Wiki node not found]"

        obj_token = getattr(node, "obj_token", "")
        obj_type = getattr(node, "obj_type", "")
        title = getattr(node, "title", "")

        header = f"## {title}\n\n" if title else ""

        if obj_type == "docx" or obj_type == "doc":
            return header + self.read_document(obj_token)
        elif obj_type == "sheet":
            return header + self.read_spreadsheet(obj_token)
        elif obj_type == "bitable":
            return header + f"[Bitable detected — use pm_read_bitable with app_token={obj_token}]"
        else:
            return header + f"[Unsupported wiki node type: {obj_type}, obj_token={obj_token}]"

    def read_by_url(self, url: str) -> str | None:
        """Read content from a Feishu URL. Returns content string or None."""
        parsed = parse_feishu_url(url)
        if not parsed:
            return None

        doc_type, token = parsed
        if doc_type == "docx":
            return self.read_document(token)
        elif doc_type == "sheets":
            return self.read_spreadsheet(token)
        elif doc_type == "wiki":
            return self.read_wiki_node(token)
        elif doc_type == "bitable":
            return f"[Bitable detected — use pm_read_bitable tool with app_token={token}]"
        elif doc_type == "minutes":
            return f"[Meeting minutes reading not yet supported: {token}]"
        return None


def _stringify(value: Any) -> str:
    """Convert a bitable field value to string."""
    if value is None:
        return ""
    if isinstance(value, list):
        parts = []
        for v in value:
            if isinstance(v, dict):
                parts.append(v.get("text", v.get("name", str(v))))
            else:
                parts.append(str(v))
        return ", ".join(parts)
    if isinstance(value, dict):
        return value.get("text", value.get("name", str(value)))
    return str(value)


def _values_to_markdown_table(values: list[list], title: str = "") -> str:
    """Convert 2D array of cell values to Markdown table."""
    if not values:
        return ""

    header = [str(c) if c is not None else "" for c in values[0]]
    lines = [f"| {' | '.join(header)} |"]
    lines.append(f"| {' | '.join(['---'] * len(header))} |")

    for row in values[1:]:
        cells = [str(c) if c is not None else "" for c in row]
        # Pad to header length
        while len(cells) < len(header):
            cells.append("")
        lines.append(f"| {' | '.join(cells[:len(header)])} |")

    prefix = f"### {title}\n\n" if title else ""
    return prefix + "\n".join(lines)


def _build_markdown_table(headers: list[str], rows: list[list[str]]) -> str:
    """Build a Markdown table from headers and rows."""
    if not headers:
        return ""

    lines = [f"| {' | '.join(headers)} |"]
    lines.append(f"| {' | '.join(['---'] * len(headers))} |")
    for row in rows:
        lines.append(f"| {' | '.join(row)} |")

    return "\n".join(lines)
