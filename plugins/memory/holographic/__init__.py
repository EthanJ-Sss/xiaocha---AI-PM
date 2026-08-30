"""hermes-memory-store — holographic memory plugin using MemoryProvider interface.

Registers as a MemoryProvider plugin, giving the agent structured fact storage
with entity resolution, trust scoring, and HRR-based compositional retrieval.

Original plugin by dusterbloom (PR #2351), adapted to the MemoryProvider ABC.

Config in $HERMES_HOME/config.yaml (profile-scoped):
  plugins:
    hermes-memory-store:
      db_path: $HERMES_HOME/memory_store.db   # omit to use the default
      auto_extract: false
      default_trust: 0.5
      min_trust_threshold: 0.3
      temporal_decay_half_life: 0
"""

from __future__ import annotations

import json
import logging
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

from agent.memory_provider import MemoryProvider
from tools.registry import tool_error
from .store import MemoryStore
from .retrieval import FactRetriever
from hermes_cli.config import cfg_get

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Conversation auto-logging triggers (used by sync_turn)
# ---------------------------------------------------------------------------

_CONVERSATION_TRIGGERS: dict[str, list[str]] = {
    "decision": [
        "决定", "确认", "就这样", "确定了", "方案是", "我们就用",
        "选择", "采用", "agreed", "decided", "let's go with",
    ],
    "task": [
        "你去做", "你负责", "帮我做", "记得做", "需要完成",
        "deadline", "任务是", "接下来要", "TODO",
    ],
    "conversation": [
        "怎么看", "你觉得", "讨论一下", "设计方案",
        "问题是", "挑战是", "考虑", "权衡", "分析",
    ],
    "insight": [
        "发现", "原来", "才知道", "注意到",
        "bug", "风险", "冲突", "问题是",
    ],
}

# Correction detection patterns (bypass rate limit)
_CORRECTION_PATTERNS = [
    re.compile(r'^不对[，,]|^错了|不要这样|别这样|搞错了|弄错了|说错了|你[说搞]错了'),
    re.compile(r'以后[别不]要|记住.*[不别]|下次[别不]要'),
    re.compile(r"(?:that's|you're|that is) (?:wrong|incorrect|not right)", re.I),
    re.compile(r"no,?\s+(?:it's|that's|it should be)", re.I),
]
_RULE_CANDIDATE_PATTERNS = [
    re.compile(r'永远不要|每次都要|一定要|绝对不[能要]'),
    re.compile(r'(?:always|never|must always|must never)', re.I),
]

# System prompt fragments that leak into user_content via injected skill
# review instructions.  sync_turn must skip these to avoid polluting the diary.
_SYSTEM_NOISE_PREFIXES = (
    "Review the conversation above",
    "consider saving to memory",
    "update the skill library",
)


# ---------------------------------------------------------------------------
# Tool schemas (unchanged from original PR)
# ---------------------------------------------------------------------------

FACT_STORE_SCHEMA = {
    "name": "fact_store",
    "description": (
        "Deep structured memory with algebraic reasoning. "
        "Use alongside the memory tool — memory for always-on context, "
        "fact_store for deep recall and compositional queries.\n\n"
        "ACTIONS (simple → powerful):\n"
        "• add — Store a fact the user would expect you to remember.\n"
        "• search — Keyword lookup ('editor config', 'deploy process').\n"
        "• probe — Entity recall: ALL facts about a person/thing.\n"
        "• related — What connects to an entity? Structural adjacency.\n"
        "• reason — Compositional: facts connected to MULTIPLE entities simultaneously.\n"
        "• contradict — Memory hygiene: find facts making conflicting claims.\n"
        "• update/remove/list — CRUD operations.\n\n"
        "IMPORTANT: Before answering questions about the user, ALWAYS probe or reason first."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["add", "search", "probe", "related", "reason", "contradict", "update", "remove", "list"],
            },
            "content": {"type": "string", "description": "Fact content (required for 'add')."},
            "query": {"type": "string", "description": "Search query (required for 'search')."},
            "entity": {"type": "string", "description": "Entity name for 'probe'/'related'."},
            "entities": {"type": "array", "items": {"type": "string"}, "description": "Entity names for 'reason'."},
            "fact_id": {"type": "integer", "description": "Fact ID for 'update'/'remove'."},
            "category": {"type": "string", "enum": ["user_pref", "project", "tool", "general", "team_member", "team_pref"]},
            "tags": {"type": "string", "description": "Comma-separated tags."},
            "trust_delta": {"type": "number", "description": "Trust adjustment for 'update'."},
            "min_trust": {"type": "number", "description": "Minimum trust filter (default: 0.3)."},
            "limit": {"type": "integer", "description": "Max results (default: 10)."},
        },
        "required": ["action"],
    },
}

