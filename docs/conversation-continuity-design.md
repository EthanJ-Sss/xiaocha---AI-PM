# 小茶不狗 对话连续性设计 — 跨 Session 上下文保持

## 问题分析

### 当前断裂点

小茶在以下场景中会**彻底丢失对话上下文**：

| 场景 | 触发条件 | 现有行为 | 用户感受 |
|------|----------|----------|----------|
| 空闲超时 | 默认 2 小时无消息 | Session 重置，注入 "[no prior context]" | "刚才说的她全忘了" |
| 每日重置 | 每天凌晨定时重置 | 同上 | "昨天讨论的方案白说了" |
| Gateway 重启 | 服务更新/崩溃恢复 | 近期 session 标记 suspended，重启后重置 | "服务器重启一下全没了" |
| 手动 /reset | 用户主动重置 | 清空历史 | 预期行为，但也丢了上下文 |

### 现有缓解机制（不够用）

1. **Memory flush**（`gateway/run.py:750-848`）：Session 过期前启动临时 Agent 回顾对话，保存重要信息到 MEMORY.md / USER.md。
   - **问题**：只保存"事实"（偏好、环境信息），**不保存对话进度**（聊到哪了、在讨论什么、待办事项）

2. **Session reset notice**（`gateway/run.py:5944-6006`）：新 session 开始时注入系统提示 "[no prior context]"。
   - **问题**：这句话直接告诉 Agent "你没有上下文"，等于主动放弃连续性

3. **`/resume` 命令**：用户可以手动恢复之前的 session。
   - **问题**：需要用户主动操作，且恢复的是完整历史（可能很长），不是精简摘要

### 核心矛盾

Session 重置是**必要的**（控制 token 成本、清理长对话），但重置时不应该丢失**语义上下文**。我们需要的是：

> **Session 可以重置，但对话的"线索"不能断。**

---

## 设计方案：三层对话连续性

```
┌──────────────────────────────────────────────────────────┐
│  第 1 层：Session 摘要 (session_summary)                  │
│  每次 session 结束时自动生成结构化摘要                     │
│  记录：在聊什么、聊到哪了、有什么待办                      │
├──────────────────────────────────────────────────────────┤
│  第 2 层：对话日记 (diary + entry_type='conversation')    │
│  每轮对话后自动提取关键信息写入日记                        │
│  记录：讨论了什么、决定了什么、谁说了什么                   │
├──────────────────────────────────────────────────────────┤
│  第 3 层：上下文注入 (context injection)                  │
│  新 session 开始时自动注入最近的摘要和日记                  │
│  让 Agent 知道"上次聊到哪了"而不是 "no prior context"      │
└──────────────────────────────────────────────────────────┘
```

---

## 第 1 层：Session 摘要

### 设计思路

每次 session 结束（过期、重置、重启）时，在 memory flush 阶段，让 flush agent 生成一份**结构化摘要**，存入 diary。这不是保存"事实"，而是保存"进度"。

### 数据结构

在 `diary_entries` 表中新增 entry_type `session_summary`：

```
entry_type: "session_summary"
content: 结构化的 session 摘要（JSON 格式）
importance: 0.9（高优先级，确保被 prefetch 检索到）
session_id: 结束的 session 的 ID
```

摘要内容格式：

```json
{
  "session_id": "20260506_143022_a1b2c3d4",
  "duration": "约 45 分钟",
  "participants": ["午阳", "老白"],
  "topics": [
    "赌场系统的 UI 设计方案",
    "异步 PVP 的技术选型"
  ],
  "decisions": [
    "赌场系统采用卡牌翻转动画",
    "异步 PVP 用 WebSocket 实现"
  ],
  "pending": [
    "老白需要出异步 PVP 的技术方案文档",
    "午阳需要完成赌场 UI 的线框图"
  ],
  "last_topic": "正在讨论赌场系统的赔率计算公式，还没讨论完",
  "mood": "顺利，大部分议题达成共识"
}
```

### 实现

#### 改动 1：扩展 flush prompt（`gateway/run.py:814-840`）

现有的 flush prompt 只让 Agent 保存 memory 和 skill。扩展它，让 Agent 额外生成 session 摘要并写入 diary：

