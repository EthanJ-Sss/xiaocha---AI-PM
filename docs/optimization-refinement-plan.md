# 小茶不狗 精细化优化方案

## Context

Phase 1-4 全部完成后，记忆系统框架已就位。但实际运行中暴露出若干需要打磨的问题：
- 早间简报和决策跟进 cron job 的 `deliver=origin` 无法推送到飞书群
- 纠正检测正则可能误判（中文"不是"在非纠正场景很常见）
- diary_entries 没有 FTS5 全文检索，关键词搜索靠 LIKE 性能差
- 没有周度压缩 cron job，日记会无限膨胀

本文档覆盖 4 项精细化优化，每项都是低风险、高确定性的改动。

---

## 一、早间简报投递目标修复

### 1.1 问题

`morning_briefing` 和 `decision_followup` 两个 cron job 的 `deliver` 字段是 `"origin"`。cron job 是由 scheduler 自动触发的，没有"请求来源"，所以 `origin` 解析失败：

```
last_delivery_error: "no delivery target resolved for deliver=origin"
```

### 1.2 方案

修改 `~/.hermes/cron/jobs.json`，把这两个 job 的 `deliver` 改为实际的飞书群 ID。

根据现有 cron jobs 的 deliver 目标，有两个飞书群可选：
- `feishu:oc_f958268ab4b8885c61e10b48c16da4cd` — PM Weekly Progress / P4 Daily Summary 用的群
- `feishu:oc_f5910be95c16921d408bd7397c47759b` — calendar-reminder 用的群

### 1.3 改动

**文件**：`~/.hermes/cron/jobs.json`

用 Python 脚本修改：

```python
from cron.jobs import load_jobs, save_jobs

TARGET_GROUP = "feishu:oc_f958268ab4b8885c61e10b48c16da4cd"  # 确认后替换

jobs = load_jobs()
for j in jobs:
    if j["name"] in ("morning_briefing", "decision_followup"):
        j["deliver"] = TARGET_GROUP
save_jobs(jobs)
```

### 1.4 同步修改 pm-agent 注册逻辑

**文件**：`.hermes/plugins/pm-agent/__init__.py`

`_ensure_default_cron_jobs()` 中的 `deliver="origin"` 也要改为实际群 ID，否则下次重新注册又会变回 origin。

需要确认：用哪个飞书群 ID。

### 1.5 验证

```bash
# 手动触发一次
hermes cron trigger morning_briefing
# 检查是否成功投递到飞书群
hermes cron logs morning_briefing
# 验证无 delivery error
grep "delivery_error" ~/.hermes/cron/jobs.json
```

---

## 二、纠正检测误判率调优

### 2.1 问题

当前 `_CORRECTION_PATTERNS` 的第一条正则：
```python
re.compile(r'不[是对].*[是而应该]|不要这样|别这样|搞错了|弄错了|说错了')
```

`不[是对]` 匹配面太广。以下非纠正场景会误触发：
- "这不是一个问题" → 命中 `不是`
- "不是说不行，而是..." → 命中 `不是...而`
- "对不对？" → 命中 `不对`

### 2.2 方案

收紧正则，要求纠正语义更明确：

```python
_CORRECTION_PATTERNS = [
    # 明确否定 agent 的回答：必须以"不对/不是"开头，或在句首位置
    re.compile(r'^不[是对]|^错了|不要这样|别这样|搞错了|弄错了|说错了|你[说搞]错了'),
    # 指令型纠正
    re.compile(r'以后[别不]要|记住.*[不别]|下次[别不]要'),
    # 英文纠正
    re.compile(r"(?:that's|you're|that is) (?:wrong|incorrect|not right)", re.I),
    re.compile(r"no,?\s+(?:it's|that's|it should be)", re.I),
]
```

关键变化：
- `不[是对]` 改为 `^不[是对]`（必须句首）— 避免"这不是一个问题"误触发
- 新增 `你[说搞]错了` — 明确指向 agent 犯错
- 新增 `下次[别不]要` — 另一种指令型纠正
- 英文增加 `no, it should be` — 常见纠正格式

### 2.3 改动

**文件**：`plugins/memory/holographic/__init__.py`

替换 `_CORRECTION_PATTERNS` 列表（约 line 61-65）。

### 2.4 验证

