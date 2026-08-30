"""DDW Aggregator — reads DDW artifact files to build global progress views."""
from __future__ import annotations

import glob
import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# Team roster: short code -> (nickname, p4_username, role)
_TEAM_ROSTER: dict[str, tuple[str, str, str]] = {
    "BF": ("老白", "fan.bai", "程序"),
    "LT": ("刘田", "tian.liu", "美术"),
    "SC": ("思聪", "sicong.cheng", "程序"),
    "ZX": ("志翔", "zhixiang.duan", "程序"),
    "JL": ("林哥", "lin.jia", "程序"),
    "JY": ("Joyce", "yingjie.jin", "策划"),
    "CW": ("晨伟", "chenwei.tang", "美术"),
    "YD": ("煜冬", "altair.shi", "策划"),
    "XX": ("辛鑫", "xin.xin", "美术"),
    "WY": ("午阳", "wuyang.zhang", "策划"),
    "HJ": ("杭杰", "hangjie.ma", "策划"),
    "JO": ("Joan", "joan", "PM"),
    "SH": ("鹤少", "he.shen", "程序"),
    "YF": ("一凡", "yifan.wang", "策划"),
    "ZM": ("张敏", "min.zhang", "程序"),
    "JQ": ("佳琪", "jiaqi.tang", ""),
}


def _detect_features_root() -> Path | None:
    """Auto-detect the P4 Features directory."""
    env_path = os.getenv("DDW_FEATURES_ROOT")
    if env_path:
        p = Path(env_path)
        if p.is_dir():
            return p

    home = Path.home()
    candidates = sorted(
        home.glob("Perforce/*/DayDream/Branches/SBT/Features"),
        key=lambda p: p.stat().st_mtime if p.exists() else 0,
        reverse=True,
    )
    for c in candidates:
        if c.is_dir():
            return c

    return None


def _read_ddw_file(path: Path) -> str:
    """Read a DDW file, handling both UTF-16LE and UTF-8 encodings."""
    raw = path.read_bytes()
    # Check for BOM
    if raw[:2] == b"\xff\xfe":
        return raw.decode("utf-16-le")
    # Try UTF-16LE first (DDW files are commonly this encoding)
    try:
        text = raw.decode("utf-16-le")
        # Heuristic: if decoding produces mostly printable chars, it's UTF-16LE
        printable_ratio = sum(1 for c in text[:200] if c.isprintable() or c in "\n\r\t") / max(len(text[:200]), 1)
        if printable_ratio > 0.8:
            return text
    except (UnicodeDecodeError, ValueError):
        pass
    # Fallback to UTF-8
    return raw.decode("utf-8", errors="replace")