```python
flush_prompt += (
    "4. Generate a structured session summary using the diary tool. Call:\n"
    "   diary(action='log', entry_type='session_summary', importance=0.9, "
    "content='...')\n"
    "   The content should be a brief summary covering:\n"
    "   - Main topics discussed in this session\n"
    "   - Decisions made\n"
    "   - Pending items or unfinished discussions\n"
    "   - What was the last topic being discussed (so the next session can continue)\n"
    "   Write in the same language the conversation used. Be concise but complete.\n"
)
```

#### 改动 2：diary_entries 表新增 entry_type 值

在 holographic store.py 的 DIARY_SCHEMA 中追加 `session_summary` 和 `conversation` 到 entry_type enum：

```python
"entry_type": {
    "type": "string",
    "enum": ["event", "decision", "task", "insight", "conversation", "session_summary"],
}
```

#### 改动 3：确保 flush agent 能用 diary 工具

现有 flush agent 创建时 `enabled_toolsets=["memory", "skills"]`。如果 holographic 是 external provider，其工具（包括 diary）通过 MemoryManager 注入，但 flush agent 设置了 `skip_memory=True`。

解决方案：flush agent 改为 `skip_memory=False`，但给它一个 `flush_mode=True` 标记，让 MemoryManager 只加载工具 schema 而不做 prefetch/sync（避免干扰）。

或者更简单的方式：在 flush prompt 中直接用 `memory` tool 的 diary-like 数据存到 MEMORY.md，然后在下次 session 时由 prefetch 读取。但这会占用 MEMORY.md 有限的 2200 字符。

**推荐方案**：修改 flush agent 为 `skip_memory=False`，让它能调用 diary 工具。同时把 `enabled_toolsets` 扩展为 `["memory", "skills", "holographic"]`（或者直接不限制 toolset）。

---

## 第 2 层：对话自动日记

### 设计思路

不等到 session 结束再记录，而是**对话过程中实时记录关键信息**。这样即使 flush 失败（比如 gateway 崩溃），也不会完全丢失上下文。

### 自动记录触发规则

在 holographic 的 `sync_turn()` 中实现。每轮对话结束后自动检测是否需要记录：

```python
# 触发条件（任一命中即记录）
CONVERSATION_TRIGGERS = {
    # 决策类
    "decision": [
        "决定", "确认", "就这样", "agreed", "decided", "确定了",
        "方案是", "我们就用", "选择", "采用",
    ],
    # 任务分配类
    "task": [
        "你去做", "你负责", "帮我", "记得", "deadline",
        "需要完成", "任务是", "TODO", "接下来",
    ],
    # 问题/讨论类（只在讨论持续多轮时记录）
    "conversation": [
        "怎么看", "你觉得", "讨论一下", "方案", "设计",
        "问题是", "挑战是", "考虑", "权衡",
    ],
    # 信息共享类
    "insight": [
        "发现", "原来", "才知道", "注意到",
        "bug", "问题", "风险", "冲突",
    ],
}
```

### 记录内容格式

不是记录原始对话，而是**提取一行摘要**：

```
[conversation] 午阳和小茶讨论了赌场系统的赔率计算，考虑用动态赔率还是固定赔率
[decision] 决定赌场系统采用动态赔率，老白负责实现
[task] 老白需要在周五前出异步PVP的技术方案文档
[insight] 发现 Battle 模块有 6 个 Feature 同时修改，存在合并冲突风险
```

### 实现

#### 改动：holographic `sync_turn()` 增强