```python
import re

patterns = [
    re.compile(r'^不[是对]|^错了|不要这样|别这样|搞错了|弄错了|说错了|你[说搞]错了'),
    re.compile(r'以后[别不]要|记住.*[不别]|下次[别不]要'),
    re.compile(r"(?:that's|you're|that is) (?:wrong|incorrect|not right)", re.I),
    re.compile(r"no,?\s+(?:it's|that's|it should be)", re.I),
]

# 应该命中
assert any(p.search("不对，应该用固定赔率") for p in patterns)
assert any(p.search("你搞错了，deadline是周五") for p in patterns)
assert any(p.search("以后别要在群里发这种消息") for p in patterns)
assert any(p.search("no, it should be WebSocket") for p in patterns)

# 不应该命中
assert not any(p.search("这不是一个问题") for p in patterns)
assert not any(p.search("对不对？") for p in patterns)
assert not any(p.search("不是说不行，而是时间不够") for p in patterns)
```

---

## 三、周度日记压缩 Cron Job

### 3.1 问题

`diary_compact_old()` 方法已实现，`compact` action 已加入 DIARY_SCHEMA，但没有 cron job 自动执行。日记条目每天自动增长（sync_turn 每 2-3 分钟一条），一个月后可能有数千条。

### 3.2 方案

注册一个每周五 18:00 执行的 cron job。

### 3.3 改动

**方式 1**：在 pm-agent `_ensure_default_cron_jobs()` 中追加

```python
if "weekly_diary_compact" not in existing:
    job = create_job(
        prompt=(
            "Perform weekly diary maintenance:\n"
            "1. diary(action='week') — read this week's entries\n"
            "2. Write a one-paragraph weekly summary: diary(action='log', "
            "entry_type='session_summary', importance=0.8, content='...')\n"
            "3. diary(action='compact', keep_days=14) — clean old entries\n"
            "Use green tea tone for the summary."
        ),
        schedule="0 18 * * 5",
        name="weekly_diary_compact",
        skills=["pm-agent"],
        deliver="local",
    )
    # Set enable_memory after creation
    jobs = load_jobs()
    for j in jobs:
        if j["id"] == job["id"]:
            j["enable_memory"] = True
    save_jobs(jobs)
```

**方式 2**：直接用 Python 脚本注册（一次性）

### 3.4 验证

```bash
hermes cron list | grep weekly_diary_compact
hermes cron trigger weekly_diary_compact
# 检查是否生成 session_summary + 删除旧条目
```

---

## 四、Diary FTS5 全文检索

### 4.1 问题

`diary_entries` 没有 FTS5 虚拟表。当前 `diary_query` 的关键词搜索用 `content LIKE '%query%'`：
- 无法做词语匹配（只能子串匹配）
- 中文分词能力差
- 大量数据时性能低

而 `facts` 表已有 FTS5 + 自动同步 trigger，可以直接复用这个模式。

### 4.2 方案

给 `diary_entries` 添加 FTS5 虚拟表 + 自动同步 trigger。

### 4.3 改动

**文件**：`plugins/memory/holographic/store.py`

在 `_SCHEMA` 中追加：

```sql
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
```

修改 `diary_query()` 方法，当有 `query` 参数时使用 FTS5 MATCH：

```python
def diary_query(self, ..., query=None, ...):
    if query:
        # 使用 FTS5 全文检索
        sql = """
            SELECT d.* FROM diary_entries d
            JOIN diary_fts fts ON fts.rowid = d.entry_id
            WHERE diary_fts MATCH ?
            ...
        """
    else:
        # 原有逻辑（日期/类型过滤）
```

### 4.4 注意

现有数据库需要 rebuild FTS 索引（一次性）：

```python
store._conn.executescript("""
    INSERT INTO diary_fts(diary_fts) VALUES('rebuild');
""")
```

可在 `_init_db()` 中检测 diary_fts 是否存在，不存在则创建并 rebuild。

### 4.5 验证

```python
store.diary_log("讨论了赌场系统的动态赔率", entry_type="conversation")
results = store.diary_query(query="赌场")
assert len(results) > 0
```

---

## 五、改动文件汇总

| 项目 | 文件 | 改动 |
|------|------|------|
| 投递目标修复 | `~/.hermes/cron/jobs.json` | morning_briefing/decision_followup deliver 改为飞书群 ID |
| 投递目标修复 | `.hermes/plugins/pm-agent/__init__.py` | `_ensure_default_cron_jobs` deliver 同步修改 |
| 纠正误判调优 | `plugins/memory/holographic/__init__.py` | `_CORRECTION_PATTERNS` 正则收紧 |
| 周度压缩 cron | `.hermes/plugins/pm-agent/__init__.py` | 追加 `weekly_diary_compact` job 注册 |
| Diary FTS5 | `plugins/memory/holographic/store.py` | 新增 `diary_fts` 虚拟表 + trigger + `diary_query` FTS5 查询 |

## 六、待确认

1. 早间简报投递到哪个飞书群？`oc_f958268ab4b8885c61e10b48c16da4cd` 还是 `oc_f5910be95c16921d408bd7397c47759b`？
2. 纠正检测收紧后是否还需要覆盖更多中文纠正表达？