FACT_FEEDBACK_SCHEMA = {
    "name": "fact_feedback",
    "description": (
        "Rate a fact after using it. Mark 'helpful' if accurate, 'unhelpful' if outdated. "
        "This trains the memory — good facts rise, bad facts sink."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["helpful", "unhelpful"]},
            "fact_id": {"type": "integer", "description": "The fact ID to rate."},
        },
        "required": ["action", "fact_id"],
    },
}

DIARY_SCHEMA = {
    "name": "diary",
    "description": (
        "Daily diary for tracking events, decisions, tasks, and insights across sessions. "
        "Builds temporal awareness -- you can recall what happened yesterday or this week.\n\n"
        "ACTIONS:\n"
        "- log: Record something that happened (content required). Set entry_type and importance.\n"
        "- today: Show all entries logged today.\n"
        "- yesterday: Show all entries from yesterday.\n"
        "- week: Show all entries from this week (Monday to today).\n"
        "- search: Search by keywords (query) and/or date range (date_from, date_to).\n\n"
        "ENTRY TYPES: event (default), decision, task, insight, chat, conversation, session_summary.\n"
        "IMPORTANCE: 0.0-1.0, default 0.5. Use 0.8+ for key decisions or milestones.\n\n"
        "USE PROACTIVELY: Log important decisions, task completions, and insights without being asked."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["log", "today", "yesterday", "week", "search", "compact"],
                "description": "The diary action to perform.",
            },
            "content": {"type": "string", "description": "Diary entry content (required for 'log')."},
            "entry_type": {
                "type": "string",
                "enum": ["event", "decision", "task", "insight", "chat", "conversation", "session_summary"],
                "description": "Type of diary entry. Default: event.",
            },
            "importance": {
                "type": "number",
                "description": "Importance score 0.0-1.0. Default: 0.5.",
            },
            "query": {"type": "string", "description": "Search keywords (for 'search')."},
            "date_from": {"type": "string", "description": "Start date YYYY-MM-DD (for 'search')."},
            "date_to": {"type": "string", "description": "End date YYYY-MM-DD (for 'search')."},
        },
        "required": ["action"],
    },
}


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

def _load_plugin_config() -> dict:
    from hermes_constants import get_hermes_home
    config_path = get_hermes_home() / "config.yaml"
    if not config_path.exists():
        return {}
    try:
        import yaml
        with open(config_path) as f:
            all_config = yaml.safe_load(f) or {}
        return cfg_get(all_config, "plugins", "hermes-memory-store", default={}) or {}
    except Exception:
        return {}


# ---------------------------------------------------------------------------
# MemoryProvider implementation
# ---------------------------------------------------------------------------

