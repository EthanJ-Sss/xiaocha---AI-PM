#!/usr/bin/env python3
"""
Generate a knowledge graph for the SBT project using the understand-anything pipeline.
Adapted for Perforce (P4) — replaces all git dependencies with P4 equivalents.

Usage:
    python generate_knowledge_graph.py [--output PATH] [--language zh]
    python generate_knowledge_graph.py --sbt-root /path/to/sbt

Requires:
    - Node.js >= 22, pnpm >= 10
    - ~/.understand-anything-plugin/ built (pnpm install && pnpm --filter @understand-anything/core build)
    - COMPASS_API_KEY env var for LLM calls
"""

import argparse
import json
import logging
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("generate-kg")

PLUGIN_ROOT = Path.home() / ".understand-anything-plugin"
SKILL_DIR = Path.home() / ".hermes" / "skills" / "understand-anything" / "understand"
AGENTS_DIR = PLUGIN_ROOT / "agents"

DEFAULT_SBT_ROOT = Path(os.environ.get(
    "QA_SBT_ROOT",
    os.path.expanduser("~/Perforce/wuyang.zhang_QW4MVV3Q9G_8727/DayDream/Branches/SBT"),
))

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


def p4_latest_cl() -> str:
    """Get the latest submitted changelist number."""
    env = {**os.environ, **P4_ENV}
    try:
        result = subprocess.run(
            ["p4", "changes", "-m1", "-s", "submitted", f"{P4_DEPOT_PREFIX}/..."],
            capture_output=True, text=True, timeout=15, env=env,
        )
        if result.returncode == 0:
            match = re.match(r"Change (\d+)", result.stdout)
            if match:
                return match.group(1)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass
    return f"p4-{datetime.now().strftime('%Y%m%d%H%M%S')}"


def llm_call(system: str, user: str, max_tokens: int = 8192) -> str:
    """Make a synchronous LLM call via Anthropic Messages API."""
    import anthropic

    if not LLM_API_KEY:
        raise RuntimeError("COMPASS_API_KEY not set")

    client = anthropic.Anthropic(api_key=LLM_API_KEY, base_url=LLM_BASE_URL)
    response = client.messages.create(
        model=LLM_MODEL,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    return "".join(block.text for block in response.content if hasattr(block, "text"))


def run_node_script(script_path: str, args: List[str], cwd: str, timeout: int = 120) -> subprocess.CompletedProcess:
    """Run a Node.js script and return the result."""
    cmd = ["node", script_path] + args
    log.info("Running: %s", " ".join(cmd))
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=cwd)
    if result.returncode != 0:
        log.error("Script failed (exit %d): %s", result.returncode, result.stderr[:2000])
    return result


