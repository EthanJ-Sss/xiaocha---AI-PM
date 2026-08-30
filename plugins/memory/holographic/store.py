"""
SQLite-backed fact store with entity resolution, trust scoring, and daily diary.
Single-user Hermes memory store plugin.
"""

import json
import re
import sqlite3
import threading
from datetime import datetime, timedelta
from pathlib import Path

try:
    from . import holographic as hrr
except ImportError:
    import holographic as hrr  # type: ignore[no-redef]

_SCHEMA = """
CREATE TABLE IF NOT EXISTS facts (
    fact_id         INTEGER PRIMARY KEY AUTOINCREMENT,
    content         TEXT NOT NULL UNIQUE,
    category        TEXT DEFAULT 'general',
    tags            TEXT DEFAULT '',
    trust_score     REAL DEFAULT 0.5,
    retrieval_count INTEGER DEFAULT 0,
    helpful_count   INTEGER DEFAULT 0,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    hrr_vector      BLOB
);

CREATE TABLE IF NOT EXISTS entities (
    entity_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    entity_type TEXT DEFAULT 'unknown',
    aliases     TEXT DEFAULT '',
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS fact_entities (
    fact_id   INTEGER REFERENCES facts(fact_id),
    entity_id INTEGER REFERENCES entities(entity_id),
    PRIMARY KEY (fact_id, entity_id)
);

CREATE INDEX IF NOT EXISTS idx_facts_trust    ON facts(trust_score DESC);
CREATE INDEX IF NOT EXISTS idx_facts_category ON facts(category);
CREATE INDEX IF NOT EXISTS idx_entities_name  ON entities(name);

CREATE VIRTUAL TABLE IF NOT EXISTS facts_fts
    USING fts5(content, tags, content=facts, content_rowid=fact_id);

CREATE TRIGGER IF NOT EXISTS facts_ai AFTER INSERT ON facts BEGIN
    INSERT INTO facts_fts(rowid, content, tags)
        VALUES (new.fact_id, new.content, new.tags);
END;

CREATE TRIGGER IF NOT EXISTS facts_ad AFTER DELETE ON facts BEGIN
    INSERT INTO facts_fts(facts_fts, rowid, content, tags)
        VALUES ('delete', old.fact_id, old.content, old.tags);
END;

CREATE TRIGGER IF NOT EXISTS facts_au AFTER UPDATE ON facts BEGIN
    INSERT INTO facts_fts(facts_fts, rowid, content, tags)
        VALUES ('delete', old.fact_id, old.content, old.tags);
    INSERT INTO facts_fts(rowid, content, tags)
        VALUES (new.fact_id, new.content, new.tags);
END;

CREATE TABLE IF NOT EXISTS memory_banks (
    bank_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    bank_name  TEXT NOT NULL UNIQUE,
    vector     BLOB NOT NULL,
    dim        INTEGER NOT NULL,
    fact_count INTEGER DEFAULT 0,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS diary_entries (
    entry_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    date        TEXT NOT NULL,
    entry_type  TEXT DEFAULT 'event',
    content     TEXT NOT NULL,
    entities    TEXT DEFAULT '[]',
    user_id     TEXT DEFAULT '',
    session_id  TEXT DEFAULT '',
    importance  REAL DEFAULT 0.5,
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_diary_date ON diary_entries(date);
CREATE INDEX IF NOT EXISTS idx_diary_type ON diary_entries(entry_type);

CREATE TABLE IF NOT EXISTS progress_snapshots (
    snapshot_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    date         TEXT NOT NULL,
    member_code  TEXT NOT NULL,
    in_progress  INTEGER DEFAULT 0,
    completed    INTEGER DEFAULT 0,
    stuck        INTEGER DEFAULT 0,
    features_json TEXT DEFAULT '[]',
    created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(date, member_code)
);

CREATE INDEX IF NOT EXISTS idx_snapshot_date ON progress_snapshots(date);
CREATE INDEX IF NOT EXISTS idx_snapshot_member ON progress_snapshots(member_code);

CREATE VIRTUAL TABLE IF NOT EXISTS diary_fts
    USING fts5(content, entities, content=diary_entries, content_rowid=entry_id);

CREATE TRIGGER IF NOT EXISTS diary_ai AFTER INSERT ON diary_entries BEGIN
    INSERT INTO diary_fts(rowid, content, entities)
        VALUES (new.entry_id, new.content, new.entities);
END;

CREATE TRIGGER IF NOT EXISTS diary_ad AFTER DELETE ON diary_entries BEGIN
    INSERT INTO diary_fts(diary_fts, rowid, content, entities)
        VALUES ('delete', old.entry_id, old.content, old.entities);
END;
"""

