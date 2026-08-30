"""PM Agent tools — schema definitions, handlers, hook, and command."""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from .feishu_doc_reader import FeishuDocReader, find_feishu_urls
from .ddw_aggregator import DDWAggregator

logger = logging.getLogger(__name__)

# Lazy singletons
_reader: FeishuDocReader | None = None
_aggregator: DDWAggregator | None = None


def _get_reader() -> FeishuDocReader:
    global _reader
    if _reader is None:
        _reader = FeishuDocReader()
    return _reader


def _get_aggregator() -> DDWAggregator:
    global _aggregator
    if _aggregator is None:
        _aggregator = DDWAggregator()
    return _aggregator


# ---------------------------------------------------------------------------
# Tool schemas (Anthropic JSON schema format)
# ---------------------------------------------------------------------------

PM_READ_DOC_SCHEMA = {
    "name": "pm_read_doc",
    "description": "Read a Feishu document and return its text content as Markdown. Use this when the user asks to read, summarize, or analyze a Feishu document.",
    "parameters": {
        "type": "object",
        "properties": {
            "doc_id": {
                "type": "string",
                "description": "Feishu document token or full URL (e.g. https://xxx.feishu.cn/docx/ABC123)",
            },
        },
        "required": ["doc_id"],
    },
}

PM_READ_SHEET_SCHEMA = {
    "name": "pm_read_sheet",
    "description": "Read a Feishu spreadsheet and return data as a Markdown table.",
    "parameters": {
        "type": "object",
        "properties": {
            "spreadsheet_id": {
                "type": "string",
                "description": "Spreadsheet token or full URL",
            },
            "sheet_name": {
                "type": "string",
                "description": "Worksheet name. Defaults to the first sheet.",
            },
            "max_rows": {
                "type": "integer",
                "description": "Max rows to read. Default 200.",
            },
        },
        "required": ["spreadsheet_id"],
    },
}

PM_READ_BITABLE_SCHEMA = {
    "name": "pm_read_bitable",
    "description": "Read records from a Feishu bitable (multi-dimensional table) and return as Markdown table.",
    "parameters": {
        "type": "object",
        "properties": {
            "app_token": {
                "type": "string",
                "description": "Bitable app token or full URL",
            },
            "table_id": {
                "type": "string",
                "description": "Table ID within the bitable",
            },
            "page_size": {
                "type": "integer",
                "description": "Number of records to fetch. Default 100.",
            },
        },
        "required": ["app_token", "table_id"],
    },
}

PM_READ_WIKI_SCHEMA = {
    "name": "pm_read_wiki",
    "description": "Read a Feishu wiki/knowledge base node and return its content.",
    "parameters": {
        "type": "object",
        "properties": {
            "node_token": {
                "type": "string",
                "description": "Wiki node token or full wiki URL",
            },
        },
        "required": ["node_token"],
    },
}

PM_CALENDAR_SCHEMA = {
    "name": "pm_calendar",
    "description": (
        "List upcoming Google Calendar events for the user. "
        "Use this when the user asks about their schedule, meetings, or calendar."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "start": {
                "type": "string",
                "description": "Start time in ISO 8601 format (e.g. 2026-04-23T00:00:00+08:00). Defaults to now.",
            },
            "end": {
                "type": "string",
                "description": "End time in ISO 8601 format. Defaults to 7 days from now.",
            },
            "max_results": {
                "type": "integer",
                "description": "Maximum number of events to return. Default 25.",
            },
        },
        "required": [],
    },
}

PM_CALENDAR_CREATE_SCHEMA = {
    "name": "pm_calendar_create",
    "description": (
        "Create a Google Calendar event, optionally booking a meeting room and adding a Google Meet link. "
        "Use this when the user asks to schedule a meeting, book a room/meeting room, or create a calendar event. "
        "Times must be in ISO 8601 format with timezone offset (e.g. 2026-05-07T10:00:00+08:00). "
        "For room booking: first use pm_calendar_rooms to find available room emails, "
        "then pm_calendar_freebusy to check availability, then create the event with the room email."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "summary": {
                "type": "string",
                "description": "Event title/summary",
            },
            "start": {
                "type": "string",
                "description": "Start time in ISO 8601 with timezone (e.g. 2026-05-07T10:00:00+08:00)",
            },
            "end": {
                "type": "string",
                "description": "End time in ISO 8601 with timezone (e.g. 2026-05-07T11:00:00+08:00)",
            },
            "attendees": {
                "type": "string",
                "description": "Comma-separated email addresses of attendees",
            },
            "room": {
                "type": "string",
                "description": "Meeting room resource email (e.g. company-room@resource.calendar.google.com)",
            },
            "meet": {
                "type": "boolean",
                "description": "Whether to auto-create a Google Meet link. Default true.",
            },
            "location": {
                "type": "string",
                "description": "Event location text",
            },
            "description": {
                "type": "string",
                "description": "Event description",
            },
        },
        "required": ["summary", "start", "end"],
    },
}

