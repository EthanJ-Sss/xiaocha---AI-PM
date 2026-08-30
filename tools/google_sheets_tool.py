"""Google Sheets Tool -- read and edit spreadsheets via Google Sheets API.

Wraps the existing ``google_api.py`` CLI script to provide first-class
``sheets_read``, ``sheets_write``, and ``sheets_append`` tools.
"""

import json
import logging
import subprocess
import sys
from pathlib import Path

from tools.registry import registry, tool_error, tool_result

logger = logging.getLogger(__name__)

_GOOGLE_API_SCRIPT = (
    Path(__file__).resolve().parent.parent
    / "skills" / "productivity" / "google-workspace" / "scripts" / "google_api.py"
)


def _check_google_sheets() -> bool:
    try:
        from hermes_constants import get_hermes_home
    except ImportError:
        home = Path.home() / ".hermes"
    else:
        home = get_hermes_home()
    return (home / "google_token.json").exists() and _GOOGLE_API_SCRIPT.exists()


def _run_google_api(*args: str) -> str:
    result = subprocess.run(
        [sys.executable, str(_GOOGLE_API_SCRIPT), *args],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if result.returncode != 0:
        err = result.stderr.strip() or "Google API call failed"
        raise RuntimeError(err)
    return result.stdout.strip()


# ---------------------------------------------------------------------------
# sheets_read
# ---------------------------------------------------------------------------

SHEETS_READ_SCHEMA = {
    "name": "sheets_read",
    "description": (
        "Read data from a Google Sheets spreadsheet. "
        "Returns a 2D array of cell values for the specified range."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "sheet_id": {
                "type": "string",
                "description": "The spreadsheet ID (from the Google Sheets URL).",
            },
            "range": {
                "type": "string",
                "description": (
                    "The A1 notation range to read, e.g. 'Sheet1!A1:D10' or 'A1:Z'. "
                    "Use sheet name prefix if the spreadsheet has multiple sheets."
                ),
            },
        },
        "required": ["sheet_id", "range"],
    },
}


def _handle_sheets_read(args: dict, **kwargs) -> str:
    sheet_id = args.get("sheet_id", "").strip()
    range_str = args.get("range", "").strip()
    if not sheet_id:
        return tool_error("sheet_id is required")
    if not range_str:
        return tool_error("range is required")

    try:
        output = _run_google_api("sheets", "get", sheet_id, range_str)
        values = json.loads(output) if output else []
        return tool_result(success=True, values=values)
    except Exception as e:
        return tool_error(f"Failed to read sheet: {e}")


# ---------------------------------------------------------------------------
# sheets_write
# ---------------------------------------------------------------------------

SHEETS_WRITE_SCHEMA = {
    "name": "sheets_write",
    "description": (
        "Write data to a specific range in a Google Sheets spreadsheet. "
        "Overwrites existing cell values in the specified range."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "sheet_id": {
                "type": "string",
                "description": "The spreadsheet ID (from the Google Sheets URL).",
            },
            "range": {
                "type": "string",
                "description": (
                    "The A1 notation range to write to, e.g. 'Sheet1!A1:D10'. "
                    "Use sheet name prefix if the spreadsheet has multiple sheets."
                ),
            },
            "values": {
                "type": "array",
                "description": (
                    "2D array of values to write. Each inner array is one row. "
                    'Example: [["Name", "Score"], ["Alice", 95], ["Bob", 87]]'
                ),
                "items": {
                    "type": "array",
                    "items": {},
                },
            },
        },
        "required": ["sheet_id", "range", "values"],
    },
}


def _handle_sheets_write(args: dict, **kwargs) -> str:
    sheet_id = args.get("sheet_id", "").strip()
    range_str = args.get("range", "").strip()
    values = args.get("values")
    if not sheet_id:
        return tool_error("sheet_id is required")
    if not range_str:
        return tool_error("range is required")
    if not values or not isinstance(values, list):
        return tool_error("values must be a non-empty 2D array")

    try:
        values_json = json.dumps(values, ensure_ascii=False)
        output = _run_google_api(
            "sheets", "update", sheet_id, range_str,
            "--values", values_json,
        )
        result = json.loads(output) if output else {}
        return tool_result(
            success=True,
            updated_cells=result.get("updatedCells", 0),
            updated_range=result.get("updatedRange", ""),
        )
    except Exception as e:
        return tool_error(f"Failed to write sheet: {e}")


# ---------------------------------------------------------------------------
# sheets_append
# ---------------------------------------------------------------------------

SHEETS_APPEND_SCHEMA = {
    "name": "sheets_append",
    "description": (
        "Append rows to the end of a Google Sheets spreadsheet. "
        "New rows are inserted after the last row with data in the specified range."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "sheet_id": {
                "type": "string",
                "description": "The spreadsheet ID (from the Google Sheets URL).",
            },
            "range": {
                "type": "string",
                "description": (
                    "The A1 notation range that defines the table to append to, "
                    "e.g. 'Sheet1!A:D'. Rows are appended after existing data."
                ),
            },
            "values": {
                "type": "array",
                "description": (
                    "2D array of rows to append. Each inner array is one row. "
                    'Example: [["Charlie", 92], ["Diana", 88]]'
                ),
                "items": {
                    "type": "array",
                    "items": {},
                },
            },
        },
        "required": ["sheet_id", "range", "values"],
    },
}


def _handle_sheets_append(args: dict, **kwargs) -> str:
    sheet_id = args.get("sheet_id", "").strip()
    range_str = args.get("range", "").strip()
    values = args.get("values")
    if not sheet_id:
        return tool_error("sheet_id is required")
    if not range_str:
        return tool_error("range is required")
    if not values or not isinstance(values, list):
        return tool_error("values must be a non-empty 2D array")

    try:
        values_json = json.dumps(values, ensure_ascii=False)
        output = _run_google_api(
            "sheets", "append", sheet_id, range_str,
            "--values", values_json,
        )
        result = json.loads(output) if output else {}
        return tool_result(
            success=True,
            updated_cells=result.get("updatedCells", 0),
        )
    except Exception as e:
        return tool_error(f"Failed to append to sheet: {e}")


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

registry.register(
    name="sheets_read",
    toolset="google_sheets",
    schema=SHEETS_READ_SCHEMA,
    handler=_handle_sheets_read,
    check_fn=_check_google_sheets,
    requires_env=[],
    is_async=False,
    description="Read data from Google Sheets",
    emoji="\U0001f4ca",
)

registry.register(
    name="sheets_write",
    toolset="google_sheets",
    schema=SHEETS_WRITE_SCHEMA,
    handler=_handle_sheets_write,
    check_fn=_check_google_sheets,
    requires_env=[],
    is_async=False,
    description="Write data to Google Sheets",
    emoji="\U0001f4dd",
)

registry.register(
    name="sheets_append",
    toolset="google_sheets",
    schema=SHEETS_APPEND_SCHEMA,
    handler=_handle_sheets_append,
    check_fn=_check_google_sheets,
    requires_env=[],
    is_async=False,
    description="Append rows to Google Sheets",
    emoji="➕",
)