class DDWAggregator:
    """Aggregate DDW artifact data for global progress views."""

    def __init__(self, features_root: Path | None = None) -> None:
        self._root = features_root or _detect_features_root()

    @property
    def available(self) -> bool:
        return self._root is not None and self._root.is_dir()

    def scan_active_features(self) -> dict[str, list[dict[str, str]]]:
        """Read ACTIVE-*.md files. Returns {short_code: [{ft_id, title, stage, date}]}."""
        if not self.available:
            return {}

        active_dir = self._root / "Active"
        if not active_dir.is_dir():
            return {}

        result: dict[str, list[dict[str, str]]] = {}
        for path in sorted(active_dir.glob("ACTIVE-*.md")):
            code = path.stem.replace("ACTIVE-", "")
            text = _read_ddw_file(path)
            features = self._parse_active_file(text)
            if features:
                result[code] = features

        return result

    def read_all_tasks(self) -> dict[str, list[dict[str, str]]]:
        """Read TASKS-*.md files. Returns {short_code: [{ft_id, title, stage, risk, modules}]}."""
        if not self.available:
            return {}

        tasks_dir = self._root / "Tasks"
        if not tasks_dir.is_dir():
            return {}

        result: dict[str, list[dict[str, str]]] = {}
        for path in sorted(tasks_dir.glob("TASKS-*.md")):
            code = path.stem.replace("TASKS-", "")
            text = _read_ddw_file(path)
            tasks = self._parse_tasks_file(text)
            if tasks:
                result[code] = tasks

        return result

    def read_feature_state(self, ft_id: str) -> dict[str, str] | None:
        """Read a Feature's state.md. Returns {stage, status, last_update, decisions, blockers}."""
        if not self.available:
            return None

        state_path = self._root / ft_id / "state.md"
        if not state_path.exists():
            return None

        text = _read_ddw_file(state_path)
        return self._parse_state_file(text, ft_id)

    def read_workflow_config(self) -> dict[str, str]:
        """Read WORKFLOW_CONFIG.md for current version info."""
        if not self.available:
            return {}

        config_path = self._root / "WORKFLOW_CONFIG.md"
        if not config_path.exists():
            return {}

        text = _read_ddw_file(config_path)
        # Match patterns like: **版本 ID**: DD-2605  or  版本ID: DD-2605
        version_match = re.search(
            r"(?:\*\*)?(?:版本\s*ID|Hr,g\s*ID|version\s*ID)(?:\*\*)?\s*[:：]\s*([A-Za-z0-9][\w-]*)",
            text,
            re.IGNORECASE,
        )
        return {
            "version": version_match.group(1) if version_match else "unknown",
            "raw": text[:500],
        }

    def build_global_progress(self, member: str | None = None) -> str:
        """Build a global progress summary text."""
        if not self.available:
            return "[DDW Features directory not found. Set DDW_FEATURES_ROOT env var.]"

        config = self.read_workflow_config()
        all_tasks = self.read_all_tasks()
        active = self.scan_active_features()

        lines: list[str] = []
        version = config.get("version", "unknown")
        lines.append(f"# Project Progress — {version}")
        lines.append("")

        # Filter by member if specified
        codes_to_show = list(all_tasks.keys())
        if member:
            member_lower = member.lower().strip().lstrip("@")
            matched_codes = []
            for code, (nickname, p4name, _) in _TEAM_ROSTER.items():
                if member_lower in (nickname.lower(), p4name.lower(), code.lower()):
                    matched_codes.append(code)
            if matched_codes:
                codes_to_show = [c for c in codes_to_show if c in matched_codes]

        total_features = 0
        in_progress = 0
        completed = 0

        for code in sorted(codes_to_show):
            nickname, _, role = _TEAM_ROSTER.get(code, (code, "", ""))
            tasks = all_tasks.get(code, [])
            active_fts = active.get(code, [])

            if not tasks and not active_fts:
                continue

            lines.append(f"## {nickname} ({code}) — {role}")

            # In-progress tasks
            in_progress_tasks = [t for t in tasks if t.get("section") == "in_progress"]
            completed_tasks = [t for t in tasks if t.get("section") == "completed"]

            total_features += len(in_progress_tasks) + len(completed_tasks)
            in_progress += len(in_progress_tasks)
            completed += len(completed_tasks)

            if in_progress_tasks:
                lines.append("### In Progress")
                for t in in_progress_tasks:
                    stage = t.get("stage", "?")
                    risk = t.get("risk", "?")
                    lines.append(f"- **{t['ft_id']}** {t.get('title', '')} | stage: {stage} | risk: {risk}")
                    modules = t.get("modules", "")
                    if modules:
                        lines.append(f"  modules: {modules}")

            if completed_tasks:
                lines.append("### Completed")
                for t in completed_tasks:
                    lines.append(f"- ~~{t['ft_id']}~~ {t.get('title', '')}")

            lines.append("")

        # Summary header
        summary = f"\n**Summary**: {total_features} features total — {in_progress} in progress, {completed} completed\n"
        lines.insert(2, summary)

        return "\n".join(lines)

    def detect_risks(self, threshold_hours: int = 48) -> str:
        """Scan for risks: stuck features, module conflicts."""
        if not self.available:
            return "[DDW Features directory not found]"

        all_tasks = self.read_all_tasks()
        risks: list[str] = []

        # Collect all in-progress features with their modules
        module_features: dict[str, list[str]] = {}
        stuck_features: list[str] = []

        for code, tasks in all_tasks.items():
            nickname = _TEAM_ROSTER.get(code, (code, "", ""))[0]
            for t in tasks:
                if t.get("section") != "in_progress":
                    continue

                ft_id = t["ft_id"]
                modules = t.get("modules", "")

                # Check for module conflicts
                if modules:
                    for mod in [m.strip() for m in modules.split(",")]:
                        if mod:
                            module_features.setdefault(mod, []).append(f"{ft_id} (@{nickname})")

                # Check state.md for stuck features
                state = self.read_feature_state(ft_id)
                if state:
                    last_update = state.get("last_update", "")
                    if last_update:
                        try:
                            update_dt = datetime.strptime(last_update[:16], "%Y-%m-%d %H:%M")
                            hours_since = (datetime.now() - update_dt).total_seconds() / 3600
                            if hours_since > threshold_hours:
                                stage = state.get("stage", "?")
                                stuck_features.append(
                                    f"**{ft_id}** (@{nickname}) — stuck in '{stage}' for {int(hours_since)}h"
                                )
                        except (ValueError, TypeError):
                            pass

        # Module conflicts
        conflict_lines: list[str] = []
        for mod, fts in module_features.items():
            if len(fts) > 1:
                conflict_lines.append(f"- **{mod}**: {', '.join(fts)}")

        # Build report
        if not stuck_features and not conflict_lines:
            return "No risks detected."

        lines = ["# Risk Scan Results", ""]

        if stuck_features:
            lines.append(f"## Stuck Features (>{threshold_hours}h without update)")
            for s in stuck_features:
                lines.append(f"- {s}")
            lines.append("")

        if conflict_lines:
            lines.append("## Module Conflicts (multiple features touching same module)")
            lines.extend(conflict_lines)
            lines.append("")

        return "\n".join(lines)

    # --- Parsing helpers ---

    def _parse_active_file(self, text: str) -> list[dict[str, str]]:
        """Parse ACTIVE-XX.md content."""
        features: list[dict[str, str]] = []
        # Pattern: **FT-xxx** | title | stage | date
        for match in re.finditer(
            r"\*\*\s*(FT-[\w-]+)\s*\*\*\s*\|\s*([^|]+)\|\s*(\w+)\s*\|\s*([\d-]+)",
            text,
        ):
            features.append({
                "ft_id": match.group(1).strip(),
                "title": match.group(2).strip(),
                "stage": match.group(3).strip(),
                "date": match.group(4).strip(),
            })
        return features

    def _parse_tasks_file(self, text: str) -> list[dict[str, str]]:
        """Parse TASKS-XX.md content into task entries."""
        tasks: list[dict[str, str]] = []
        current_section = "in_progress"

        # Detect section headers
        lines = text.split("\n")
        current_task: dict[str, str] | None = None

        for line in lines:
            stripped = line.strip()

            # Section detection
            if re.search(r"#+.*(?:进行中|In Progress|in_progress)", stripped, re.IGNORECASE):
                current_section = "in_progress"
                continue
            if re.search(r"#+.*(?:已完成|完成|Completed|completed|近期完成)", stripped, re.IGNORECASE):
                current_section = "completed"
                continue

            # Feature ID line: #### FT-xxx title
            ft_match = re.match(r"#{1,4}\s+(FT-[\w-]+)\s*(.*)", stripped)
            if ft_match:
                if current_task:
                    tasks.append(current_task)
                current_task = {
                    "ft_id": ft_match.group(1),
                    "title": ft_match.group(2).strip(),
                    "section": current_section,
                    "stage": "",
                    "risk": "",
                    "modules": "",
                    "start_date": "",
                    "assignee": "",
                }
                continue

            # Field lines: - key: value
            if current_task:
                field_match = re.match(r"-\s*(?:\*\*)?([^*:]+)(?:\*\*)?\s*[:：]\s*(.*)", stripped)
                if field_match:
                    key = field_match.group(1).strip().lower()
                    value = field_match.group(2).strip()

                    if "阶段" in key or "stage" in key or "6阶k" in key:
                        # Strip template hints
                        current_task["stage"] = re.sub(r"[（(].*?[）)]", "", value).strip()
                    elif "风险" in key or "risk" in key or "Θi" in key:
                        current_task["risk"] = value
                    elif "模块" in key or "module" in key or "!jWW" in key:
                        current_task["modules"] = value
                    elif "日期" in key or "date" in key or "_Y" in key:
                        current_task["start_date"] = value
                    elif "负责" in key or "assignee" in key or "#" in key:
                        current_task["assignee"] = value

        if current_task:
            tasks.append(current_task)

        # Filter out template placeholders
        return [t for t in tasks if "YYYYMMDD" not in t.get("ft_id", "")]

    def _parse_state_file(self, text: str, ft_id: str) -> dict[str, str]:
        """Parse a Feature's state.md."""
        result: dict[str, str] = {"ft_id": ft_id, "stage": "", "status": "", "last_update": ""}

        for line in text.split("\n"):
            stripped = line.strip()

            # Match: - **key**: value
            match = re.match(r"-\s*\*\*\s*([^*]+)\s*\*\*\s*[:：]\s*(.*)", stripped)
            if not match:
                continue

            key = match.group(1).strip().lower()
            value = match.group(2).strip()

            if "步骤" in key or "step" in key or "ek" in key:
                # Strip template hints like "（可选值：triage/context/...）"
                clean_val = re.sub(r"[（(].*?[）)]", "", value).strip()
                result["stage"] = clean_val
            elif "位置" in key or "location" in key or "MOn" in key:
                result["status"] = value
            elif "更新" in key or "update" in key or "f" in key:
                result["last_update"] = value

        return result

    # ------------------------------------------------------------------
    # Progress Snapshots & Trends
    # ------------------------------------------------------------------

    def capture_snapshot(self) -> str:
        """Capture a daily progress snapshot for all team members."""
        try:
            from plugins.memory.holographic.store import MemoryStore as HoloStore
            from hermes_constants import get_hermes_home
            import json as _json

            db_path = get_hermes_home() / "memory_store.db"
            store = HoloStore(str(db_path))
            all_tasks = self.read_all_tasks()
            count = 0
            for code, tasks in all_tasks.items():
                in_prog = sum(1 for t in tasks if t.get("section") == "in_progress")
                done = sum(1 for t in tasks if t.get("section") == "completed")
                features = [
                    {"ft_id": t.get("ft_id", ""), "title": t.get("title", ""), "stage": t.get("stage", "")}
                    for t in tasks if t.get("section") == "in_progress"
                ]
                store.save_snapshot(code, in_prog, done, 0, _json.dumps(features, ensure_ascii=False))
                count += 1
            store.close()
            return f"Snapshot captured for {count} members."
        except Exception as e:
            return f"[Snapshot error: {e}]"

    def compare_trend(self, member: str | None = None, days: int = 7) -> str:
        """Compare progress between current and previous period."""
        try:
            from plugins.memory.holographic.store import MemoryStore as HoloStore
            from hermes_constants import get_hermes_home

            db_path = get_hermes_home() / "memory_store.db"
            store = HoloStore(str(db_path))
            member_code = None
            if member:
                member = member.strip().lstrip("@")
                for code, (nickname, p4name, _) in _TEAM_ROSTER.items():
                    if member.lower() in (nickname.lower(), p4name.lower(), code.lower()):
                        member_code = code
                        break
            trends = store.compare_snapshots(days=days, member_code=member_code)
            store.close()
            if not trends:
                return "No snapshot data yet. Run pm_snapshot first."
            lines = [f"**Trend: last {days}d vs previous {days}d**\n"]
            for t in trends:
                nickname = _TEAM_ROSTER.get(t["member_code"], (t["member_code"], "", ""))[0]
                cd = t["completed_delta"]
                sd = t["stuck_delta"]
                warn = " !!!" if sd > 0 else ""
                lines.append(
                    f"- {nickname}: done {t['completed_prev']}->{t['completed_curr']} "
                    f"({'+'if cd>0 else ''}{cd}) | wip {t['in_progress_curr']} | "
                    f"stuck {t['stuck_prev']}->{t['stuck_curr']}{warn}"
                )
            return "\n".join(lines)
        except Exception as e:
            return f"[Trend error: {e}]"