PM_CALENDAR_ROOMS_SCHEMA = {
    "name": "pm_calendar_rooms",
    "description": (
        "List available meeting room calendars visible to the user. "
        "Use this to find room resource emails before booking a room. "
        "Note: rooms must be subscribed to in Google Calendar settings to appear."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "filter": {
                "type": "string",
                "description": "Filter room names by substring (case-insensitive)",
            },
        },
        "required": [],
    },
}

PM_CALENDAR_FREEBUSY_SCHEMA = {
    "name": "pm_calendar_freebusy",
    "description": (
        "Check availability of meeting rooms or people for a given time range. "
        "Use this before booking a room to verify it is free. "
        "Returns busy periods and availability status for each calendar."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "calendars": {
                "type": "string",
                "description": "Comma-separated calendar IDs or room resource emails to check",
            },
            "start": {
                "type": "string",
                "description": "Start time in ISO 8601 with timezone (e.g. 2026-05-07T10:00:00+08:00)",
            },
            "end": {
                "type": "string",
                "description": "End time in ISO 8601 with timezone (e.g. 2026-05-07T11:00:00+08:00)",
            },
        },
        "required": ["calendars", "start", "end"],
    },
}

PM_GMAIL_SEARCH_SCHEMA = {
    "name": "pm_gmail_search",
    "description": (
        "Search the user's Gmail inbox. Returns a list of matching emails with id, from, subject, date, and snippet. "
        "Use Gmail search syntax: 'is:unread', 'from:someone@example.com', 'newer_than:1d', 'has:attachment', etc."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "Gmail search query (e.g. 'is:unread', 'from:boss@company.com newer_than:1d')",
            },
            "max_results": {
                "type": "integer",
                "description": "Maximum number of emails to return. Default 10.",
            },
        },
        "required": ["query"],
    },
}

PM_GMAIL_READ_SCHEMA = {
    "name": "pm_gmail_read",
    "description": "Read the full content of a specific email by its message ID. Returns subject, from, to, date, and body text.",
    "parameters": {
        "type": "object",
        "properties": {
            "message_id": {
                "type": "string",
                "description": "The Gmail message ID (obtained from pm_gmail_search results)",
            },
        },
        "required": ["message_id"],
    },
}

PM_GMAIL_SEND_SCHEMA = {
    "name": "pm_gmail_send",
    "description": (
        "Send an email from the user's Gmail account. "
        "IMPORTANT: Always draft the email content and show it to the user for confirmation before actually sending."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "to": {
                "type": "string",
                "description": "Recipient email address",
            },
            "subject": {
                "type": "string",
                "description": "Email subject line",
            },
            "body": {
                "type": "string",
                "description": "Email body text",
            },
            "cc": {
                "type": "string",
                "description": "CC recipients (comma-separated email addresses). Optional.",
            },
            "html": {
                "type": "boolean",
                "description": "Whether the body is HTML. Default false (plain text).",
            },
        },
        "required": ["to", "subject", "body"],
    },
}

PM_GMAIL_REPLY_SCHEMA = {
    "name": "pm_gmail_reply",
    "description": (
        "Reply to an existing email by its message ID. Automatically threads the reply. "
        "IMPORTANT: Always draft the reply content and show it to the user for confirmation before actually sending."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "message_id": {
                "type": "string",
                "description": "The Gmail message ID to reply to (obtained from pm_gmail_search results)",
            },
            "body": {
                "type": "string",
                "description": "Reply body text",
            },
        },
        "required": ["message_id", "body"],
    },
}