def ensure_plugin_built():
    """Ensure the understand-anything plugin core is built."""
    core_dist = PLUGIN_ROOT / "packages" / "core" / "dist" / "index.js"
    if core_dist.exists():
        log.info("Plugin core already built")
        return

    log.info("Building understand-anything plugin core...")
    subprocess.run(
        ["pnpm", "install", "--frozen-lockfile"],
        cwd=str(PLUGIN_ROOT), capture_output=True, timeout=120,
    )
    result = subprocess.run(
        ["pnpm", "--filter", "@understand-anything/core", "build"],
        cwd=str(PLUGIN_ROOT), capture_output=True, text=True, timeout=120,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Failed to build plugin core: {result.stderr}")
    log.info("Plugin core built successfully")


def phase0_preflight(project_root: Path) -> str:
    """Phase 0: Create directories and get version identifier."""
    log.info("[Phase 0/7] Pre-flight...")

    intermediate = project_root / ".understand-anything" / "intermediate"
    tmp = project_root / ".understand-anything" / "tmp"
    intermediate.mkdir(parents=True, exist_ok=True)
    tmp.mkdir(parents=True, exist_ok=True)

    cl_num = p4_latest_cl()
    log.info("Latest P4 changelist: %s", cl_num)
    return cl_num


def phase1_scan(project_root: Path) -> Dict[str, Any]:
    """Phase 1: Scan project files using bundled script, then filter to core directories."""
    log.info("[Phase 1/7] Scanning project files...")

    scan_script = str(SKILL_DIR / "scan-project.mjs")
    output_path = project_root / ".understand-anything" / "intermediate" / "scan-result.json"

    result = run_node_script(scan_script, [str(project_root), str(output_path)], cwd=str(project_root), timeout=300)
    if result.returncode != 0:
        raise RuntimeError(f"scan-project.mjs failed: {result.stderr[:1000]}")

    if not output_path.exists():
        raise RuntimeError(f"Scan output not found: {output_path}")

    scan_result = json.loads(output_path.read_text(encoding="utf-8"))

    ALLOWED_PREFIXES = (
        "Client/Assets/Scripts/DayDream/",
        "Client/Assets/Scripts/FrameLogic/",
        "Server/services/",
        "Server/gameserver/",
        "Server/httpver/",
        "Server/go.mod",
        "Server/CLAUDE.md",
        "Server/AGENTS.md",
        "Config/",
        "AIDocs/",
        "CLAUDE.md",
        "AGENTS.md",
        "Client/CLAUDE.md",
    )

    original_count = len(scan_result.get("files", []))
    scan_result["files"] = [
        f for f in scan_result.get("files", [])
        if any(f.get("path", "").startswith(p) for p in ALLOWED_PREFIXES)
    ]
    filtered_count = len(scan_result["files"])

    output_path.write_text(json.dumps(scan_result, ensure_ascii=False, indent=2), encoding="utf-8")

    log.info("Phase 1 complete. Found %d files (filtered from %d).", filtered_count, original_count)
    return scan_result


def phase1_5_batch(project_root: Path) -> Dict[str, Any]:
    """Phase 1.5: Compute semantic batches."""
    log.info("[Phase 1.5/7] Computing semantic batches...")

    batch_script = str(SKILL_DIR / "compute-batches.mjs")
    output_path = project_root / ".understand-anything" / "intermediate" / "batches.json"

    result = run_node_script(batch_script, [str(project_root)], cwd=str(project_root), timeout=120)
    if result.returncode != 0:
        raise RuntimeError(f"compute-batches.mjs failed: {result.stderr[:1000]}")

    if not output_path.exists():
        raise RuntimeError(f"Batches output not found: {output_path}")

    batches = json.loads(output_path.read_text(encoding="utf-8"))
    batch_count = len(batches.get("batches", []))
    log.info("Phase 1.5 complete. %d batches.", batch_count)
    return batches


FILE_ANALYZER_PROMPT = """\
You are a code analysis engine. Given source file contents, produce a JSON object with "nodes" and "edges" arrays.

## Node schema
Each node: {"id": "<type>:<filePath>", "type": "<file|config|document|module>", "name": "<short name>", "filePath": "<relative path>", "summary": "<1-2 sentence description>", "tags": ["tag1", "tag2"], "complexity": "<simple|moderate|complex>"}

## Edge schema
Each edge: {"source": "<node id>", "target": "<node id>", "type": "<imports|calls|depends_on|configures|contains>", "weight": 0.7}

## Rules
- One file-level node per source file
- Detect cross-file dependencies from import/using/require statements
- Summary should describe what the file does, not list its contents
- Tags should be domain concepts (e.g. "battle", "ui", "network", "config")
- Return ONLY the JSON object, no markdown, no explanation

## Language directive
Generate summaries, tags, and descriptions in Chinese.
"""


def phase2_analyze(project_root: Path, scan_result: Dict[str, Any], batches_data: Dict[str, Any], language: str) -> None:
    """Phase 2: Analyze files in batches using simplified LLM calls with file contents."""
    all_files = scan_result.get("files", [])
    log.info("[Phase 2/7] Analyzing %d files...", len(all_files))

    MODULE_SIZE = 30
    modules: List[List[Dict[str, Any]]] = []
    current: List[Dict[str, Any]] = []
    current_dir = ""

    sorted_files = sorted(all_files, key=lambda f: f.get("path", ""))
    for f in sorted_files:
        path = f.get("path", "")
        parts = path.split("/")
        dir_key = "/".join(parts[:3]) if len(parts) > 3 else "/".join(parts[:2])

        if dir_key != current_dir and current:
            modules.append(current)
            current = []
        current_dir = dir_key
        current.append(f)

        if len(current) >= MODULE_SIZE:
            modules.append(current)
            current = []
    if current:
        modules.append(current)

    total = len(modules)
    log.info("Grouped into %d module batches", total)

    intermediate = project_root / ".understand-anything" / "intermediate"
    all_nodes: List[Dict[str, Any]] = []
    all_edges: List[Dict[str, Any]] = []

    for i, module_files in enumerate(modules):
        batch_path = intermediate / f"batch-{i}.json"
        if batch_path.exists():
            try:
                cached = json.loads(batch_path.read_text(encoding="utf-8"))
                all_nodes.extend(cached.get("nodes", []))
                all_edges.extend(cached.get("edges", []))
                log.info("Batch %d/%d: loaded from cache (%d nodes)", i + 1, total, len(cached.get("nodes", [])))
                continue
            except Exception:
                pass

        file_contents: List[str] = []
        for f in module_files:
            fp = project_root / f.get("path", "")
            if fp.exists() and fp.stat().st_size < 50000:
                try:
                    text = fp.read_text(encoding="utf-8", errors="replace")
                    if len(text) > 3000:
                        text = text[:3000] + "\n... (truncated)"
                    file_contents.append(f"### {f.get('path', '')}\n```\n{text}\n```\n")
                except Exception:
                    file_contents.append(f"### {f.get('path', '')} (could not read)\n")
            else:
                file_contents.append(f"### {f.get('path', '')} ({f.get('sizeLines', 0)} lines, {f.get('language', 'unknown')})\n")

        user_prompt = (
            f"Analyze these {len(module_files)} files:\n\n"
            + "\n".join(file_contents)
        )

        if len(user_prompt) > 80000:
            user_prompt = user_prompt[:80000] + "\n... (truncated)"

        log.info("Batch %d/%d: analyzing %d files (%d chars)...", i + 1, total, len(module_files), len(user_prompt))

        try:
            response = llm_call(FILE_ANALYZER_PROMPT, user_prompt, max_tokens=16384)

            batch_result = None
            code_block = re.search(r'```(?:json)?\s*\n([\s\S]*?)\n```', response)
            raw_json = code_block.group(1) if code_block else response

            try:
                batch_result = json.loads(raw_json)
            except json.JSONDecodeError:
                obj_match = re.search(r'\{[^{}]*"nodes"\s*:\s*\[', raw_json)
                if obj_match:
                    start = obj_match.start()
                    depth = 0
                    for idx, ch in enumerate(raw_json[start:], start):
                        if ch == '{':
                            depth += 1
                        elif ch == '}':
                            depth -= 1
                            if depth == 0:
                                try:
                                    batch_result = json.loads(raw_json[start:idx+1])
                                except json.JSONDecodeError:
                                    pass
                                break

            if batch_result and isinstance(batch_result, dict):
                nodes = batch_result.get("nodes", [])
                edges = batch_result.get("edges", [])
                batch_path.write_text(json.dumps(batch_result, ensure_ascii=False, indent=2), encoding="utf-8")
                all_nodes.extend(nodes)
                all_edges.extend(edges)
                log.info("Batch %d: %d nodes, %d edges", i + 1, len(nodes), len(edges))
            else:
                log.warning("Batch %d: could not parse JSON (%d chars)", i + 1, len(response))
                fallback = {"nodes": [], "edges": []}
                batch_path.write_text(json.dumps(fallback), encoding="utf-8")

        except Exception as e:
            log.error("Batch %d failed: %s", i + 1, e)
            fallback = {"nodes": [], "edges": []}
            batch_path.write_text(json.dumps(fallback), encoding="utf-8")

    assembled = {"nodes": all_nodes, "edges": all_edges}
    assembled_path = intermediate / "assembled-graph.json"
    assembled_path.write_text(json.dumps(assembled, ensure_ascii=False, indent=2), encoding="utf-8")
    log.info("Phase 2 complete. Total: %d nodes, %d edges", len(all_nodes), len(all_edges))


def phase4_architecture(project_root: Path, scan_result: Dict[str, Any], language: str) -> List[Dict[str, Any]]:
    """Phase 4: Identify architectural layers."""
    log.info("[Phase 4/7] Identifying architectural layers...")

    assembled_path = project_root / ".understand-anything" / "intermediate" / "assembled-graph.json"
    if not assembled_path.exists():
        log.error("assembled-graph.json not found, skipping architecture phase")
        return []

    assembled = json.loads(assembled_path.read_text(encoding="utf-8"))
    nodes = assembled.get("nodes", [])

    file_nodes = [
        {"id": n["id"], "type": n.get("type"), "name": n.get("name"), "filePath": n.get("filePath"), "tags": n.get("tags", [])}
        for n in nodes
    ]

    system_prompt = (
        "You are an architecture analyst. Given a list of code file nodes with their summaries and tags, "
        "group them into logical architectural layers. Return ONLY a JSON array of layer objects.\n\n"
        "Each layer: {\"id\": \"layer:<kebab-name>\", \"name\": \"<display name>\", \"description\": \"<what this layer does>\", \"nodeIds\": [\"<node ids>\"]}\n\n"
        "Generate all text in Chinese. Return ONLY the JSON array, no markdown, no explanation."
    )

    user_prompt = f"Project: {scan_result.get('name', 'SBT')}\n\nFile nodes ({len(file_nodes)}):\n{json.dumps(file_nodes[:300], ensure_ascii=False)}"

    try:
        response = llm_call(system_prompt, user_prompt, max_tokens=8192)
        code_block = re.search(r'```(?:json)?\s*\n([\s\S]*?)\n```', response)
        raw = code_block.group(1) if code_block else response

        try:
            layers = json.loads(raw)
        except json.JSONDecodeError:
            arr_match = re.search(r'\[[\s\S]*\]', raw)
            layers = json.loads(arr_match.group()) if arr_match else []

        if isinstance(layers, list):
            node_id_set = {n["id"] for n in nodes}
            for layer in layers:
                if "nodes" in layer and "nodeIds" not in layer:
                    layer["nodeIds"] = layer.pop("nodes")
                if isinstance(layer.get("nodeIds"), list):
                    layer["nodeIds"] = [nid for nid in layer["nodeIds"] if nid in node_id_set]
                if "id" not in layer:
                    layer["id"] = f"layer:{layer.get('name', 'unknown').lower().replace(' ', '-')}"
            log.info("Phase 4 complete. %d layers identified.", len(layers))
            return layers
    except Exception as e:
        log.error("Architecture analysis failed: %s", e)

    return []


def phase5_tour(project_root: Path, scan_result: Dict[str, Any], layers: List[Dict[str, Any]], language: str) -> List[Dict[str, Any]]:
    """Phase 5: Build guided tour."""
    log.info("[Phase 5/7] Building guided tour...")

    assembled_path = project_root / ".understand-anything" / "intermediate" / "assembled-graph.json"
    if not assembled_path.exists():
        return []

    assembled = json.loads(assembled_path.read_text(encoding="utf-8"))
    nodes = assembled.get("nodes", [])

    file_nodes = [
        {"id": n["id"], "name": n.get("name"), "summary": n.get("summary", "")[:60], "type": n.get("type")}
        for n in nodes
    ]

    layer_summary = [{"id": l["id"], "name": l.get("name"), "description": l.get("description", "")} for l in layers]

    system_prompt = (
        "You are a codebase tour guide. Given file nodes and architectural layers, "
        "create a guided learning tour with 5-10 steps that introduces the codebase logically.\n\n"
        "Each step: {\"order\": <number>, \"title\": \"<step title>\", \"description\": \"<what to look at and why>\", \"nodeIds\": [\"<node ids to examine>\"]}\n\n"
        "Start with project overview, then cover key layers. Generate all text in Chinese.\n"
        "Return ONLY a JSON array, no markdown, no explanation."
    )

    user_prompt = (
        f"Project: {scan_result.get('name', 'SBT')}\n\n"
        f"Layers:\n{json.dumps(layer_summary, ensure_ascii=False)}\n\n"
        f"Nodes ({len(file_nodes)}):\n{json.dumps(file_nodes[:100], ensure_ascii=False)}"
    )

    try:
        response = llm_call(system_prompt, user_prompt, max_tokens=4096)
        code_block = re.search(r'```(?:json)?\s*\n([\s\S]*?)\n```', response)
        raw = code_block.group(1) if code_block else response

        try:
            tour = json.loads(raw)
        except json.JSONDecodeError:
            arr_match = re.search(r'\[[\s\S]*\]', raw)
            tour = json.loads(arr_match.group()) if arr_match else []

        if isinstance(tour, list):
            node_id_set = {n["id"] for n in nodes}
            for step in tour:
                if "nodesToInspect" in step and "nodeIds" not in step:
                    step["nodeIds"] = step.pop("nodesToInspect")
                if isinstance(step.get("nodeIds"), list):
                    step["nodeIds"] = [nid for nid in step["nodeIds"] if nid in node_id_set]
            tour.sort(key=lambda s: s.get("order", 0))
            log.info("Phase 5 complete. %d tour steps.", len(tour))
            return tour
    except Exception as e:
        log.error("Tour building failed: %s", e)

    return []


def phase7_save(
    project_root: Path,
    scan_result: Dict[str, Any],
    layers: List[Dict[str, Any]],
    tour: List[Dict[str, Any]],
    commit_hash: str,
    output_path: Optional[Path] = None,
) -> Path:
    """Phase 7: Assemble and save the final knowledge graph."""
    log.info("[Phase 7/7] Saving knowledge graph...")

    assembled_path = project_root / ".understand-anything" / "intermediate" / "assembled-graph.json"
    if not assembled_path.exists():
        raise RuntimeError("assembled-graph.json not found")

    assembled = json.loads(assembled_path.read_text(encoding="utf-8"))

    graph = {
        "version": "1.0.0",
        "project": {
            "name": scan_result.get("name", "SBT"),
            "languages": scan_result.get("languages", []),
            "frameworks": scan_result.get("frameworks", []),
            "description": scan_result.get("description", "DayDream game project"),
            "analyzedAt": datetime.now().isoformat(),
            "gitCommitHash": commit_hash,
        },
        "nodes": assembled.get("nodes", []),
        "edges": assembled.get("edges", []),
        "layers": layers,
        "tour": tour,
    }

    if output_path is None:
        output_path = project_root / ".understand-anything" / "knowledge-graph.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(graph, ensure_ascii=False, indent=2), encoding="utf-8")

    meta = {
        "lastAnalyzedAt": datetime.now().isoformat(),
        "gitCommitHash": commit_hash,
        "version": "1.0.0",
        "analyzedFiles": len(scan_result.get("files", [])),
    }
    meta_path = project_root / ".understand-anything" / "meta.json"
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    log.info("Knowledge graph saved to %s", output_path)
    log.info("  Nodes: %d", len(graph["nodes"]))
    log.info("  Edges: %d", len(graph["edges"]))
    log.info("  Layers: %d", len(graph["layers"]))
    log.info("  Tour steps: %d", len(graph["tour"]))

    return output_path


def main():
    parser = argparse.ArgumentParser(description="Generate knowledge graph for SBT project")
    parser.add_argument("--sbt-root", type=Path, default=DEFAULT_SBT_ROOT, help="SBT project root")
    parser.add_argument("--output", type=Path, default=None, help="Output path for knowledge-graph.json")
    parser.add_argument("--language", default="zh", help="Output language (default: zh)")
    args = parser.parse_args()

    project_root = args.sbt_root.resolve()
    if not project_root.is_dir():
        log.error("SBT root not found: %s", project_root)
        sys.exit(1)

    log.info("Project root: %s", project_root)
    log.info("Plugin root: %s", PLUGIN_ROOT)
    log.info("Language: %s", args.language)

    ensure_plugin_built()

    commit_hash = phase0_preflight(project_root)

    meta_path = project_root / ".understand-anything" / "meta.json"
    if meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if meta.get("gitCommitHash") == commit_hash:
            graph_path = project_root / ".understand-anything" / "knowledge-graph.json"
            if graph_path.exists():
                log.info("Graph is up to date at CL %s. Use --force to rebuild.", commit_hash)
                return

    scan_result = phase1_scan(project_root)
    batches_data = phase1_5_batch(project_root)
    phase2_analyze(project_root, scan_result, batches_data, args.language)
    layers = phase4_architecture(project_root, scan_result, args.language)
    tour = phase5_tour(project_root, scan_result, layers, args.language)
    output = phase7_save(project_root, scan_result, layers, tour, commit_hash, args.output)

    also_copy = project_root / "knowledge-graph.json"
    if args.output is None and output != also_copy:
        import shutil
        shutil.copy2(str(output), str(also_copy))
        log.info("Also copied to %s", also_copy)

    log.info("Done.")


if __name__ == "__main__":
    main()