```python
import time
import re

_CONVERSATION_TRIGGERS = {
    "decision": ["决定", "确认", "就这样", "agreed", "decided", "确定了",
                  "方案是", "我们就用", "选择", "采用"],
    "task": ["你去做", "你负责", "帮我做", "记得做", "deadline",
             "需要完成", "任务是", "接下来要"],
    "conversation": ["怎么看", "你觉得", "讨论一下", "设计方案",
                      "问题是", "挑战是", "考虑", "权衡"],
    "insight": ["发现", "原来", "才知道", "注意到",
                "bug", "问题", "风险", "冲突"],
}

def sync_turn(self, user_content, assistant_content, *, session_id=""):
    if not self._store:
        return
    # Rate limit: 最多每 3 分钟记录一次
    now = time.time()
    if hasattr(self, "_last_diary_sync") and (now - self._last_diary_sync) < 180:
        return

    combined = f"{user_content}\n{assistant_content}"
    entry_type = None

    for etype, triggers in _CONVERSATION_TRIGGERS.items():
        if any(t in combined for t in triggers):
            entry_type = etype
            break

    if not entry_type:
        return

    # 提取摘要：取 user 消息的前 100 字 + assistant 回复的关键句
    user_summary = user_content[:100].replace("\n", " ").strip()
    # 找 assistant 回复中的第一句关键句（非空行）
    asst_lines = [l.strip() for l in assistant_content.split("\n") if l.strip()]
    asst_summary = asst_lines[0][:100] if asst_lines else ""

    content = f"{user_summary}"
    if asst_summary and len(content) < 150:
        content += f" → {asst_summary}"

    try:
        self._store.diary_log(
            content=content,
            entry_type=entry_type,
            session_id=session_id,
        )
        self._last_diary_sync = now
    except Exception as e:
        logger.debug("diary auto-sync failed: %s", e)
```

---

## 第 3 层：上下文注入

### 设计思路

新 session 开始时，不再说 "[no prior context]"，而是注入最近的 session 摘要和对话日记，让 Agent 知道"上次聊到哪了"。

### 注入时机和位置

有两个注入点可以利用：

#### 注入点 A：`pre_llm_call` hook（PM Agent 的 `feishu_link_detector`）

在 `is_first_turn=True` 时注入。优点是不需要改 gateway 核心代码，纯插件层面实现。

```python
def feishu_link_detector(user_message="", is_first_turn=False, **kw):
    parts = []
    # ... 现有 knowledge 文件注入 ...

    # 新 session 首轮：注入最近的对话上下文
    if is_first_turn:
        continuity_context = _build_continuity_context()
        if continuity_context:
            parts.append(continuity_context)

    # ... 现有飞书 URL 检测 ...
```

#### 注入点 B：holographic 的 `prefetch()`

在 prefetch 中检查是否是新 session（通过 session_id 变化判断），如果是则注入摘要。

**推荐**：两个都做。`pre_llm_call` hook 注入结构化上下文（更可靠），`prefetch` 注入相关事实（语义匹配）。

### 注入内容格式

```
--- 对话延续上下文 ---
[上次 session 摘要 (2026-05-06 14:30)]
讨论了赌场系统的赔率计算和异步 PVP 技术选型。
决定：赌场用动态赔率，PVP 用 WebSocket。
未完成：老白的技术方案文档，午阳的 UI 线框图。
上次最后在讨论：赌场赔率的具体计算公式。

[今日对话记录]
- [decision] 决定赌场系统采用动态赔率
- [task] 老白需要出异步 PVP 技术方案
- [conversation] 讨论了 Battle 模块的冲突风险
```

### 实现

#### 改动 1：替换 "no prior context" 提示

在 `gateway/run.py:5946-5954`，把 "[no prior context]" 改为从 diary 读取的上下文：

```python
if getattr(session_entry, 'was_auto_reset', False):
    reset_reason = getattr(session_entry, 'auto_reset_reason', None) or 'idle'

    # 尝试从 diary 获取最近的 session 摘要
    continuity_context = _get_session_continuity_context()

    if continuity_context:
        context_note = (
            f"[System note: Previous session ended ({reset_reason}). "
            f"Here is the context from recent sessions to maintain continuity:]\n\n"
            f"{continuity_context}"
        )
    else:
        # 原有行为：无可用上下文
        context_note = "[System note: Previous session expired. No recent context available.]"

    context_prompt = context_note + "\n\n" + context_prompt
```

#### 改动 2：新增上下文构建函数