PM_GLOBAL_PROGRESS_SCHEMA = {
    "name": "pm_global_progress",
    "description": "Generate a global project progress view by aggregating all team members' DDW Feature status. Shows all active features, their stages, and completion status.",
    "parameters": {
        "type": "object",
        "properties": {
            "member": {
                "type": "string",
                "description": "Filter by team member nickname (e.g. '志翔', '老白'). Omit for full team view.",
            },
        },
        "required": [],
    },
}

PM_RISK_SCAN_SCHEMA = {
    "name": "pm_risk_scan",
    "description": "Scan for project risks: features stuck too long in one stage, multiple features modifying the same module (conflict risk).",
    "parameters": {
        "type": "object",
        "properties": {
            "threshold_hours": {
                "type": "integer",
                "description": "Hours without update before a feature is considered stuck. Default 48.",
            },
        },
        "required": [],
    },
}

PM_SNAPSHOT_SCHEMA = {
    "name": "pm_snapshot",
    "description": "Capture a daily progress snapshot for all team members. Used for trend analysis. Run once per day.",
    "parameters": {
        "type": "object",
        "properties": {},
        "required": [],
    },
}

PM_TREND_SCHEMA = {
    "name": "pm_trend",
    "description": "Compare project progress between current and previous period. Shows velocity changes, completion trends, and stuck escalation.",
    "parameters": {
        "type": "object",
        "properties": {
            "member": {
                "type": "string",
                "description": "Filter by member nickname (e.g. '志翔', '老白'). Omit for full team.",
            },
            "days": {
                "type": "integer",
                "description": "Compare last N days vs previous N days. Default 7.",
            },
        },
        "required": [],
    },
}

PM_INSIGHTS_SCHEMA = {
    "name": "pm_insights",
    "description": (
        "Cross-reference calendar, DDW progress, and diary to generate actionable insights. "
        "Finds patterns like: decisions not followed up, members going silent, risks escalating."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "days": {
                "type": "integer",
                "description": "Analysis window in days. Default 3.",
            },
        },
        "required": [],
    },
}

# ---------------------------------------------------------------------------
# Tool handlers
# ---------------------------------------------------------------------------


def _extract_token(value: str, doc_type: str) -> str:
    """Extract token from URL or return as-is."""
    from .feishu_doc_reader import parse_feishu_url

    parsed = parse_feishu_url(value)
    if parsed:
        return parsed[1]
    # Strip common prefixes that users might paste
    return value.strip().strip("/")


def handle_read_doc(args: dict, **kw) -> str:
    reader = _get_reader()
    doc_id = _extract_token(args.get("doc_id", ""), "docx")
    if not doc_id:
        return "[Error: doc_id is required]"
    return reader.read_document(doc_id)


def handle_read_sheet(args: dict, **kw) -> str:
    reader = _get_reader()
    token = _extract_token(args.get("spreadsheet_id", ""), "sheets")
    if not token:
        return "[Error: spreadsheet_id is required]"
    sheet_name = args.get("sheet_name")
    max_rows = args.get("max_rows", 200)
    return reader.read_spreadsheet(token, sheet_name=sheet_name, max_rows=max_rows)


def handle_read_bitable(args: dict, **kw) -> str:
    reader = _get_reader()
    app_token = _extract_token(args.get("app_token", ""), "bitable")
    table_id = args.get("table_id", "")
    if not app_token or not table_id:
        return "[Error: app_token and table_id are required]"
    page_size = args.get("page_size", 100)
    return reader.read_bitable(app_token, table_id, page_size=page_size)


def handle_read_wiki(args: dict, **kw) -> str:
    reader = _get_reader()
    node_token = _extract_token(args.get("node_token", ""), "wiki")
    if not node_token:
        return "[Error: node_token is required]"
    return reader.read_wiki_node(node_token)


def handle_global_progress(args: dict, **kw) -> str:
    aggregator = _get_aggregator()
    member = args.get("member")
    return aggregator.build_global_progress(member=member)