# Trust adjustment constants
_HELPFUL_DELTA   =  0.05
_UNHELPFUL_DELTA = -0.10
_TRUST_MIN       =  0.0
_TRUST_MAX       =  1.0

# Entity extraction patterns
_RE_CAPITALIZED  = re.compile(r'\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)+)\b')
_RE_DOUBLE_QUOTE = re.compile(r'"([^"]+)"')
_RE_SINGLE_QUOTE = re.compile(r"'([^']+)'")
_RE_AKA          = re.compile(
    r'(\w+(?:\s+\w+)*)\s+(?:aka|also known as)\s+(\w+(?:\s+\w+)*)',
    re.IGNORECASE,
)


def _clamp_trust(value: float) -> float:
    return max(_TRUST_MIN, min(_TRUST_MAX, value))


class MemoryStore:
    """SQLite-backed fact store with entity resolution and trust scoring."""

    def __init__(
        self,
        db_path: "str | Path | None" = None,
        default_trust: float = 0.5,
        hrr_dim: int = 1024,
    ) -> None:
        if db_path is None:
            from hermes_constants import get_hermes_home
            db_path = str(get_hermes_home() / "memory_store.db")
        self.db_path = Path(db_path).expanduser()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.default_trust = _clamp_trust(default_trust)
        self.hrr_dim = hrr_dim
        self._hrr_available = hrr._HAS_NUMPY
        self._conn: sqlite3.Connection = sqlite3.connect(
            str(self.db_path),
            check_same_thread=False,
            timeout=10.0,
        )
        self._lock = threading.RLock()
        self._conn.row_factory = sqlite3.Row
        self._init_db()

    # ------------------------------------------------------------------
    # Initialisation
    # ------------------------------------------------------------------

    def _init_db(self) -> None:
        """Create tables, indexes, and triggers if they do not exist. Enable WAL mode."""
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(_SCHEMA)
        # Migrate: add hrr_vector column if missing (safe for existing databases)
        columns = {row[1] for row in self._conn.execute("PRAGMA table_info(facts)").fetchall()}
        if "hrr_vector" not in columns:
            self._conn.execute("ALTER TABLE facts ADD COLUMN hrr_vector BLOB")
        # Rebuild diary FTS index for pre-existing data
        try:
            count = self._conn.execute("SELECT COUNT(*) FROM diary_entries").fetchone()[0]
            fts_count = self._conn.execute("SELECT COUNT(*) FROM diary_fts").fetchone()[0]
            if count > 0 and fts_count == 0:
                self._conn.execute("INSERT INTO diary_fts(diary_fts) VALUES('rebuild')")
        except Exception:
            pass
        self._conn.commit()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def add_fact(
        self,
        content: str,
        category: str = "general",
        tags: str = "",
    ) -> int:
        """Insert a fact and return its fact_id.

        Deduplicates by content (UNIQUE constraint). On duplicate, returns
        the existing fact_id without modifying the row. Extracts entities from
        the content and links them to the fact.
        """
        with self._lock:
            content = content.strip()
            if not content:
                raise ValueError("content must not be empty")

            try:
                cur = self._conn.execute(
                    """
                    INSERT INTO facts (content, category, tags, trust_score)
                    VALUES (?, ?, ?, ?)
                    """,
                    (content, category, tags, self.default_trust),
                )
                self._conn.commit()
                fact_id: int = cur.lastrowid  # type: ignore[assignment]
            except sqlite3.IntegrityError:
                # Duplicate content — return existing id
                row = self._conn.execute(
                    "SELECT fact_id FROM facts WHERE content = ?", (content,)
                ).fetchone()
                return int(row["fact_id"])

            # Entity extraction and linking
            for name in self._extract_entities(content):
                entity_id = self._resolve_entity(name)
                self._link_fact_entity(fact_id, entity_id)

            # Compute HRR vector after entity linking
            self._compute_hrr_vector(fact_id, content)
            self._rebuild_bank(category)

            return fact_id

    def search_facts(
        self,
        query: str,
        category: str | None = None,
        min_trust: float = 0.3,
        limit: int = 10,
    ) -> list[dict]:
        """Full-text search over facts using FTS5.

        Returns a list of fact dicts ordered by FTS5 rank, then trust_score
        descending. Also increments retrieval_count for matched facts.
        """
        with self._lock:
            query = query.strip()
            if not query:
                return []

            params: list = [query, min_trust]
            category_clause = ""
            if category is not None:
                category_clause = "AND f.category = ?"
                params.append(category)
            params.append(limit)

            sql = f"""
                SELECT f.fact_id, f.content, f.category, f.tags,
                       f.trust_score, f.retrieval_count, f.helpful_count,
                       f.created_at, f.updated_at
                FROM facts f
                JOIN facts_fts fts ON fts.rowid = f.fact_id
                WHERE facts_fts MATCH ?
                  AND f.trust_score >= ?
                  {category_clause}
                ORDER BY fts.rank, f.trust_score DESC
                LIMIT ?
            """

            rows = self._conn.execute(sql, params).fetchall()
            results = [self._row_to_dict(r) for r in rows]

            if results:
                ids = [r["fact_id"] for r in results]
                placeholders = ",".join("?" * len(ids))
                self._conn.execute(
                    f"UPDATE facts SET retrieval_count = retrieval_count + 1 WHERE fact_id IN ({placeholders})",
                    ids,
                )
                self._conn.commit()

            return results

    def update_fact(
        self,
        fact_id: int,
        content: str | None = None,
        trust_delta: float | None = None,
        tags: str | None = None,
        category: str | None = None,
    ) -> bool:
        """Partially update a fact. Trust is clamped to [0, 1].

        Returns True if the row existed, False otherwise.
        """
        with self._lock:
            row = self._conn.execute(
                "SELECT fact_id, trust_score FROM facts WHERE fact_id = ?", (fact_id,)
            ).fetchone()
            if row is None:
                return False

            assignments: list[str] = ["updated_at = CURRENT_TIMESTAMP"]
            params: list = []

            if content is not None:
                assignments.append("content = ?")
                params.append(content.strip())
            if tags is not None:
                assignments.append("tags = ?")
                params.append(tags)
            if category is not None:
                assignments.append("category = ?")
                params.append(category)
            if trust_delta is not None:
                new_trust = _clamp_trust(row["trust_score"] + trust_delta)
                assignments.append("trust_score = ?")
                params.append(new_trust)

            params.append(fact_id)
            self._conn.execute(
                f"UPDATE facts SET {', '.join(assignments)} WHERE fact_id = ?",
                params,
            )
            self._conn.commit()

            # If content changed, re-extract entities
            if content is not None:
                self._conn.execute(
                    "DELETE FROM fact_entities WHERE fact_id = ?", (fact_id,)
                )
                for name in self._extract_entities(content):
                    entity_id = self._resolve_entity(name)
                    self._link_fact_entity(fact_id, entity_id)
                self._conn.commit()

            # Recompute HRR vector if content changed
            if content is not None:
                self._compute_hrr_vector(fact_id, content)
            # Rebuild bank for relevant category
            cat = category or self._conn.execute(
                "SELECT category FROM facts WHERE fact_id = ?", (fact_id,)
            ).fetchone()["category"]
            self._rebuild_bank(cat)

            return True

    def remove_fact(self, fact_id: int) -> bool:
        """Delete a fact and its entity links. Returns True if the row existed."""
        with self._lock:
            row = self._conn.execute(
                "SELECT fact_id, category FROM facts WHERE fact_id = ?", (fact_id,)
            ).fetchone()
            if row is None:
                return False

            self._conn.execute(
                "DELETE FROM fact_entities WHERE fact_id = ?", (fact_id,)
            )
            self._conn.execute("DELETE FROM facts WHERE fact_id = ?", (fact_id,))
            self._conn.commit()
            self._rebuild_bank(row["category"])
            return True

    def list_facts(
        self,
        category: str | None = None,
        min_trust: float = 0.0,
        limit: int = 50,
    ) -> list[dict]:
        """Browse facts ordered by trust_score descending.

        Optionally filter by category and minimum trust score.
        """
        with self._lock:
            params: list = [min_trust]
            category_clause = ""
            if category is not None:
                category_clause = "AND category = ?"
                params.append(category)
            params.append(limit)

            sql = f"""
                SELECT fact_id, content, category, tags, trust_score,
                       retrieval_count, helpful_count, created_at, updated_at
                FROM facts
                WHERE trust_score >= ?
                  {category_clause}
                ORDER BY trust_score DESC
                LIMIT ?
            """
            rows = self._conn.execute(sql, params).fetchall()
            return [self._row_to_dict(r) for r in rows]

    def record_feedback(self, fact_id: int, helpful: bool) -> dict:
        """Record user feedback and adjust trust asymmetrically.

        helpful=True  -> trust += 0.05, helpful_count += 1
        helpful=False -> trust -= 0.10

        Returns a dict with fact_id, old_trust, new_trust, helpful_count.
        Raises KeyError if fact_id does not exist.
        """
        with self._lock:
            row = self._conn.execute(
                "SELECT fact_id, trust_score, helpful_count FROM facts WHERE fact_id = ?",
                (fact_id,),
            ).fetchone()
            if row is None:
                raise KeyError(f"fact_id {fact_id} not found")

            old_trust: float = row["trust_score"]
            delta = _HELPFUL_DELTA if helpful else _UNHELPFUL_DELTA
            new_trust = _clamp_trust(old_trust + delta)

            helpful_increment = 1 if helpful else 0
            self._conn.execute(
                """
                UPDATE facts
                SET trust_score    = ?,
                    helpful_count  = helpful_count + ?,
                    updated_at     = CURRENT_TIMESTAMP
                WHERE fact_id = ?
                """,
                (new_trust, helpful_increment, fact_id),
            )
            self._conn.commit()

            return {
                "fact_id":      fact_id,
                "old_trust":    old_trust,
                "new_trust":    new_trust,
                "helpful_count": row["helpful_count"] + helpful_increment,
            }

    # ------------------------------------------------------------------
    # Entity helpers
    # ------------------------------------------------------------------

    def _extract_entities(self, text: str) -> list[str]:
        """Extract entity candidates from text using simple regex rules.

        Rules applied (in order):
        1. Capitalized multi-word phrases  e.g. "John Doe"
        2. Double-quoted terms             e.g. "Python"
        3. Single-quoted terms             e.g. 'pytest'
        4. AKA patterns                    e.g. "Guido aka BDFL" -> two entities

        Returns a deduplicated list preserving first-seen order.
        """
        seen: set[str] = set()
        candidates: list[str] = []

        def _add(name: str) -> None:
            stripped = name.strip()
            if stripped and stripped.lower() not in seen:
                seen.add(stripped.lower())
                candidates.append(stripped)

        for m in _RE_CAPITALIZED.finditer(text):
            _add(m.group(1))

        for m in _RE_DOUBLE_QUOTE.finditer(text):
            _add(m.group(1))

        for m in _RE_SINGLE_QUOTE.finditer(text):
            _add(m.group(1))

        for m in _RE_AKA.finditer(text):
            _add(m.group(1))
            _add(m.group(2))

        return candidates

    def _resolve_entity(self, name: str) -> int:
        """Find an existing entity by name or alias (case-insensitive) or create one.

        Returns the entity_id.
        """
        # Exact name match
        row = self._conn.execute(
            "SELECT entity_id FROM entities WHERE name LIKE ?", (name,)
        ).fetchone()
        if row is not None:
            return int(row["entity_id"])

        # Search aliases — aliases stored as comma-separated; use LIKE with % boundaries
        alias_row = self._conn.execute(
            """
            SELECT entity_id FROM entities
            WHERE ',' || aliases || ',' LIKE '%,' || ? || ',%'
            """,
            (name,),
        ).fetchone()
        if alias_row is not None:
            return int(alias_row["entity_id"])

        # Create new entity
        cur = self._conn.execute(
            "INSERT INTO entities (name) VALUES (?)", (name,)
        )
        self._conn.commit()
        return int(cur.lastrowid)  # type: ignore[return-value]

    def _link_fact_entity(self, fact_id: int, entity_id: int) -> None:
        """Insert into fact_entities, silently ignore if the link already exists."""
        self._conn.execute(
            """
            INSERT OR IGNORE INTO fact_entities (fact_id, entity_id)
            VALUES (?, ?)
            """,
            (fact_id, entity_id),
        )
        self._conn.commit()

    def _compute_hrr_vector(self, fact_id: int, content: str) -> None:
        """Compute and store HRR vector for a fact. No-op if numpy unavailable."""
        with self._lock:
            if not self._hrr_available:
                return

            # Get entities linked to this fact
            rows = self._conn.execute(
                """
                SELECT e.name FROM entities e
                JOIN fact_entities fe ON fe.entity_id = e.entity_id
                WHERE fe.fact_id = ?
                """,
                (fact_id,),
            ).fetchall()
            entities = [row["name"] for row in rows]

            vector = hrr.encode_fact(content, entities, self.hrr_dim)
            self._conn.execute(
                "UPDATE facts SET hrr_vector = ? WHERE fact_id = ?",
                (hrr.phases_to_bytes(vector), fact_id),
            )
            self._conn.commit()

    def _rebuild_bank(self, category: str) -> None:
        """Full rebuild of a category's memory bank from all its fact vectors."""
        with self._lock:
            if not self._hrr_available:
                return

            bank_name = f"cat:{category}"
            rows = self._conn.execute(
                "SELECT hrr_vector FROM facts WHERE category = ? AND hrr_vector IS NOT NULL",
                (category,),
            ).fetchall()

            if not rows:
                self._conn.execute("DELETE FROM memory_banks WHERE bank_name = ?", (bank_name,))
                self._conn.commit()
                return

            vectors = [hrr.bytes_to_phases(row["hrr_vector"]) for row in rows]
            bank_vector = hrr.bundle(*vectors)
            fact_count = len(vectors)

            # Check SNR
            hrr.snr_estimate(self.hrr_dim, fact_count)

            self._conn.execute(
                """
                INSERT INTO memory_banks (bank_name, vector, dim, fact_count, updated_at)
                VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(bank_name) DO UPDATE SET
                    vector = excluded.vector,
                    dim = excluded.dim,
                    fact_count = excluded.fact_count,
                    updated_at = excluded.updated_at
                """,
                (bank_name, hrr.phases_to_bytes(bank_vector), self.hrr_dim, fact_count),
            )
            self._conn.commit()

    # ------------------------------------------------------------------
    # Diary
    # ------------------------------------------------------------------

    def diary_log(
        self,
        content: str,
        entry_type: str = "event",
        entities: list[str] | None = None,
        user_id: str = "",
        session_id: str = "",
        importance: float = 0.5,
    ) -> int:
        """Write a diary entry for today. Returns entry_id."""
        with self._lock:
            today = datetime.now().strftime("%Y-%m-%d")
            entities_json = json.dumps(entities or [], ensure_ascii=False)
            cur = self._conn.execute(
                """
                INSERT INTO diary_entries (date, entry_type, content, entities, user_id, session_id, importance)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (today, entry_type, content.strip(), entities_json, user_id, session_id, importance),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def diary_today(self) -> list[dict]:
        """All diary entries for today."""
        today = datetime.now().strftime("%Y-%m-%d")
        return self._diary_by_date(today, today)

    def diary_yesterday(self) -> list[dict]:
        """All diary entries for yesterday."""
        yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
        return self._diary_by_date(yesterday, yesterday)

    def diary_this_week(self) -> list[dict]:
        """All diary entries from Monday to today."""
        today = datetime.now()
        monday = today - timedelta(days=today.weekday())
        return self._diary_by_date(monday.strftime("%Y-%m-%d"), today.strftime("%Y-%m-%d"))

    def diary_query(
        self,
        date_from: str | None = None,
        date_to: str | None = None,
        entry_type: str | None = None,
        query: str | None = None,
        limit: int = 20,
    ) -> list[dict]:
        """Query diary entries with optional filters. Uses FTS5 with LIKE fallback."""
        with self._lock:
            if query:
                def _like_fallback():
                    c = ["d.content LIKE ?"]
                    p: list = [f"%{query}%"]
                    if date_from:
                        c.append("d.date >= ?"); p.append(date_from)
                    if date_to:
                        c.append("d.date <= ?"); p.append(date_to)
                    if entry_type:
                        c.append("d.entry_type = ?"); p.append(entry_type)
                    p.append(limit)
                    rows = self._conn.execute(
                        f"SELECT d.* FROM diary_entries d WHERE {' AND '.join(c)} "
                        f"ORDER BY d.date DESC, d.created_at DESC LIMIT ?", p,
                    ).fetchall()
                    return [self._diary_row_to_dict(r) for r in rows]

                try:
                    clauses = ["diary_fts MATCH ?"]
                    params: list = [query]
                    if date_from:
                        clauses.append("d.date >= ?"); params.append(date_from)
                    if date_to:
                        clauses.append("d.date <= ?"); params.append(date_to)
                    if entry_type:
                        clauses.append("d.entry_type = ?"); params.append(entry_type)
                    params.append(limit)
                    rows = self._conn.execute(
                        f"SELECT d.* FROM diary_entries d "
                        f"JOIN diary_fts fts ON fts.rowid = d.entry_id "
                        f"WHERE {' AND '.join(clauses)} "
                        f"ORDER BY fts.rank, d.date DESC LIMIT ?", params,
                    ).fetchall()
                    results = [self._diary_row_to_dict(r) for r in rows]
                    if results:
                        return results
                except Exception:
                    pass
                return _like_fallback()

            clauses = []
            params = []
            if date_from:
                clauses.append("date >= ?")
                params.append(date_from)
            if date_to:
                clauses.append("date <= ?")
                params.append(date_to)
            if entry_type:
                clauses.append("entry_type = ?")
                params.append(entry_type)

            where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
            params.append(limit)
            rows = self._conn.execute(
                f"SELECT * FROM diary_entries {where} ORDER BY date DESC, created_at DESC LIMIT ?",
                params,
            ).fetchall()
            return [self._diary_row_to_dict(r) for r in rows]

    def _diary_by_date(self, date_from: str, date_to: str) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM diary_entries WHERE date >= ? AND date <= ? ORDER BY created_at ASC",
                (date_from, date_to),
            ).fetchall()
            return [self._diary_row_to_dict(r) for r in rows]

    @staticmethod
    def _diary_row_to_dict(row: sqlite3.Row) -> dict:
        d = dict(row)
        if isinstance(d.get("entities"), str):
            try:
                d["entities"] = json.loads(d["entities"])
            except (json.JSONDecodeError, TypeError):
                d["entities"] = []
        return d

    def diary_compact_old(self, keep_days: int = 14) -> int:
        """Delete diary entries older than keep_days, preserve session_summary entries."""
        with self._lock:
            cutoff = (datetime.now() - timedelta(days=keep_days)).strftime("%Y-%m-%d")
            cur = self._conn.execute(
                "DELETE FROM diary_entries WHERE date < ? AND entry_type != 'session_summary'",
                (cutoff,),
            )
            self._conn.commit()
            return cur.rowcount

    # ------------------------------------------------------------------
    # Progress Snapshots
    # ------------------------------------------------------------------

    def save_snapshot(self, member_code: str, in_progress: int, completed: int,
                      stuck: int, features_json: str = "[]") -> int:
        """Save a daily progress snapshot for a team member. Uses UPSERT."""
        with self._lock:
            today = datetime.now().strftime("%Y-%m-%d")
            self._conn.execute(
                """
                INSERT INTO progress_snapshots (date, member_code, in_progress, completed, stuck, features_json)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(date, member_code) DO UPDATE SET
                    in_progress = excluded.in_progress,
                    completed = excluded.completed,
                    stuck = excluded.stuck,
                    features_json = excluded.features_json
                """,
                (today, member_code, in_progress, completed, stuck, features_json),
            )
            self._conn.commit()
            return self._conn.execute(
                "SELECT snapshot_id FROM progress_snapshots WHERE date = ? AND member_code = ?",
                (today, member_code),
            ).fetchone()[0]

    def get_snapshots(self, date_from: str, date_to: str,
                      member_code: str | None = None) -> list[dict]:
        """Get snapshots in a date range, optionally filtered by member."""
        with self._lock:
            if member_code:
                rows = self._conn.execute(
                    "SELECT * FROM progress_snapshots WHERE date >= ? AND date <= ? AND member_code = ? ORDER BY date",
                    (date_from, date_to, member_code),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM progress_snapshots WHERE date >= ? AND date <= ? ORDER BY date, member_code",
                    (date_from, date_to),
                ).fetchall()
            return [dict(r) for r in rows]

    def compare_snapshots(self, days: int = 7, member_code: str | None = None) -> list[dict]:
        """Compare current period vs previous period for trend analysis."""
        with self._lock:
            today = datetime.now()
            current_start = (today - timedelta(days=days)).strftime("%Y-%m-%d")
            current_end = today.strftime("%Y-%m-%d")
            prev_start = (today - timedelta(days=days * 2)).strftime("%Y-%m-%d")
            prev_end = current_start

            def _aggregate(date_from, date_to):
                mc_filter = "AND member_code = ?" if member_code else ""
                params = [date_from, date_to]
                if member_code:
                    params.append(member_code)
                rows = self._conn.execute(
                    f"SELECT member_code, MAX(in_progress) as in_progress, "
                    f"MAX(completed) as completed, MAX(stuck) as stuck "
                    f"FROM progress_snapshots WHERE date >= ? AND date <= ? {mc_filter} "
                    f"GROUP BY member_code",
                    params,
                ).fetchall()
                return {r["member_code"]: dict(r) for r in rows}

            current = _aggregate(current_start, current_end)
            previous = _aggregate(prev_start, prev_end)

            trends = []
            all_members = set(list(current.keys()) + list(previous.keys()))
            for mc in sorted(all_members):
                cur = current.get(mc, {"in_progress": 0, "completed": 0, "stuck": 0})
                prev = previous.get(mc, {"in_progress": 0, "completed": 0, "stuck": 0})
                trends.append({
                    "member_code": mc,
                    "completed_prev": prev["completed"],
                    "completed_curr": cur["completed"],
                    "completed_delta": cur["completed"] - prev["completed"],
                    "in_progress_prev": prev["in_progress"],
                    "in_progress_curr": cur["in_progress"],
                    "stuck_prev": prev["stuck"],
                    "stuck_curr": cur["stuck"],
                    "stuck_delta": cur["stuck"] - prev["stuck"],
                })
            return trends

    def has_facts(self, category: str | None = None) -> bool:
        """Check if any facts exist, optionally filtered by category."""
        with self._lock:
            if category:
                row = self._conn.execute(
                    "SELECT COUNT(*) as cnt FROM facts WHERE category = ?", (category,)
                ).fetchone()
            else:
                row = self._conn.execute("SELECT COUNT(*) as cnt FROM facts").fetchone()
            return row["cnt"] > 0

    def probe_entity(self, entity_name: str, category: str | None = None, limit: int = 10) -> list[dict]:
        """Get all facts linked to an entity."""
        with self._lock:
            cat_clause = "AND f.category = ?" if category else ""
            params: list = [entity_name]
            if category:
                params.append(category)
            params.append(limit)
            rows = self._conn.execute(
                f"""
                SELECT f.* FROM facts f
                JOIN fact_entities fe ON fe.fact_id = f.fact_id
                JOIN entities e ON e.entity_id = fe.entity_id
                WHERE (e.name LIKE ? OR ',' || e.aliases || ',' LIKE '%,' || ? || ',%')
                  {cat_clause}
                ORDER BY f.trust_score DESC
                LIMIT ?
                """,
                [entity_name, entity_name] + ([category] if category else []) + [limit],
            ).fetchall()
            return [self._row_to_dict(r) for r in rows]

    def rebuild_all_vectors(self, dim: int | None = None) -> int:
        """Recompute all HRR vectors + banks from text. For recovery/migration.

        Returns the number of facts processed.
        """
        with self._lock:
            if not self._hrr_available:
                return 0

            if dim is not None:
                self.hrr_dim = dim

            rows = self._conn.execute(
                "SELECT fact_id, content, category FROM facts"
            ).fetchall()

            categories: set[str] = set()
            for row in rows:
                self._compute_hrr_vector(row["fact_id"], row["content"])
                categories.add(row["category"])

            for category in categories:
                self._rebuild_bank(category)

            return len(rows)

    # ------------------------------------------------------------------
    # Utilities
    # ------------------------------------------------------------------

    def _row_to_dict(self, row: sqlite3.Row) -> dict:
        """Convert a sqlite3.Row to a plain dict."""
        return dict(row)

    def close(self) -> None:
        """Close the database connection."""
        self._conn.close()

    def __enter__(self) -> "MemoryStore":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
