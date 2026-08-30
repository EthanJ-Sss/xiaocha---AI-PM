"""
QA Tool - Standalone FastAPI server for Xiaoma QA assistant.

Deployable to remote servers without hermes-agent dependency.
Uses Anthropic SDK directly for LLM access.

Usage:
    python server.py                    # Local dev (port 5180)
    python server.py --port 6666 --host 0.0.0.0  # Production
"""

import json
import logging
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.responses import StreamingResponse

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("qa-tool")

app = FastAPI(title="QA Tool - Xiaoma", version="3.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- Config ---

SBT_ROOT = Path(os.environ.get("QA_SBT_ROOT", "/home/ubuntu/sbt-data"))
FEATURES_DIR = SBT_ROOT / "Features"
MAX_FILE_BYTES = 512 * 1024
MAX_CODE_FILE_BYTES = 100 * 1024
MAX_CONTEXT_CHARS = 190_000
FEATURE_ID_RE = re.compile(r"^FT-[\w-]+$")
FILENAME_RE = re.compile(r"^[\w._-]+\.md$")

LLM_API_KEY = os.environ.get("COMPASS_API_KEY", "")
LLM_BASE_URL = os.environ.get("LLM_BASE_URL", "https://compass.llm.shopee.io/compass-api/v1")
LLM_MODEL = os.environ.get("LLM_MODEL", "claude-sonnet-4-6")

P4_ENV = {
    "P4PORT": os.environ.get("P4PORT", "10.21.100.166:1666"),
    "P4USER": os.environ.get("P4USER", "wuyang.zhang"),
    "P4CLIENT": os.environ.get("P4CLIENT", "wuyang.zhang_QW4MVV3Q9G_8727"),
    "P4CHARSET": "auto",
}
P4_DEPOT_PREFIX = "//GI/DayDream/Branches/SBT"

_CODE_PATH_RE = re.compile(
    r"(?:Client/Assets/Scripts/[\w/._-]+\.cs"
    r"|Client/Assets/Resources/[\w/._-]+\.(?:csv|asset)"
    r"|Server/[\w/._-]+\.go"
    r"|AIDocs/[\w/._-]+\.md"
    r"|Client/Assets/Scripts/[\w/._-]+/)"
)

SYSTEM_PROMPT = (
    "你是小码，DayDream 项目的 QA 助手。\n\n"
    "## 最高优先级规则（违反即为错误回答）\n"
    "1. 你说的每一个事实都必须能在提供的代码/文档中找到原文依据\n"
    "2. 对于任何你在上下文中找不到依据的内容，必须明确写 **[未在代码中确认]**\n"
    "3. 绝对禁止：编造方法名、类名、字段名、数值、枚举值、文件路径\n"
    "4. 如果问题涉及的代码不在上下文中，直接说「需要查看 XXX 文件才能确认」\n\n"
    "## 回复结构\n"
    "1. **功能概述** — 这个功能做什么（基于 spec/design 文档）\n"
    "2. **正确表现** — 玩家视角：看到什么、操作什么、得到什么结果\n"
    "3. **关键数据** — 如果上下文中有配置表数据，列出关键数值\n"
    "4. **测试要点** — QA 应关注的验证项\n"
    "5. **信息来源** — 列出你引用了哪些文件\n\n"
    "## 回复风格\n"
    "- 中文回复，面向 QA，通俗易懂\n"
    "- 代码逻辑一两句话概括即可\n"
    "- 涉及具体数值时必须从 CSV 或代码中直接引用，不可推测\n"
)

VERIFIER_PROMPT = (
    "你是严格的事实核查员。你的任务是检查一段关于游戏功能的回答是否完全基于提供的代码和文档。\n\n"
    "规则：\n"
    "1. 逐条检查回答中的每个事实断言\n"
    "2. 对于在代码/文档中有明确依据的断言，保留原文\n"
    "3. 对于在代码/文档中找不到依据的断言（编造的方法名、猜测的数值、不存在的字段等），\n"
    "   用 **[未在代码中确认]** 标记，或直接删除该断言\n"
    "4. 如果整段内容都没有依据，替换为「该信息需要查看 XXX 文件确认」\n\n"
    "输出修正后的完整回答，保持原有格式。不要添加核查过程的说明。\n"
)

NAVIGATOR_PROMPT = (
    "你是代码文件导航助手。根据用户的问题和 Feature 文档，从项目文件索引中选择需要阅读的文件。\n\n"
    "规则：\n"
    "- 返回一个 JSON 数组，每项是一个相对路径（文件或目录）\n"
    "- 如果返回目录路径（以 / 结尾），会读取该目录下所有代码文件\n"
    "- 优先选择 AIDocs 参考文档（理解模块架构）\n"
    "- 然后选择直接相关的源码文件或目录\n"
    "- 如果问题涉及具体数值、配置、属性，必须选择对应的 CSV 配置表（Config/ 或 Client/Assets/Resources/Config/ 目录下）\n"
    "- 最多选择 20 个路径\n"
    "- 如果 Feature 文档中提到了相关路径，优先使用\n"
    "- 宁可多选也不要遗漏关键文件\n\n"
    '只返回 JSON 数组，例如：["AIDocs/AIDocGen/Client/Battle/MatchSystem_Reference.md", "Client/Assets/Scripts/DayDream/Gameplay/Casino/", "Config/CasinoMatchConfig.csv"]\n'
    "不要返回任何其他内容。\n"
)

_conversation_histories: Dict[str, List[Dict[str, str]]] = {}
_MAX_HISTORY = 20
_daily_digest_cache: Dict[str, Dict[str, Any]] = {}

_project_context_cache: Optional[str] = None
_file_index_cache: Optional[str] = None
_aidoc_catalog_cache: Optional[str] = None

# --- LLM Client (Anthropic SDK) ---


def _get_anthropic_client():
    """Get an async Anthropic client."""
    import anthropic
    if not LLM_API_KEY:
        return None
    return anthropic.AsyncAnthropic(api_key=LLM_API_KEY, base_url=LLM_BASE_URL)


async def _llm_call(system: str, user: str, max_tokens: int = 4096) -> str:
    """Make a single LLM call via Anthropic Messages API."""
    client = _get_anthropic_client()
    if not client:
        raise HTTPException(status_code=503, detail="No LLM API key configured (COMPASS_API_KEY)")

    response = await client.messages.create(
        model=LLM_MODEL,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    text_parts = [block.text for block in response.content if hasattr(block, "text")]
    return "".join(text_parts)


async def _llm_call_with_history(system: str, messages: List[Dict[str, str]], max_tokens: int = 4096) -> str:
    """Make an LLM call with conversation history."""
    client = _get_anthropic_client()
    if not client:
        raise HTTPException(status_code=503, detail="No LLM API key configured (COMPASS_API_KEY)")

    response = await client.messages.create(
        model=LLM_MODEL,
        max_tokens=max_tokens,
        system=system,
        messages=messages,
    )
    text_parts = [block.text for block in response.content if hasattr(block, "text")]
    return "".join(text_parts)


# --- Data loading helpers ---


def _load_project_context() -> str:
    global _project_context_cache
    if _project_context_cache is not None:
        return _project_context_cache

    parts: List[str] = []
    for name in ("Client/CLAUDE.md", "Server/CLAUDE.md"):
        p = SBT_ROOT / name
        if p.exists() and p.stat().st_size <= MAX_FILE_BYTES:
            text = p.read_text(encoding="utf-8", errors="replace")
            parts.append(f"\n\n---\n## {name}\n\n{text}")
            log.info("Loaded project context: %s (%d chars)", name, len(text))

    _project_context_cache = "".join(parts)
    return _project_context_cache


def _build_file_index() -> str:
    global _file_index_cache
    if _file_index_cache is not None:
        return _file_index_cache

    scan_dirs = [
        ("Client/Assets/Scripts/DayDream", (".cs",)),
        ("Client/Assets/Scripts/GCommon", (".cs",)),
        ("Client/Assets/Scripts/FrameLogic", (".cs",)),
        ("Server", (".go",)),
        ("AIDocs/AIDocGen", (".md",)),
        ("Config", (".csv",)),
        ("Client/Assets/Resources/Config", (".csv",)),
    ]

    lines: List[str] = ["# Project File Index\n"]
    total_files = 0

    for base_rel, exts in scan_dirs:
        base = SBT_ROOT / base_rel
        if not base.is_dir():
            continue

        dir_files: Dict[str, List[str]] = {}
        for f in sorted(base.rglob("*")):
            if not f.is_file() or f.suffix not in exts or ".meta" in f.name:
                continue
            rel_dir = str(f.parent.relative_to(SBT_ROOT))
            dir_files.setdefault(rel_dir, []).append(f.name)
            total_files += 1

        for dir_path in sorted(dir_files.keys()):
            files = dir_files[dir_path]
            lines.append(f"\n## {dir_path}/")
            for fname in files:
                lines.append(f"  {fname}")

    _file_index_cache = "\n".join(lines)
    log.info("Built file index: %d files, %d chars", total_files, len(_file_index_cache))
    return _file_index_cache


def _load_aidoc_catalog() -> str:
    global _aidoc_catalog_cache
    if _aidoc_catalog_cache is not None:
        return _aidoc_catalog_cache

    p = SBT_ROOT / "AIDocs" / "AIDocCatalog.md"
    if p.exists() and p.stat().st_size <= MAX_FILE_BYTES:
        _aidoc_catalog_cache = p.read_text(encoding="utf-8", errors="replace")
    else:
        _aidoc_catalog_cache = ""
    return _aidoc_catalog_cache


def _extract_code_paths(text: str) -> List[str]:
    paths = _CODE_PATH_RE.findall(text)
    seen: set[str] = set()
    unique: List[str] = []
    for p in paths:
        p = p.rstrip("/")
        if p not in seen:
            seen.add(p)
            unique.append(p)
    return unique


def _read_files(paths: List[str], budget: int) -> tuple[str, List[str]]:
    parts: List[str] = []
    files_read: List[str] = []
    total = 0
    resolved_sbt = SBT_ROOT.resolve()

    for rel_path in paths:
        if total >= budget:
            break

        rel_path = rel_path.strip().strip('"').strip("'")
        if not rel_path:
            continue

        target = (SBT_ROOT / rel_path).resolve()
        if not target.is_relative_to(resolved_sbt):
            continue

        if target.is_dir():
            code_files = sorted(
                f for f in target.iterdir()
                if f.is_file() and f.suffix in (".cs", ".go", ".md", ".csv")
                and f.stat().st_size <= MAX_CODE_FILE_BYTES
            )
            for cf in code_files[:15]:
                if total >= budget:
                    break
                text = cf.read_text(encoding="utf-8", errors="replace")
                ext = cf.suffix.lstrip(".")
                lang = ext if ext in ("cs", "go") else ""
                chunk = f"\n\n---\n## {rel_path}/{cf.name}\n\n```{lang}\n{text}\n```\n" if lang else f"\n\n---\n## {rel_path}/{cf.name}\n\n{text}\n"
                total += len(chunk)
                parts.append(chunk)
                files_read.append(f"{rel_path}/{cf.name}")
        elif target.is_file():
            if target.stat().st_size > MAX_CODE_FILE_BYTES:
                continue
            text = target.read_text(encoding="utf-8", errors="replace")
            ext = target.suffix.lstrip(".")
            lang = ext if ext in ("cs", "go") else ""
            chunk = f"\n\n---\n## {rel_path}\n\n```{lang}\n{text}\n```\n" if lang else f"\n\n---\n## {rel_path}\n\n{text}\n"
            total += len(chunk)
            parts.append(chunk)
            files_read.append(rel_path)

    return "".join(parts), files_read


def _parse_spec_meta(spec_path: Path) -> Dict[str, str]:
    meta: Dict[str, str] = {}
    try:
        with open(spec_path, "r", encoding="utf-8") as f:
            for i, line in enumerate(f):
                if i > 30:
                    break
                line = line.strip()
                if line.startswith("- Feature ID:"):
                    meta["id"] = line.split(":", 1)[1].strip()
                elif line.startswith(("- 单责任人:", "- 责任人:")):
                    meta["owner"] = line.split(":", 1)[1].strip()
                elif line.startswith("- 优先级:"):
                    meta["priority"] = line.split(":", 1)[1].strip()
                elif line.startswith("- 风险等级:"):
                    meta["risk"] = line.split(":", 1)[1].strip()
                elif "id" in meta and "title" not in meta and line and not line.startswith(("#", "-")):
                    meta["title"] = line[:200]
    except Exception:
        pass
    return meta


# --- P4 helpers (local only, graceful fallback) ---


def _p4_run(args: List[str], timeout: int = 15) -> Optional[str]:
    env = {**os.environ, **P4_ENV}
    try:
        result = subprocess.run(["p4"] + args, capture_output=True, text=True, timeout=timeout, env=env)
        if result.returncode == 0:
            return result.stdout
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass
    return None


def _p4_get_today_changelists() -> List[Dict[str, Any]]:
    today = datetime.now().strftime("%Y/%m/%d")
    output = _p4_run(["changes", "-l", "-s", "submitted", f"{P4_DEPOT_PREFIX}/...@{today},@now"])
    if not output:
        return []

    changelists: List[Dict[str, Any]] = []
    current: Optional[Dict[str, Any]] = None
    for line in output.split("\n"):
        if line.startswith("Change "):
            if current:
                changelists.append(current)
            parts = line.split()
            current = {
                "cl": parts[1] if len(parts) > 1 else "",
                "date": parts[3] if len(parts) > 3 else "",
                "user": parts[5].split("@")[0] if len(parts) > 5 else "",
                "description": "",
            }
        elif current and line.startswith("\t"):
            current["description"] += line.strip() + "\n"
    if current:
        changelists.append(current)
    for cl in changelists:
        cl["description"] = cl["description"].strip()
    return changelists


def _p4_describe_changelist(cl_num: str) -> Optional[Dict[str, Any]]:
    output = _p4_run(["describe", "-s", cl_num])
    if not output:
        return None
    files: List[str] = []
    in_files = False
    for line in output.split("\n"):
        if line.startswith("Affected files ..."):
            in_files = True
            continue
        if in_files and line.startswith("... "):
            depot_path = line.split("#")[0].replace("... ", "")
            files.append(depot_path.replace(f"{P4_DEPOT_PREFIX}/", ""))
    return {"cl": cl_num, "files": files}


# --- API Endpoints ---


@app.get("/api/features")
async def list_features():
    if not FEATURES_DIR.is_dir():
        return {"features": [], "error": f"Features directory not found: {FEATURES_DIR}"}

    features = []
    try:
        for entry in sorted(FEATURES_DIR.iterdir()):
            if not entry.is_dir() or not entry.name.startswith("FT-"):
                continue
            md_files = sorted(f.name for f in entry.iterdir() if f.is_file() and f.suffix == ".md")
            spec_path = entry / "spec.md"
            meta = _parse_spec_meta(spec_path) if spec_path.exists() else {}
            mtime = max((f.stat().st_mtime for f in entry.iterdir() if f.is_file()), default=0)
            features.append({
                "id": entry.name,
                "owner": meta.get("owner", ""),
                "title": meta.get("title", ""),
                "priority": meta.get("priority", ""),
                "risk": meta.get("risk", ""),
                "files": md_files,
                "mtime": mtime,
            })
    except Exception:
        log.exception("Failed to scan features")
        raise HTTPException(status_code=500, detail="Failed to scan features directory")
    return {"features": features}


@app.post("/api/features/sync")
async def sync_features():
    output = _p4_run(["sync", f"{P4_DEPOT_PREFIX}/Features/..."], timeout=60)
    if output is None:
        return {"ok": False, "error": "P4 not available on this server. Use sync_to_server.sh from local machine."}
    updated = len([l for l in output.split("\n") if l.strip() and "up-to-date" not in l])
    return {"ok": True, "updated_files": updated}


@app.get("/api/features/{feature_id}/code-context")
async def get_code_context(feature_id: str):
    if not FEATURE_ID_RE.match(feature_id):
        raise HTTPException(status_code=400, detail="Invalid feature ID")
    feature_dir = (FEATURES_DIR / feature_id).resolve()
    if not feature_dir.is_dir():
        return {"feature_id": feature_id, "doc_files": [], "code_files": []}
    md_files = [f.name for f in feature_dir.iterdir() if f.is_file() and f.suffix == ".md"]
    return {"feature_id": feature_id, "doc_files": md_files, "code_files": []}


@app.get("/api/features/{feature_id}/{filename}")
async def get_feature_file(feature_id: str, filename: str):
    if not FEATURE_ID_RE.match(feature_id):
        raise HTTPException(status_code=400, detail="Invalid feature ID")
    if not FILENAME_RE.match(filename):
        raise HTTPException(status_code=400, detail="Invalid filename")
    target = (FEATURES_DIR / feature_id / filename).resolve()
    if not target.is_relative_to(FEATURES_DIR.resolve()):
        raise HTTPException(status_code=403, detail="Path traversal blocked")
    if not target.exists():
        raise HTTPException(status_code=404, detail="File not found")
    if target.stat().st_size > MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail="File too large")
    content = target.read_text(encoding="utf-8", errors="replace")
    return {"feature_id": feature_id, "filename": filename, "content": content}


_DIGEST_FILE = SBT_ROOT / "daily_digest.json"
_GRAPH_FILE = SBT_ROOT / "knowledge-graph.json"
_GRAPH_ALT_FILE = SBT_ROOT / ".understand-anything" / "knowledge-graph.json"

_knowledge_graph_cache: Optional[Dict[str, Any]] = None


def _load_knowledge_graph() -> Optional[Dict[str, Any]]:
    global _knowledge_graph_cache
    if _knowledge_graph_cache is not None:
        return _knowledge_graph_cache

    for path in (_GRAPH_FILE, _GRAPH_ALT_FILE):
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                _knowledge_graph_cache = data
                log.info("Loaded knowledge graph from %s: %d nodes, %d edges",
                         path, len(data.get("nodes", [])), len(data.get("edges", [])))
                return data
            except Exception:
                log.exception("Failed to read knowledge graph from %s", path)
    return None


@app.get("/api/knowledge-graph")
async def get_knowledge_graph():
    """Return knowledge graph JSON for frontend visualization."""
    graph = _load_knowledge_graph()
    if graph is None:
        return {"error": "Knowledge graph not yet generated. Run generate_knowledge_graph.py first."}
    return graph


@app.post("/api/knowledge-graph/reload")
async def reload_knowledge_graph():
    """Force reload the knowledge graph from disk."""
    global _knowledge_graph_cache
    _knowledge_graph_cache = None
    graph = _load_knowledge_graph()
    if graph is None:
        return {"ok": False, "error": "Knowledge graph file not found"}
    return {"ok": True, "nodes": len(graph.get("nodes", [])), "edges": len(graph.get("edges", []))}


def _build_graph_enhanced_index() -> str:
    """Build a module-level summary index from the knowledge graph for navigator enhancement."""
    graph = _load_knowledge_graph()
    if not graph:
        return ""

    node_map: Dict[str, Dict[str, Any]] = {n["id"]: n for n in graph.get("nodes", [])}
    layers = graph.get("layers", [])
    edges = graph.get("edges", [])

    dep_map: Dict[str, List[str]] = {}
    for edge in edges:
        if edge.get("type") in ("imports", "depends_on", "calls"):
            source = edge.get("source", "")
            target = edge.get("target", "")
            if source and target:
                dep_map.setdefault(source, []).append(target)

    parts: List[str] = ["# 模块架构摘要（来自知识图谱）\n"]

    for layer in layers:
        parts.append(f"\n## {layer.get('name', '')}")
        if layer.get("description"):
            parts.append(f"  {layer['description']}")

        for nid in layer.get("nodeIds", [])[:30]:
            node = node_map.get(nid)
            if not node:
                continue
            fp = node.get("filePath", "")
            summary = node.get("summary", "")[:100]
            if fp and summary:
                parts.append(f"  - {fp}: {summary}")

        layer_node_ids = set(layer.get("nodeIds", []))
        all_deps: set[str] = set()
        for nid in layer_node_ids:
            for target in dep_map.get(nid, []):
                target_node = node_map.get(target)
                if target_node and target not in layer_node_ids:
                    all_deps.add(target_node.get("name", target))
        if all_deps:
            parts.append(f"  依赖模块: {', '.join(sorted(all_deps)[:10])}")

    result = "\n".join(parts)
    log.info("Built graph-enhanced index: %d chars", len(result))
    return result


def _expand_paths_via_graph(paths: List[str], max_extra: int = 5) -> List[str]:
    """Follow knowledge graph edges to expand file paths with 1-hop neighbors."""
    graph = _load_knowledge_graph()
    if not graph:
        return []

    path_set = set(paths)
    node_by_path: Dict[str, str] = {}
    node_map: Dict[str, Dict[str, Any]] = {}
    for node in graph.get("nodes", []):
        node_map[node["id"]] = node
        fp = node.get("filePath")
        if fp:
            node_by_path[fp] = node["id"]

    matched_ids: set[str] = set()
    for p in paths:
        nid = node_by_path.get(p)
        if nid:
            matched_ids.add(nid)

    neighbor_scores: Dict[str, float] = {}
    for edge in graph.get("edges", []):
        etype = edge.get("type", "")
        if etype not in ("imports", "depends_on", "calls", "configures"):
            continue
        weight = edge.get("weight", 0.5)
        source, target = edge.get("source", ""), edge.get("target", "")
        if source in matched_ids and target not in matched_ids:
            neighbor_scores[target] = max(neighbor_scores.get(target, 0), weight)
        if target in matched_ids and source not in matched_ids:
            neighbor_scores[source] = max(neighbor_scores.get(source, 0), weight)

    ranked = sorted(neighbor_scores.items(), key=lambda x: x[1], reverse=True)
    extra: List[str] = []
    for nid, _score in ranked[:max_extra]:
        node = node_map.get(nid)
        if node and node.get("filePath") and node["filePath"] not in path_set:
            extra.append(node["filePath"])

    if extra:
        log.info("Graph expansion: added %d neighbor files: %s", len(extra), extra)
    return extra


def _build_architecture_context(loaded_files: List[str]) -> str:
    """Build architecture context for loaded files from the knowledge graph."""
    graph = _load_knowledge_graph()
    if not graph:
        return ""

    node_map: Dict[str, Dict[str, Any]] = {n["id"]: n for n in graph.get("nodes", [])}
    node_by_path: Dict[str, str] = {}
    for node in graph.get("nodes", []):
        fp = node.get("filePath")
        if fp:
            node_by_path[fp] = node["id"]

    layer_map: Dict[str, str] = {}
    layer_names: Dict[str, str] = {}
    for layer in graph.get("layers", []):
        layer_names[layer["id"]] = layer.get("name", "")
        for nid in layer.get("nodeIds", []):
            layer_map[nid] = layer["id"]

    parts: List[str] = ["你正在查看的文件属于以下模块：\n"]
    for fp in loaded_files[:10]:
        nid = node_by_path.get(fp)
        if not nid:
            continue
        node = node_map.get(nid)
        if not node:
            continue

        lid = layer_map.get(nid, "")
        lname = layer_names.get(lid, "未分类")
        summary = node.get("summary", "")[:80]
        parts.append(f"- {node.get('name', fp)} 位于「{lname}」层")
        if summary:
            parts.append(f"  {summary}")

        deps: List[str] = []
        for edge in graph.get("edges", []):
            if edge.get("source") == nid and edge.get("type") in ("imports", "depends_on", "calls"):
                target = node_map.get(edge["target"])
                if target:
                    deps.append(f"{target.get('name', '')} ({edge['type']})")
        if deps:
            parts.append(f"  依赖: {', '.join(deps[:5])}")

    return "\n".join(parts)


@app.get("/api/changes")
async def get_changes():
    """Return the pre-generated daily digest. Generated by sync_to_server.sh at 10am."""
    if _DIGEST_FILE.exists():
        try:
            data = json.loads(_DIGEST_FILE.read_text(encoding="utf-8"))
            return data
        except Exception:
            log.exception("Failed to read daily digest file")

    return {
        "date": datetime.now().strftime("%Y-%m-%d"),
        "summary": "每日变更汇总尚未生成。汇总会在每天早上 10:00 自动生成。",
        "changelists": [],
        "generated_at": "",
    }


class ChatBody(BaseModel):
    message: str
    feature_id: Optional[str] = None
    history: List[Dict[str, str]] = []
    session_id: Optional[str] = None


@app.post("/api/chat")
async def chat(body: ChatBody):
    feature_doc_text = ""
    doc_files_loaded: List[str] = []
    if body.feature_id and FEATURE_ID_RE.match(body.feature_id):
        feature_dir = (FEATURES_DIR / body.feature_id).resolve()
        if feature_dir.is_dir() and feature_dir.is_relative_to(FEATURES_DIR.resolve()):
            priority_order = ["spec.md", "design.md", "plan.md", "verify.md", "context.md", "state.md"]
            md_files = sorted(f for f in feature_dir.iterdir() if f.is_file() and f.suffix == ".md")
            ordered: List[Path] = []
            for name in priority_order:
                p = feature_dir / name
                if p in md_files:
                    ordered.append(p)
                    md_files.remove(p)
            ordered.extend(md_files)
            for fp in ordered:
                if fp.stat().st_size > MAX_FILE_BYTES:
                    continue
                text = fp.read_text(encoding="utf-8", errors="replace")
                feature_doc_text += f"\n\n## {fp.name}\n{text}"
                doc_files_loaded.append(fp.name)

    file_index = _build_file_index()
    catalog = _load_aidoc_catalog()

    nav_user_content = f"用户问题: {body.message}\n"
    if feature_doc_text:
        nav_user_content += f"\nFeature 文档摘要 (前3000字):\n{feature_doc_text[:3000]}\n"
    nav_user_content += f"\n模块参考索引:\n{catalog}\n"
    nav_user_content += f"\n项目文件索引:\n{file_index}\n"

    graph_index = _build_graph_enhanced_index()
    if graph_index:
        nav_user_content += f"\n{graph_index}\n"

    log.info("Pass 1 (navigator): asking LLM which files to read...")

    async def generate():
        try:
            yield f"data: {json.dumps({'type': 'status', 'content': '正在分析需要阅读的代码文件...'})}\n\n"

            nav_text = await _llm_call(NAVIGATOR_PROMPT, nav_user_content, max_tokens=2048)

            requested_paths: List[str] = []
            try:
                json_match = re.search(r'\[.*\]', nav_text, re.DOTALL)
                if json_match:
                    requested_paths = json.loads(json_match.group())
            except (json.JSONDecodeError, TypeError):
                pass

            if not requested_paths:
                requested_paths = _extract_code_paths(feature_doc_text)

            log.info("Pass 1 result: %d paths: %s", len(requested_paths), requested_paths[:10])

            graph_extra = _expand_paths_via_graph(requested_paths)
            if graph_extra:
                requested_paths = list(dict.fromkeys(requested_paths + graph_extra))

            yield f"data: {json.dumps({'type': 'status', 'content': f'正在阅读 {len(requested_paths)} 个代码文件...'})}\n\n"
            code_context, code_files_loaded = _read_files(requested_paths, 120000)
            log.info("Read %d files, %d chars", len(code_files_loaded), len(code_context))

            system_parts = [SYSTEM_PROMPT]
            project_ctx = _load_project_context()
            if project_ctx:
                system_parts.append(f"\n\n# 项目架构概要\n{project_ctx}")
            arch_ctx = _build_architecture_context(code_files_loaded)
            if arch_ctx:
                system_parts.append(f"\n\n# 架构上下文\n{arch_ctx}")
            if feature_doc_text:
                system_parts.append(f"\n\n# Feature 文档\n{feature_doc_text}")
            if code_context:
                system_parts.append(f"\n\n# 相关代码和参考文档\n{code_context}")

            inventory = "\n\n## 你当前拥有的上下文\n"
            if doc_files_loaded:
                inventory += f"- Feature 文档: {', '.join(doc_files_loaded)}\n"
            if code_files_loaded:
                inventory += f"- 代码/参考: {', '.join(code_files_loaded)}\n"
            inventory += "\n你的回答必须且只能基于以上文件中的实际内容。\n"
            system_parts.append(inventory)

            system_content = "".join(system_parts)[:MAX_CONTEXT_CHARS]
            log.info("Pass 2: %d chars, %d doc, %d code", len(system_content), len(doc_files_loaded), len(code_files_loaded))

            sid = body.session_id or "default"
            history = _conversation_histories.get(sid, [])
            msgs: List[Dict[str, str]] = []
            msgs.extend(history[-_MAX_HISTORY:])
            msgs.append({"role": "user", "content": body.message})

            yield f"data: {json.dumps({'type': 'status', 'content': '小码正在生成回答...'})}\n\n"

            full_response = await _llm_call_with_history(system_content, msgs, max_tokens=4096)
            log.info("Pass 2 response: %d chars", len(full_response))

            # --- Pass 3: Verify against source ---
            yield f"data: {json.dumps({'type': 'status', 'content': '正在核查回答准确性...'})}\n\n"

            verify_context = ""
            if code_context:
                verify_context = code_context[:100000]
            if feature_doc_text:
                remaining = 100000 - len(verify_context)
                if remaining > 0:
                    verify_context += feature_doc_text[:remaining]

            verified_response = await _llm_call(
                VERIFIER_PROMPT,
                f"## 待核查的回答\n\n{full_response}\n\n## 代码和文档上下文\n\n{verify_context}",
                max_tokens=4096,
            )
            log.info("Pass 3 verified: %d chars", len(verified_response))

            final_response = verified_response if verified_response.strip() else full_response

            yield f"data: {json.dumps({'type': 'delta', 'content': final_response})}\n\n"
            yield f"data: {json.dumps({'type': 'done', 'content': final_response})}\n\n"

            history.append({"role": "user", "content": body.message})
            history.append({"role": "assistant", "content": final_response})
            if len(history) > _MAX_HISTORY * 2:
                _conversation_histories[sid] = history[-_MAX_HISTORY:]
            else:
                _conversation_histories[sid] = history

        except Exception as exc:
            log.exception("Chat error")
            yield f"data: {json.dumps({'type': 'error', 'message': str(exc)})}\n\n"

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# --- Static file serving (production) ---

_REPORTS_DIR = Path(__file__).parent / "reports"
if _REPORTS_DIR.is_dir():
    app.mount("/reports", StaticFiles(directory=_REPORTS_DIR, html=True), name="reports")

_FRONTEND_DIST = Path(__file__).parent / "frontend" / "dist"
if _FRONTEND_DIST.is_dir():
    app.mount("/assets", StaticFiles(directory=_FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    async def serve_spa(path: str):
        file_path = _FRONTEND_DIST / path
        if file_path.is_file() and file_path.is_relative_to(_FRONTEND_DIST):
            return FileResponse(file_path)
        return FileResponse(_FRONTEND_DIST / "index.html")


if __name__ == "__main__":
    import argparse
    import uvicorn

    parser = argparse.ArgumentParser(description="QA Tool Server")
    parser.add_argument("--port", type=int, default=5180)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()

    print(f"  QA Tool -> http://{args.host}:{args.port}")
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