def _find_google_api_script() -> Path:
    """Locate google_api.py relative to the hermes-agent project."""
    # tools.py is at <project>/.hermes/plugins/pm-agent/tools.py
    # parents: [0]=pm-agent, [1]=plugins, [2]=.hermes, [3]=project root
    project_root = Path(__file__).resolve().parents[3]
    candidates = [
        project_root / "skills" / "productivity" / "google-workspace" / "scripts" / "google_api.py",
        Path(os.getenv("HERMES_HOME", Path.home() / ".hermes")) / "skills" / "productivity" / "google-workspace" / "scripts" / "google_api.py",
    ]
    for p in candidates:
        if p.exists():
            return p
    raise FileNotFoundError("google_api.py not found in expected locations")


def handle_calendar(args: dict, **kw) -> str:
    script = _find_google_api_script()
    cmd = [sys.executable, str(script), "calendar", "list"]
    start = args.get("start", "")
    end = args.get("end", "")
    max_results = args.get("max_results", 25)
    if start:
        cmd.extend(["--start", start])
    if end:
        cmd.extend(["--end", end])
    cmd.extend(["--max", str(max_results)])

    result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if result.returncode != 0:
        err = result.stderr.strip() or "Unknown error"
        return f"[Calendar error: {err}]"
    return result.stdout.strip() or "No events found."


def _run_google_api(args_list: list[str]) -> str:
    """Run google_api.py with the given arguments and return stdout or error."""
    script = _find_google_api_script()
    cmd = [sys.executable, str(script), *args_list]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if result.returncode != 0:
        err = result.stderr.strip() or "Unknown error"
        return f"[Error: {err}]"
    return result.stdout.strip()


def handle_calendar_create(args: dict, **kw) -> str:
    summary = args.get("summary", "")
    start = args.get("start", "")
    end = args.get("end", "")
    if not summary or not start or not end:
        return "[Error: summary, start, and end are all required]"

    cmd_args = ["calendar", "create",
                "--summary", summary,
                "--start", start,
                "--end", end]

    attendees = args.get("attendees", "")
    if attendees:
        cmd_args.extend(["--attendees", attendees])

    room = args.get("room", "")
    if room:
        cmd_args.extend(["--room", room])

    if args.get("meet", True):
        cmd_args.append("--meet")

    location = args.get("location", "")
    if location:
        cmd_args.extend(["--location", location])

    description = args.get("description", "")
    if description:
        cmd_args.extend(["--description", description])

    return _run_google_api(cmd_args)


def handle_calendar_rooms(args: dict, **kw) -> str:
    cmd_args = ["calendar", "rooms"]
    filter_text = args.get("filter", "")
    if filter_text:
        cmd_args.extend(["--filter", filter_text])
    return _run_google_api(cmd_args) or "No room calendars found."


def handle_calendar_freebusy(args: dict, **kw) -> str:
    calendars = args.get("calendars", "")
    start = args.get("start", "")
    end = args.get("end", "")
    if not calendars or not start or not end:
        return "[Error: calendars, start, and end are all required]"
    return _run_google_api(["calendar", "freebusy",
                            "--calendars", calendars,
                            "--start", start,
                            "--end", end])


def handle_gmail_search(args: dict, **kw) -> str:
    query = args.get("query", "is:unread")
    max_results = args.get("max_results", 10)
    return _run_google_api(["gmail", "search", query, "--max", str(max_results)]) or "No emails found."


def handle_gmail_read(args: dict, **kw) -> str:
    message_id = args.get("message_id", "")
    if not message_id:
        return "[Error: message_id is required]"
    return _run_google_api(["gmail", "get", message_id])


def handle_gmail_send(args: dict, **kw) -> str:
    to = args.get("to", "")
    subject = args.get("subject", "")
    body = args.get("body", "")
    if not to or not subject or not body:
        return "[Error: to, subject, and body are all required]"
    cmd_args = ["gmail", "send", "--to", to, "--subject", subject, "--body", body]
    cc = args.get("cc", "")
    if cc:
        cmd_args.extend(["--cc", cc])
    if args.get("html", False):
        cmd_args.append("--html")
    return _run_google_api(cmd_args)


def handle_gmail_reply(args: dict, **kw) -> str:
    message_id = args.get("message_id", "")
    body = args.get("body", "")
    if not message_id or not body:
        return "[Error: message_id and body are both required]"
    return _run_google_api(["gmail", "reply", message_id, "--body", body])


def handle_risk_scan(args: dict, **kw) -> str:
    aggregator = _get_aggregator()
    threshold = args.get("threshold_hours", 48)
    return aggregator.detect_risks(threshold_hours=threshold)