class HolographicMemoryProvider(MemoryProvider):
    """Holographic memory with structured facts, entity resolution, and HRR retrieval."""

    def __init__(self, config: dict | None = None):
        self._config = config or _load_plugin_config()
        self._store = None
        self._retriever = None
        self._min_trust = float(self._config.get("min_trust_threshold", 0.3))

    @property
    def name(self) -> str:
        return "holographic"

    def is_available(self) -> bool:
        return True  # SQLite is always available, numpy is optional

    def save_config(self, values, hermes_home):
        """Write config to config.yaml under plugins.hermes-memory-store."""
        from pathlib import Path
        config_path = Path(hermes_home) / "config.yaml"
        try:
            import yaml
            existing = {}
            if config_path.exists():
                with open(config_path) as f:
                    existing = yaml.safe_load(f) or {}
            existing.setdefault("plugins", {})
            existing["plugins"]["hermes-memory-store"] = values
            with open(config_path, "w") as f:
                yaml.dump(existing, f, default_flow_style=False)
        except Exception:
            pass

    def get_config_schema(self):
        from hermes_constants import display_hermes_home
        _default_db = f"{display_hermes_home()}/memory_store.db"
        return [
            {"key": "db_path", "description": "SQLite database path", "default": _default_db},
            {"key": "auto_extract", "description": "Auto-extract facts at session end", "default": "false", "choices": ["true", "false"]},
            {"key": "default_trust", "description": "Default trust score for new facts", "default": "0.5"},
            {"key": "hrr_dim", "description": "HRR vector dimensions", "default": "1024"},
        ]

    def initialize(self, session_id: str, **kwargs) -> None:
        from hermes_constants import get_hermes_home
        _hermes_home = str(get_hermes_home())
        _default_db = _hermes_home + "/memory_store.db"
        db_path = self._config.get("db_path", _default_db)
        # Expand $HERMES_HOME in user-supplied paths so config values like
        # "$HERMES_HOME/memory_store.db" or "~/.hermes/memory_store.db" both
        # resolve to the active profile's directory.
        if isinstance(db_path, str):
            db_path = db_path.replace("$HERMES_HOME", _hermes_home)
            db_path = db_path.replace("${HERMES_HOME}", _hermes_home)
        default_trust = float(self._config.get("default_trust", 0.5))
        hrr_dim = int(self._config.get("hrr_dim", 1024))
        hrr_weight = float(self._config.get("hrr_weight", 0.3))
        temporal_decay = int(self._config.get("temporal_decay_half_life", 0))

        self._store = MemoryStore(db_path=db_path, default_trust=default_trust, hrr_dim=hrr_dim)
        self._retriever = FactRetriever(
            store=self._store,
            temporal_decay_half_life=temporal_decay,
            hrr_weight=hrr_weight,
            hrr_dim=hrr_dim,
        )
        self._session_id = session_id
        self._user_id = kwargs.get("user_id", "")
        self._chat_id = kwargs.get("chat_id", "")
        self._chat_name = kwargs.get("chat_name", "")
        self._chat_type = kwargs.get("chat_type", "")
        self._user_name = kwargs.get("user_name", "")
        self._last_diary_sync = 0.0
        self._seed_team_roster()

    def _seed_team_roster(self):
        """Import team roster from PM agent and seed as facts on first use."""
        if not self._store or self._store.has_facts(category="team_member"):
            return
        roster = None
        try:
            from hermes_constants import get_hermes_home
            pm_path = get_hermes_home() / "plugins" / "pm-agent"
            if pm_path.exists() and str(pm_path) not in sys.path:
                sys.path.insert(0, str(pm_path))
            from ddw_aggregator import _TEAM_ROSTER
            roster = _TEAM_ROSTER
        except Exception:
            pass
        if not roster:
            return
        for code, (nickname, p4name, role) in roster.items():
            try:
                content = f"{nickname} ({code}) - {role}. P4: {p4name}"
                fact_id = self._store.add_fact(content, category="team_member", tags=f"team,{role}")
                entity_id = self._store._resolve_entity(nickname)
                self._store._conn.execute(
                    "UPDATE entities SET aliases = ?, entity_type = 'person' WHERE entity_id = ?",
                    (f"{p4name},{code}", entity_id),
                )
                self._store._conn.commit()
                self._store._link_fact_entity(fact_id, entity_id)
            except Exception:
                continue
        logger.info("[holographic] Seeded %d team members", len(roster))

    def _provenance_prefix(self) -> str:
        """Build a provenance prefix like '[群:设计讨论群] ' or '[DM:老白] '."""
        chat_type = getattr(self, "_chat_type", "")
        chat_name = getattr(self, "_chat_name", "")
        user_name = getattr(self, "_user_name", "")
        if not chat_type:
            return ""
        if chat_type in ("dm", "c2c", "single", "p2p"):
            label = f"DM:{user_name}" if user_name else "DM"
        elif chat_type in ("group", "gc", "supergroup", "forum"):
            label = f"群:{chat_name}" if chat_name else "群聊"
        else:
            label = f"群:{chat_name}" if chat_name else chat_type
        return f"[{label}] "

    def _provenance_entities(self) -> list[str]:
        """Return chat_name and user_name as entity tags for diary FTS indexing."""
        entities = []
        chat_type = getattr(self, "_chat_type", "")
        if chat_type in ("dm", "c2c", "single", "p2p"):
            if getattr(self, "_user_name", ""):
                entities.append(self._user_name)
        else:
            if getattr(self, "_chat_name", ""):
                entities.append(self._chat_name)
            if getattr(self, "_user_name", ""):
                entities.append(self._user_name)
        return entities

    def _detect_member_mentions(self, text: str) -> list[str]:
        """Detect team member names mentioned in text."""
        if not self._store:
            return []
        members = self._store.list_facts(category="team_member", limit=50)
        mentions = []
        for m in members:
            name = m["content"].split("(")[0].strip()
            if name and name in text:
                mentions.append(name)
        return list(set(mentions))

    def system_prompt_block(self) -> str:
        if not self._store:
            return ""
        try:
            total = self._store._conn.execute(
                "SELECT COUNT(*) FROM facts"
            ).fetchone()[0]
        except Exception:
            total = 0
        if total == 0:
            return (
                "# Holographic Memory\n"
                "Active. Empty fact store — proactively add facts the user would expect you to remember.\n"
                "Use fact_store(action='add') to store durable structured facts about people, projects, preferences, decisions.\n"
                "Use fact_feedback to rate facts after using them (trains trust scores)."
            )
        return (
            f"# Holographic Memory\n"
            f"Active. {total} facts stored with entity resolution and trust scoring.\n"
            f"Use fact_store to search, probe entities, reason across entities, or add facts.\n"
            f"Use fact_feedback to rate facts after using them (trains trust scores)."
        )

    def prefetch(self, query: str, *, session_id: str = "") -> str:
        if not query:
            return ""
        parts = []
        if self._retriever:
            try:
                results = self._retriever.search(query, min_trust=self._min_trust, limit=8)
                if results:
                    lines = []
                    for r in results:
                        trust = r.get("trust_score", r.get("trust", 0))
                        lines.append(f"- [{trust:.1f}] {r.get('content', '')}")
                    parts.append("## Holographic Memory\n" + "\n".join(lines))
            except Exception as e:
                logger.debug("Holographic prefetch failed: %s", e)

        if self._store:
            try:
                today = self._store.diary_today()
                notable_today = [e for e in today
                                 if e["entry_type"] in ("conversation", "decision", "task", "insight")]
                if notable_today:
                    lines = [f"- [{e['entry_type']}] {e['content']}" for e in notable_today[-8:]]
                    parts.append("## Today\n" + "\n".join(lines))
            except Exception:
                pass

            try:
                yesterday = self._store.diary_yesterday()
                if yesterday:
                    lines = [f"- [{e['entry_type']}] {e['content']}" for e in yesterday[-5:]]
                    parts.append("## Yesterday\n" + "\n".join(lines))
            except Exception:
                pass

            try:
                for member_name in self._detect_member_mentions(query):
                    member_facts = self._store.probe_entity(member_name, limit=3)
                    if member_facts:
                        lines = [f"- {f['content']}" for f in member_facts]
                        parts.append(f"## About {member_name}\n" + "\n".join(lines))
                    if member_name == "老白":
                        tracker = self._store.search_facts("nickname_tracker", category="tool", limit=1)
                        if tracker:
                            parts.append(f"[Note: {tracker[0]['content']}. Use a DIFFERENT nickname this time.]")
            except Exception:
                pass

            try:
                diary_results = self._store.diary_query(query=query, limit=5)
                if diary_results:
                    lines = [f"- [{e['entry_type']}] {e['content']}" for e in diary_results]
                    parts.append("## Related Diary\n" + "\n".join(lines))
            except Exception:
                pass

        return "\n\n".join(parts)

    def sync_turn(self, user_content: str, assistant_content: str, *, session_id: str = "") -> None:
        """Auto-log diary entries for all substantive conversations."""
        if not self._store or not user_content:
            return
        if session_id and session_id.startswith("cron_"):
            return

        user_text = user_content.strip()
        if len(user_text) < 8:
            return
        if any(user_text.startswith(p) for p in _SYSTEM_NOISE_PREFIXES):
            return

        # Correction detection — bypasses rate limit
        is_correction = any(p.search(user_text) for p in _CORRECTION_PATTERNS)
        is_rule_candidate = any(p.search(user_text) for p in _RULE_CANDIDATE_PATTERNS)
        if is_correction or is_rule_candidate:
            summary = user_text[:200].replace("\n", " ")
            prefix = self._provenance_prefix()
            try:
                self._store.add_fact(
                    content=f"[correction] {prefix}{summary}",
                    category="team_pref",
                    tags="correction,learned",
                )
                self._store.diary_log(
                    content=f"{prefix}{summary}",
                    entry_type="decision" if is_rule_candidate else "insight",
                    importance=0.8,
                    session_id=session_id,
                    user_id=getattr(self, "_user_id", ""),
                    entities=self._provenance_entities() or None,
                )
            except Exception as e:
                logger.debug("correction logging failed: %s", e)

        now = time.time()
        elapsed = now - self._last_diary_sync if self._last_diary_sync else 999

        combined = f"{user_content}\n{assistant_content}"
        entry_type = None
        importance = 0.3

        for etype, triggers in _CONVERSATION_TRIGGERS.items():
            if any(t in combined for t in triggers):
                entry_type = etype
                importance = 0.6 if etype == "conversation" else 0.7
                break

        if entry_type and elapsed < 120:
            return
        if not entry_type and elapsed < 180:
            return
        if not entry_type:
            entry_type = "chat"

        user_summary = user_text[:300].replace("\n", " ")
        asst_lines = [l.strip() for l in assistant_content.split("\n")
                       if l.strip() and not l.startswith("```") and len(l.strip()) > 5]
        asst_summary = " ".join(asst_lines[:2])[:200] if asst_lines else ""
        content = user_summary
        if asst_summary:
            content += f" -> {asst_summary}"

        prefix = self._provenance_prefix()
        if prefix:
            content = prefix + content

        try:
            self._store.diary_log(
                content=content,
                entry_type=entry_type,
                importance=importance,
                session_id=session_id,
                user_id=getattr(self, "_user_id", ""),
                entities=self._provenance_entities() or None,
            )
            self._last_diary_sync = now
        except Exception as e:
            logger.debug("diary auto-sync failed: %s", e)

        self._track_laobai_nickname(assistant_content)

    _LAOBAI_NICKNAMES = ["白哥哥", "帆帆", "白白", "小白", "白大人"]

    def _track_laobai_nickname(self, assistant_content: str):
        """Track which 老白 nickname was last used for rotation."""
        if not self._store:
            return
        for i, nick in enumerate(self._LAOBAI_NICKNAMES):
            if nick in assistant_content:
                try:
                    existing = self._store.search_facts("nickname_tracker", category="tool", limit=1)
                    new_content = f"[internal] Last 老白 nickname: {nick} (index={i})"
                    if existing:
                        self._store.update_fact(existing[0]["fact_id"], content=new_content)
                    else:
                        self._store.add_fact(new_content, category="tool", tags="nickname_tracker")
                except Exception:
                    pass
                break

    def get_tool_schemas(self) -> List[Dict[str, Any]]:
        return [FACT_STORE_SCHEMA, FACT_FEEDBACK_SCHEMA, DIARY_SCHEMA]

    def handle_tool_call(self, tool_name: str, args: Dict[str, Any], **kwargs) -> str:
        if tool_name == "fact_store":
            return self._handle_fact_store(args)
        elif tool_name == "fact_feedback":
            return self._handle_fact_feedback(args)
        elif tool_name == "diary":
            return self._handle_diary(args)
        return tool_error(f"Unknown tool: {tool_name}")

    def on_session_end(self, messages: List[Dict[str, Any]]) -> None:
        if not self._store or not messages:
            return

        self._generate_session_summary(messages)

        if self._config.get("auto_extract", False):
            self._auto_extract_facts(messages)

    def on_memory_write(self, action: str, target: str, content: str) -> None:
        """Mirror built-in memory writes as facts."""
        if action == "add" and self._store and content:
            try:
                category = "user_pref" if target == "user" else "general"
                self._store.add_fact(content, category=category)
            except Exception as e:
                logger.debug("Holographic memory_write mirror failed: %s", e)

    def shutdown(self) -> None:
        self._store = None
        self._retriever = None

    # -- Tool handlers -------------------------------------------------------

    def _handle_fact_store(self, args: dict) -> str:
        try:
            action = args["action"]
            store = self._store
            retriever = self._retriever

            if action == "add":
                fact_id = store.add_fact(
                    args["content"],
                    category=args.get("category", "general"),
                    tags=args.get("tags", ""),
                )
                return json.dumps({"fact_id": fact_id, "status": "added"})

            elif action == "search":
                results = retriever.search(
                    args["query"],
                    category=args.get("category"),
                    min_trust=float(args.get("min_trust", self._min_trust)),
                    limit=int(args.get("limit", 10)),
                )
                return json.dumps({"results": results, "count": len(results)})

            elif action == "probe":
                results = retriever.probe(
                    args["entity"],
                    category=args.get("category"),
                    limit=int(args.get("limit", 10)),
                )
                return json.dumps({"results": results, "count": len(results)})

            elif action == "related":
                results = retriever.related(
                    args["entity"],
                    category=args.get("category"),
                    limit=int(args.get("limit", 10)),
                )
                return json.dumps({"results": results, "count": len(results)})

            elif action == "reason":
                entities = args.get("entities", [])
                if not entities:
                    return tool_error("reason requires 'entities' list")
                results = retriever.reason(
                    entities,
                    category=args.get("category"),
                    limit=int(args.get("limit", 10)),
                )
                return json.dumps({"results": results, "count": len(results)})

            elif action == "contradict":
                results = retriever.contradict(
                    category=args.get("category"),
                    limit=int(args.get("limit", 10)),
                )
                return json.dumps({"results": results, "count": len(results)})

            elif action == "update":
                updated = store.update_fact(
                    int(args["fact_id"]),
                    content=args.get("content"),
                    trust_delta=float(args["trust_delta"]) if "trust_delta" in args else None,
                    tags=args.get("tags"),
                    category=args.get("category"),
                )
                return json.dumps({"updated": updated})

            elif action == "remove":
                removed = store.remove_fact(int(args["fact_id"]))
                return json.dumps({"removed": removed})

            elif action == "list":
                facts = store.list_facts(
                    category=args.get("category"),
                    min_trust=float(args.get("min_trust", 0.0)),
                    limit=int(args.get("limit", 10)),
                )
                return json.dumps({"facts": facts, "count": len(facts)})

            else:
                return tool_error(f"Unknown action: {action}")

        except KeyError as exc:
            return tool_error(f"Missing required argument: {exc}")
        except Exception as exc:
            return tool_error(str(exc))

    def _handle_fact_feedback(self, args: dict) -> str:
        try:
            fact_id = int(args["fact_id"])
            helpful = args["action"] == "helpful"
            result = self._store.record_feedback(fact_id, helpful=helpful)
            return json.dumps(result)
        except KeyError as exc:
            return tool_error(f"Missing required argument: {exc}")
        except Exception as exc:
            return tool_error(str(exc))

    def _handle_diary(self, args: dict) -> str:
        try:
            action = args["action"]
            store = self._store
            if not store:
                return tool_error("Diary not available — store not initialized")

            if action == "log":
                content = args.get("content", "")
                if not content:
                    return tool_error("content is required for 'log' action")
                prefix = self._provenance_prefix()
                if prefix and not content.startswith(prefix):
                    content = prefix + content
                entry_id = store.diary_log(
                    content=content,
                    entry_type=args.get("entry_type", "event"),
                    importance=float(args.get("importance", 0.5)),
                    session_id=getattr(self, "_session_id", ""),
                    entities=self._provenance_entities() or None,
                )
                return json.dumps({"entry_id": entry_id, "status": "logged"})

            elif action == "today":
                entries = store.diary_today()
                return json.dumps({"entries": entries, "count": len(entries), "date": "today"})

            elif action == "yesterday":
                entries = store.diary_yesterday()
                return json.dumps({"entries": entries, "count": len(entries), "date": "yesterday"})

            elif action == "week":
                entries = store.diary_this_week()
                return json.dumps({"entries": entries, "count": len(entries), "date": "this_week"})

            elif action == "search":
                entries = store.diary_query(
                    date_from=args.get("date_from"),
                    date_to=args.get("date_to"),
                    entry_type=args.get("entry_type"),
                    query=args.get("query"),
                    limit=int(args.get("limit", 20)),
                )
                return json.dumps({"entries": entries, "count": len(entries)})

            elif action == "compact":
                keep_days = int(args.get("keep_days", 14))
                deleted = store.diary_compact_old(keep_days=keep_days)
                return json.dumps({"deleted": deleted, "kept_days": keep_days})

            else:
                return tool_error(f"Unknown diary action: {action}")

        except Exception as exc:
            return tool_error(str(exc))

    # -- Session summary (on_session_end) ------------------------------------

    def _generate_session_summary(self, messages: list) -> None:
        """Generate a session_summary diary entry from conversation messages."""
        user_msgs = [
            m.get("content", "")
            for m in messages
            if m.get("role") == "user" and isinstance(m.get("content"), str)
        ]
        if len(user_msgs) < 2:
            return

        topics = []
        decisions = []
        pending = []
        last_user_msg = ""

        for msg_content in user_msgs:
            text = msg_content[:200]
            last_user_msg = text

            for trigger in ["决定", "确认", "agreed", "decided", "确定了"]:
                if trigger in text:
                    decisions.append(text[:100])
                    break

            for trigger in ["帮我", "记得", "需要", "TODO", "接下来", "deadline"]:
                if trigger in text:
                    pending.append(text[:100])
                    break

            if len(text) > 10 and text not in topics:
                topics.append(text[:80])

        topics = topics[-5:]

        summary_parts = []
        if topics:
            summary_parts.append("Topics: " + "; ".join(topics[-3:]))
        if decisions:
            summary_parts.append("Decisions: " + "; ".join(decisions[-3:]))
        if pending:
            summary_parts.append("Pending: " + "; ".join(pending[-3:]))
        if last_user_msg:
            summary_parts.append(f"Last topic: {last_user_msg[:80]}")

        if not summary_parts:
            return

        summary = "\n".join(summary_parts)
        prefix = self._provenance_prefix()
        if prefix:
            summary = prefix + summary
        try:
            self._store.diary_log(
                content=summary,
                entry_type="session_summary",
                importance=0.9,
                session_id=getattr(self, "_session_id", ""),
                user_id=getattr(self, "_user_id", ""),
                entities=self._provenance_entities() or None,
            )
        except Exception as e:
            logger.debug("session summary generation failed: %s", e)

    # -- Auto-extraction (on_session_end) ------------------------------------

    def _auto_extract_facts(self, messages: list) -> None:
        _PREF_PATTERNS = [
            re.compile(r'\bI\s+(?:prefer|like|love|use|want|need)\s+(.+)', re.IGNORECASE),
            re.compile(r'\bmy\s+(?:favorite|preferred|default)\s+\w+\s+is\s+(.+)', re.IGNORECASE),
            re.compile(r'\bI\s+(?:always|never|usually)\s+(.+)', re.IGNORECASE),
        ]
        _DECISION_PATTERNS = [
            re.compile(r'\bwe\s+(?:decided|agreed|chose)\s+(?:to\s+)?(.+)', re.IGNORECASE),
            re.compile(r'\bthe\s+project\s+(?:uses|needs|requires)\s+(.+)', re.IGNORECASE),
        ]

        extracted = 0
        for msg in messages:
            if msg.get("role") != "user":
                continue
            content = msg.get("content", "")
            if not isinstance(content, str) or len(content) < 10:
                continue

            for pattern in _PREF_PATTERNS:
                if pattern.search(content):
                    try:
                        self._store.add_fact(content[:400], category="user_pref")
                        extracted += 1
                    except Exception:
                        pass
                    break

            for pattern in _DECISION_PATTERNS:
                if pattern.search(content):
                    try:
                        self._store.add_fact(content[:400], category="project")
                        extracted += 1
                    except Exception:
                        pass
                    break

        if extracted:
            logger.info("Auto-extracted %d facts from conversation", extracted)


# ---------------------------------------------------------------------------
# Plugin entry point
# ---------------------------------------------------------------------------

def register(ctx) -> None:
    """Register the holographic memory provider with the plugin system."""
    config = _load_plugin_config()
    provider = HolographicMemoryProvider(config=config)
    ctx.register_memory_provider(provider)
