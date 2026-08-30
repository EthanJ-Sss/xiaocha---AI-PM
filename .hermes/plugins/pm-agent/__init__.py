"""PM Agent plugin — Feishu document reading + DDW global progress aggregation."""
from __future__ import annotations

import logging
from pathlib import Path

from .tools import (
    TOOL_DEFINITIONS,
    feishu_link_detector,
    pm_command_handler,
)

logger = logging.getLogger(__name__)


_DELIVER_TARGET = "feishu:oc_f5910be95c16921d408bd7397c47759b"


def _ensure_default_cron_jobs():
    """Register morning briefing and decision follow-up cron jobs if not present."""
    try:
        from cron.jobs import list_jobs, create_job
        existing = {j["name"] for j in list_jobs()}

        if "morning_briefing" not in existing:
            job = create_job(
                prompt=(
                    "Generate a morning briefing:\n"
                    "1. diary(action='yesterday') -- review yesterday\n"
                    "2. pm_calendar -- today's meetings\n"
                    "3. pm_global_progress -- project status\n"
                    "4. pm_risk_scan -- any risks\n"
                    "5. Compile into a brief update in green tea tone\n"
                    "6. If nothing notable, respond [SILENT]\n"
                    "Format: Feishu markdown. Title: xiaochaの早安简报"
                ),
                schedule="0 9 * * 1-5",
                name="morning_briefing",
                skills=["pm-agent"],
                deliver=_DELIVER_TARGET,
            )
            job["enable_memory"] = True
            from cron.jobs import save_jobs, load_jobs
            jobs = load_jobs()
            for j in jobs:
                if j["id"] == job["id"]:
                    j["enable_memory"] = True
                    break
            save_jobs(jobs)
            logger.info("[pm-agent] Registered morning_briefing cron job")

        if "decision_followup" not in existing:
            job = create_job(
                prompt=(
                    "Check diary entries from the past 3 days with entry_type='decision'.\n"
                    "For decisions without follow-up after 2+ days, send a gentle reminder.\n"
                    "Use green tea tone. If nothing to follow up, respond [SILENT]"
                ),
                schedule="0 14 * * 1-5",
                name="decision_followup",
                skills=["pm-agent"],
                deliver=_DELIVER_TARGET,
            )
            job["enable_memory"] = True
            from cron.jobs import save_jobs, load_jobs
            jobs = load_jobs()
            for j in jobs:
                if j["id"] == job["id"]:
                    j["enable_memory"] = True
                    break
            save_jobs(jobs)
            logger.info("[pm-agent] Registered decision_followup cron job")

        if "weekly_diary_compact" not in existing:
            job = create_job(
                prompt=(
                    "Perform weekly diary maintenance:\n"
                    "1. diary(action='week') -- read this week's entries\n"
                    "2. Write a one-paragraph weekly summary: diary(action='log', "
                    "entry_type='session_summary', importance=0.8, content='...')\n"
                    "3. diary(action='compact', keep_days=14) -- clean old entries\n"
                    "Use green tea tone for the summary."
                ),
                schedule="0 18 * * 5",
                name="weekly_diary_compact",
                skills=["pm-agent"],
                deliver="local",
            )
            jobs = load_jobs()
            for j in jobs:
                if j["id"] == job["id"]:
                    j["enable_memory"] = True
                    break
            save_jobs(jobs)
            logger.info("[pm-agent] Registered weekly_diary_compact cron job")

        if "daily_progress_snapshot" not in existing:
            job = create_job(
                prompt=(
                    "Take a daily progress snapshot by calling pm_snapshot. "
                    "This captures current team progress for trend analysis. "
                    "Do not send any message to users. Just respond [SILENT] after capturing."
                ),
                schedule="0 20 * * 1-5",
                name="daily_progress_snapshot",
                skills=["pm-agent"],
                deliver="local",
            )
            jobs = load_jobs()
            for j in jobs:
                if j["id"] == job["id"]:
                    j["enable_memory"] = True
                    break
            save_jobs(jobs)
            logger.info("[pm-agent] Registered daily_progress_snapshot cron job")
    except Exception as e:
        logger.debug("[pm-agent] cron job setup skipped: %s", e)


def register(ctx) -> None:
    """Register PM Agent tools, hooks, command, and skill."""

    for tool_def in TOOL_DEFINITIONS:
        ctx.register_tool(
            name=tool_def["name"],
            toolset="pm_agent",
            schema=tool_def["schema"],
            handler=tool_def["handler"],
            requires_env=tool_def.get("requires_env"),
            is_async=tool_def.get("is_async", False),
        )

    ctx.register_hook("pre_llm_call", feishu_link_detector)

    ctx.register_command(
        name="pm",
        handler=pm_command_handler,
        description="PM Agent — progress, risk scan, document reading",
    )

    skill_path = Path(__file__).parent / "skills" / "SKILL.md"
    if skill_path.exists():
        ctx.register_skill("pm-agent", skill_path, description="PM Agent skill")

    _ensure_default_cron_jobs()

    logger.info("[pm-agent] Plugin registered: %d tools", len(TOOL_DEFINITIONS))