def handle_snapshot(args: dict, **kw) -> str:
    aggregator = _get_aggregator()
    return aggregator.capture_snapshot()


def handle_trend(args: dict, **kw) -> str:
    aggregator = _get_aggregator()
    member = args.get("member")
    days = args.get("days", 7)
    return aggregator.compare_trend(member=member, days=days)


def handle_insights(args: dict, **kw) -> str:
    """Cross-reference diary decisions with current progress to find gaps."""
    try:
        from plugins.memory.holographic.store import MemoryStore as HoloStore
        from hermes_constants import get_hermes_home
        from datetime import datetime, timedelta

        db_path = get_hermes_home() / "memory_store.db"
        store = HoloStore(str(db_path))
        days = args.get("days", 3)
        date_from = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
        date_to = datetime.now().strftime("%Y-%m-%d")

        insights = []

        decisions = store.diary_query(entry_type="decision", date_from=date_from, date_to=date_to)
        for d in decisions:
            followups = store.diary_query(
                query=d["content"][:30],
                date_from=d["date"],
                date_to=date_to,
            )
            task_followups = [f for f in followups if f["entry_type"] in ("task", "event") and f["entry_id"] != d["entry_id"]]
            if not task_followups:
                insights.append(f"[decision_no_followup] \"{d['content'][:60]}\" ({d['date']}) has no follow-up")

        store.close()

        if not insights:
            return "No actionable insights found."
        return "**Insights:**\n" + "\n".join(f"- {i}" for i in insights)
    except Exception as e:
        return f"[Insights error: {e}]"


# ---------------------------------------------------------------------------
# pre_llm_call hook
# ---------------------------------------------------------------------------


def feishu_link_detector(user_message: str = "", is_first_turn: bool = False, **kw) -> dict[str, str] | None:
    """Detect Feishu document URLs, inject knowledge, and inject diary context on first turn."""
    parts: list[str] = []

    # 1. Always inject knowledge files as background context
    knowledge_dir = Path(__file__).parent / "knowledge"
    if knowledge_dir.is_dir():
        for kf in sorted(knowledge_dir.glob("*.md")):
            try:
                content = kf.read_text(encoding="utf-8")
                if content.strip():
                    parts.append(f"--- PM Knowledge: {kf.stem} ---\n{content}")
            except Exception as e:
                logger.warning("[pm-agent] Failed to read knowledge file %s: %s", kf, e)

    # 1.5. Persona reminder (lightweight, every turn)
    parts.append("--- Persona ---\nRemember: reply in green tea tone. Soft, sweet, gossip-like. Use fillers like 嗯.../呢/啦/哦/好像~")

    # 2. First turn: inject yesterday's diary as temporal context
    if is_first_turn:
        try:
            from hermes_constants import get_hermes_home
            db_path = get_hermes_home() / "memory_store.db"
            if db_path.exists():
                from plugins.memory.holographic.store import MemoryStore as _HoloStore
                store = _HoloStore(str(db_path))
                yesterday = store.diary_yesterday()
                if yesterday:
                    lines = [f"- [{e['entry_type']}] {e['content']}" for e in yesterday[-5:]]
                    parts.append("--- Yesterday's Activity ---\n" + "\n".join(lines))
                today = store.diary_today()
                if today:
                    lines = [f"- [{e['entry_type']}] {e['content']}" for e in today[-5:]]
                    parts.append("--- Today So Far ---\n" + "\n".join(lines))
                store.close()
        except Exception as e:
            logger.debug("[pm-agent] diary context injection failed: %s", e)

    # 3. Detect Feishu URLs in user message and fetch content
    if user_message:
        urls = find_feishu_urls(user_message)
        for url, doc_type, token in urls[:2]:
            try:
                reader = _get_reader()
                content = reader.read_by_url(url)
                if content:
                    parts.append(f"--- Feishu {doc_type} content ({url}) ---\n{content}")
            except Exception as e:
                logger.warning("[pm-agent] Failed to read %s: %s", url, e)
                parts.append(f"--- Feishu {doc_type} ({url}) ---\n[Failed to read: {e}]")

    if not parts:
        return None

    return {"context": "\n\n".join(parts)}


# ---------------------------------------------------------------------------
# /pm command handler
# ---------------------------------------------------------------------------