```python
def _get_session_continuity_context() -> str:
    """从 diary 读取最近的 session 摘要和对话记录，构建延续上下文。"""
    try:
        from plugins.memory.holographic.store import MemoryStore
        from hermes_constants import get_hermes_home
        db_path = get_hermes_home() / "memory_store.db"
        if not db_path.exists():
            return ""

        store = MemoryStore(str(db_path))

        parts = []

        # 1. 最近的 session_summary（最重要）
        summaries = store.diary_query(
            entry_type="session_summary",
            limit=2,
        )
        if summaries:
            latest = summaries[0]
            parts.append(
                f"[Last session summary ({latest['date']} {latest['created_at']})]\n"
                f"{latest['content']}"
            )

        # 2. 今天的对话日记
        today_entries = store.diary_today()
        conversation_entries = [
            e for e in today_entries
            if e["entry_type"] in ("conversation", "decision", "task", "insight")
        ]
        if conversation_entries:
            lines = [f"- [{e['entry_type']}] {e['content']}" for e in conversation_entries[-8:]]
            parts.append(
                f"[Today's conversation log]\n" + "\n".join(lines)
            )

        # 3. 昨天的对话日记（如果今天没有记录）
        if not conversation_entries:
            yesterday_entries = store.diary_yesterday()
            conv_yesterday = [
                e for e in yesterday_entries
                if e["entry_type"] in ("conversation", "decision", "task", "session_summary")
            ]
            if conv_yesterday:
                lines = [f"- [{e['entry_type']}] {e['content']}" for e in conv_yesterday[-5:]]
                parts.append(
                    f"[Yesterday's conversation log]\n" + "\n".join(lines)
                )

        store.close()

        if not parts:
            return ""
        return "--- Conversation Continuity Context ---\n" + "\n\n".join(parts)
    except Exception:
        return ""
```

#### 改动 3：PM Agent hook 注入（`pm-agent/tools.py`）

增强 `feishu_link_detector`，在首轮注入时间上下文：

```python
def feishu_link_detector(user_message="", is_first_turn=False, **kw):
    parts = []

    # 现有：knowledge 文件注入
    knowledge_dir = Path(__file__).parent / "knowledge"
    if knowledge_dir.is_dir():
        for kf in sorted(knowledge_dir.glob("*.md")):
            # ... 现有逻辑 ...

    # 新增：首轮注入对话延续上下文
    if is_first_turn:
        try:
            from plugins.memory.holographic.store import MemoryStore
            from hermes_constants import get_hermes_home
            db_path = get_hermes_home() / "memory_store.db"
            if db_path.exists():
                store = MemoryStore(str(db_path))
                # 昨日摘要
                yesterday = store.diary_yesterday()
                if yesterday:
                    lines = [
                        f"- [{e['entry_type']}] {e['content']}"
                        for e in yesterday[-5:]
                    ]
                    parts.append(
                        f"--- Yesterday's Activity ---\n" + "\n".join(lines)
                    )
                store.close()
        except Exception as e:
            logger.debug("[pm-agent] continuity injection failed: %s", e)

    # 现有：飞书 URL 检测
    if user_message:
        urls = find_feishu_urls(user_message)
        # ... 现有逻辑 ...
```

---

## 完整数据流

```
对话进行中
    │
    ├── 每轮 sync_turn()
    │   └── 检测关键词 → 写入 diary (conversation/decision/task/insight)
    │
    ├── Session 过期 / 重置
    │   └── flush agent 启动
    │       ├── 保存 memory/user (现有)
    │       └── 生成 session_summary → 写入 diary (新增)
    │
    └── 新 Session 开始
        ├── gateway 检测 was_auto_reset
        │   └── 读取最近 session_summary + 今日/昨日 diary
        │       └── 替换 "[no prior context]" 为延续上下文
        │
        ├── pre_llm_call hook (PM Agent)
        │   └── is_first_turn=True → 注入昨日活动摘要
        │
        └── prefetch() (Holographic)
            └── 检索相关 fact + 昨日 diary
```

### Session 生命周期中的关键时刻

