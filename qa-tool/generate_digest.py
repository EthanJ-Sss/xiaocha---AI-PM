#!/usr/bin/env python3
"""Generate daily digest: fetch yesterday's P4 changelists and summarize with LLM."""

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta

P4_DEPOT = "//GI/DayDream/Branches/SBT"

yesterday = datetime.now() - timedelta(days=1)
yesterday_str = yesterday.strftime("%Y/%m/%d")
today_str = datetime.now().strftime("%Y/%m/%d")
date_label = yesterday.strftime("%Y-%m-%d")

output_path = sys.argv[1] if len(sys.argv) > 1 else "/tmp/daily_digest.json"

result = subprocess.run(
    ["p4", "changes", "-l", "-s", "submitted",
     f"{P4_DEPOT}/...@{yesterday_str},@{today_str}"],
    capture_output=True, text=True, timeout=30,
)

changelists = []
current = None
for line in result.stdout.split("\n"):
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
    try:
        desc = subprocess.run(
            ["p4", "describe", "-s", cl["cl"]],
            capture_output=True, text=True, timeout=10,
        )
        files = []
        in_files = False
        for dl in desc.stdout.split("\n"):
            if dl.startswith("Affected files ..."):
                in_files = True
                continue
            if in_files and dl.startswith("... "):
                files.append(
                    dl.split("#")[0]
                    .replace("... ", "")
                    .replace(f"{P4_DEPOT}/", "")
                )
        cl["files"] = files
    except Exception:
        pass

print(f"Found {len(changelists)} changelists for {date_label}")

if not changelists:
    digest = {
        "date": date_label,
        "summary": f"{date_label} 无提交记录。",
        "changelists": [],
        "generated_at": datetime.now().isoformat(),
    }
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(digest, f, ensure_ascii=False, indent=2)
    print(f"Wrote empty digest to {output_path}")
    sys.exit(0)

raw_text = ""
for cl in changelists:
    raw_text += f"\nCL#{cl['cl']} by {cl['user']} ({cl['date']}):\n{cl['description']}\n"
    if cl.get("files"):
        raw_text += "Files: " + ", ".join(cl["files"][:20]) + "\n"

summary = raw_text[:500] + "..."

api_key = os.environ.get("COMPASS_API_KEY", "")
base_url = os.environ.get("LLM_BASE_URL", "https://compass.llm.shopee.io/compass-api/v1")
model = os.environ.get("LLM_MODEL", "claude-sonnet-4-6")

if api_key:
    try:
        import anthropic

        client = anthropic.Anthropic(api_key=api_key, base_url=base_url)
        resp = client.messages.create(
            model=model,
            max_tokens=3000,
            system=(
                "你是项目变更汇总助手。将以下 Perforce 提交记录整理成结构化的中文汇总报告。"
                "按功能模块和负责人分组，说明每个提交做了什么。格式使用 Markdown。简洁明了。"
            ),
            messages=[{"role": "user", "content": f"请汇总 {date_label} 的提交:\n\n{raw_text}"}],
        )
        summary = "".join(b.text for b in resp.content if hasattr(b, "text"))
        print(f"LLM summary: {len(summary)} chars")
    except Exception as e:
        print(f"LLM failed: {e}, using raw text")

digest = {
    "date": date_label,
    "summary": summary,
    "changelists": changelists,
    "generated_at": datetime.now().isoformat(),
}
with open(output_path, "w", encoding="utf-8") as f:
    json.dump(digest, f, ensure_ascii=False, indent=2)
print(f"Wrote digest to {output_path}")