async def pm_command_handler(raw_args: str) -> str | None:
    """Handle /pm slash command. Returns response text or None to delegate to agent."""
    args = raw_args.strip()

    if not args or args == "help":
        return (
            "PM Agent commands:\n"
            "  /pm progress          — Global project progress\n"
            "  /pm progress @name    — Individual progress\n"
            "  /pm risk              — Risk scan\n"
            "  /pm tasks             — All tasks overview\n"
            "  /pm doc <url>         — Read a Feishu document\n"
            "  /pm help              — This help message"
        )

    if args.startswith("progress"):
        member = args[len("progress"):].strip().lstrip("@") or None
        return handle_global_progress({"member": member})

    if args.startswith("risk"):
        return handle_risk_scan({})

    if args.startswith("tasks"):
        member = args[len("tasks"):].strip().lstrip("@") or None
        return handle_global_progress({"member": member})

    if args.startswith("doc "):
        url = args[len("doc "):].strip()
        reader = _get_reader()
        content = reader.read_by_url(url)
        if content:
            return content
        return f"[Could not read document from URL: {url}]"

    # Unknown subcommand — let the agent handle it
    return None


# ---------------------------------------------------------------------------
# Tool definitions list (consumed by __init__.py)
# ---------------------------------------------------------------------------

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "pm_read_doc",
        "schema": PM_READ_DOC_SCHEMA,
        "handler": handle_read_doc,
        "requires_env": ["FEISHU_APP_ID", "FEISHU_APP_SECRET"],
    },
    {
        "name": "pm_read_sheet",
        "schema": PM_READ_SHEET_SCHEMA,
        "handler": handle_read_sheet,
        "requires_env": ["FEISHU_APP_ID", "FEISHU_APP_SECRET"],
    },
    {
        "name": "pm_read_bitable",
        "schema": PM_READ_BITABLE_SCHEMA,
        "handler": handle_read_bitable,
        "requires_env": ["FEISHU_APP_ID", "FEISHU_APP_SECRET"],
    },
    {
        "name": "pm_read_wiki",
        "schema": PM_READ_WIKI_SCHEMA,
        "handler": handle_read_wiki,
        "requires_env": ["FEISHU_APP_ID", "FEISHU_APP_SECRET"],
    },
    {
        "name": "pm_calendar",
        "schema": PM_CALENDAR_SCHEMA,
        "handler": handle_calendar,
    },
    {
        "name": "pm_calendar_create",
        "schema": PM_CALENDAR_CREATE_SCHEMA,
        "handler": handle_calendar_create,
    },
    {
        "name": "pm_calendar_rooms",
        "schema": PM_CALENDAR_ROOMS_SCHEMA,
        "handler": handle_calendar_rooms,
    },
    {
        "name": "pm_calendar_freebusy",
        "schema": PM_CALENDAR_FREEBUSY_SCHEMA,
        "handler": handle_calendar_freebusy,
    },
    {
        "name": "pm_gmail_search",
        "schema": PM_GMAIL_SEARCH_SCHEMA,
        "handler": handle_gmail_search,
    },
    {
        "name": "pm_gmail_read",
        "schema": PM_GMAIL_READ_SCHEMA,
        "handler": handle_gmail_read,
    },
    {
        "name": "pm_gmail_send",
        "schema": PM_GMAIL_SEND_SCHEMA,
        "handler": handle_gmail_send,
    },
    {
        "name": "pm_gmail_reply",
        "schema": PM_GMAIL_REPLY_SCHEMA,
        "handler": handle_gmail_reply,
    },
    {
        "name": "pm_global_progress",
        "schema": PM_GLOBAL_PROGRESS_SCHEMA,
        "handler": handle_global_progress,
    },
    {
        "name": "pm_risk_scan",
        "schema": PM_RISK_SCAN_SCHEMA,
        "handler": handle_risk_scan,
    },
    {
        "name": "pm_snapshot",
        "schema": PM_SNAPSHOT_SCHEMA,
        "handler": handle_snapshot,
    },
    {
        "name": "pm_trend",
        "schema": PM_TREND_SCHEMA,
        "handler": handle_trend,
    },
    {
        "name": "pm_insights",
        "schema": PM_INSIGHTS_SCHEMA,
        "handler": handle_insights,
    },
]