```
t0: Session 创建
    → Agent 初始化，加载 RULES.md + MEMORY.md + USER.md
    → holographic prefetch() 注入昨日日记
    → pre_llm_call hook 注入 knowledge + 延续上下文

t1~tN: 对话进行
    → 每轮 sync_turn() 自动检测并记录 diary
    → 每轮 prefetch() 检索相关 fact

tEnd: Session 过期
    → memory flush agent 启动
    → 保存 memory/user (现有)
    → 生成 session_summary diary (新增)
    → Session 重置

t0': 新 Session 创建（用户发来新消息）
    → was_auto_reset=True
    → 读取最近 session_summary → 注入为上下文
    → 读取今日 diary → 注入为上下文
    → Agent 知道 "上次在讨论赌场赔率公式"
    → 用户继续说 "我们接着聊赔率的事" → Agent 能无缝衔接
```

---

## 涉及的文件改动

| 文件 | 改动 | Phase |
|------|------|-------|
| `plugins/memory/holographic/__init__.py` | `sync_turn()` 自动对话日记；`DIARY_SCHEMA` 追加 entry_type | Phase 2 |
| `plugins/memory/holographic/store.py` | `diary_query` 支持 entry_type 过滤（已支持） | 已完成 |
| `gateway/run.py:814-840` | flush prompt 追加 session_summary 生成指令 | Phase 2 |
| `gateway/run.py:5946-5954` | 替换 "[no prior context]" 为 diary 延续上下文 | Phase 2 |
| `gateway/run.py` | 新增 `_get_session_continuity_context()` 函数 | Phase 2 |
| `.hermes/plugins/pm-agent/tools.py` | `feishu_link_detector` 首轮注入昨日活动 | Phase 2 |

---

## 边界情况处理

### 1. Gateway 崩溃（没有 flush 机会）

sync_turn() 在每轮对话后实时写入 diary，所以即使 gateway 崩溃没有触发 flush，最近的对话记录也不会丢失。只是缺少 session_summary（结构化摘要），但 diary 条目本身足够提供上下文。

### 2. 多用户群聊

diary 条目带有 `user_id` 字段。群聊场景下，每个用户的对话记录都会标注来源。上下文注入时可以按 user_id 过滤，只显示当前用户的相关记录。

### 3. 上下文过长

注入的延续上下文有长度限制：
- session_summary：最多取最近 2 条
- 今日/昨日 diary：最多取最近 8 条
- 总长度上限：约 2000 字符

超过的部分被截断。这保证了不会因为上下文注入导致 system prompt 膨胀。

### 4. 隐私和敏感信息

diary 条目经过摘要提取，不存储原始对话全文。摘要内容同样经过 `_scan_memory_content()` 安全扫描，阻止注入攻击和敏感信息泄露。

### 5. flush agent 调用 diary 工具

当前 flush agent 使用 `skip_memory=True` + `enabled_toolsets=["memory", "skills"]`。要让它调用 diary，需要：

方案 A（推荐）：在 flush prompt 中用 memory tool 存一条 session 摘要到 MEMORY.md，内容标记为 `[SESSION_SUMMARY]`，下次 session 由 prefetch 读取后移除。不需要改 flush agent 配置。

方案 B：改 flush agent 为 `skip_memory=False`，让 holographic provider 加载，diary 工具自然可用。风险是 flush agent 可能触发不必要的 prefetch/sync。

方案 C：给 flush agent 追加 `enabled_toolsets=["memory", "skills", "fact_store", "diary"]`，精确控制可用工具。

---

## 与其他 Phase 的关系

本设计是 Phase 2 的核心内容，与 Phase 1（铁律 + 基础日记）和 Phase 3-4（团队画像 + 主动推送）独立。

```
Phase 1 (已完成)     Phase 2 (本设计)           Phase 3            Phase 4
┌──────────┐     ┌───────────────────┐    ┌──────────────┐   ┌────────────────┐
│ RULES.md │     │ sync_turn() 自动   │    │ 团队 roster   │   │ enable_memory  │
│ diary 基础│────→│ session_summary   │───→│ 纠正检测      │──→│ 早间简报       │
│          │     │ 上下文注入         │    │ member prefetch│   │ 决策跟进       │
└──────────┘     └───────────────────┘    └──────────────┘   └────────────────┘
```

Phase 2 完成后，小茶将具备：
- 对话过程中自动记录关键信息
- Session 结束时生成结构化摘要
- 新 Session 开始时自动恢复上下文
- 跨 Session 的对话连续性
