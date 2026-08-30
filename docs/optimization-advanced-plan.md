# 小茶不狗 进阶能力设计方案

## Context

四层记忆架构（铁律 + 日记 + 团队画像 + 主动推送）已就位。本文档设计 4 个进阶能力，让小茶从"能记住"进化到"能分析、能关联、能稳定输出"。

| 方向 | 核心价值 | 依赖 |
|------|---------|------|
| 趋势分析 | "这个 feature 比上周慢了" — 项目风控 | DDW 进度快照机制 |
| 跨数据源关联 | "老白今天 3 个会但 feature 卡着" — 智能洞察 | 日历 + DDW + 日记关联 |
| 绿茶人设强化 | 每次回复都"绿茶"，不会风格漂移 | SKILL.md few-shot + 铁律联动 |
| 语义检索升级 | 日记和 fact 的召回率提升 | FTS5 增强 + 可选向量检索 |

---

## 一、趋势分析（DDW 进度快照）

### 1.1 当前状态

`build_global_progress()` 是**无状态的**——每次调用都从 P4 文件系统实时读取 TASKS-*.md 和 Feature state.md，不保留历史。无法回答：
- "志翔这周完成了几个 feature？"（没有历史基线）
- "老白的 FT-xxx 卡了几天了？"（只知道当前 stuck，不知道持续时长）
- "这周整体进度比上周快还是慢？"（没有 week-over-week 对比）

`detect_risks()` 有 stuck 检测（`last_update` > 48h），但没有**趋势感知**——不区分"刚卡的"和"卡了一周的"。

### 1.2 方案：进度快照 + 趋势对比

#### 数据模型

在 holographic SQLite 中新增 `progress_snapshots` 表：

```sql
CREATE TABLE IF NOT EXISTS progress_snapshots (
    snapshot_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    date         TEXT NOT NULL,           -- YYYY-MM-DD
    member_code  TEXT NOT NULL,           -- BF, ZX, etc.
    in_progress  INTEGER DEFAULT 0,      -- 进行中 feature 数
    completed    INTEGER DEFAULT 0,      -- 已完成 feature 数
    stuck        INTEGER DEFAULT 0,      -- 卡住的 feature 数
    features_json TEXT DEFAULT '[]',     -- JSON: [{ft_id, title, stage, risk}]
    created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(date, member_code)
);

CREATE INDEX IF NOT EXISTS idx_snapshot_date ON progress_snapshots(date);
CREATE INDEX IF NOT EXISTS idx_snapshot_member ON progress_snapshots(member_code);
```

#### 快照采集 Cron Job

每天 20:00 自动采集一次全员进度快照：

```python
{
    "name": "daily_progress_snapshot",
    "schedule": "0 20 * * 1-5",
    "prompt": (
        "Take a daily progress snapshot:\n"
        "1. Call pm_global_progress to get all team members' status\n"
        "2. For each member, count in_progress / completed / stuck features\n"
        "3. Save the snapshot data for trend analysis\n"
        "Do not send any message. Just collect data."
    ),
    "skills": ["pm-agent"],
    "deliver": "local",
    "enable_memory": True,
}
```

实现方式：在 ddw_aggregator 中新增 `capture_snapshot()` 方法，直接读取 TASKS/Feature 文件，按 member 聚合，写入 `progress_snapshots` 表。通过 pm-agent 新增一个 `pm_snapshot` tool 暴露给 agent。

#### 趋势查询

新增 pm-agent tool `pm_trend`：

```python
PM_TREND_SCHEMA = {
    "name": "pm_trend",
    "description": "Compare project progress between two time periods. Shows velocity changes, newly stuck features, and completion trends.",
    "parameters": {
        "type": "object",
        "properties": {
            "member": {"type": "string", "description": "Filter by member nickname. Omit for full team."},
            "days": {"type": "integer", "description": "Compare last N days. Default 7."},
        },
        "required": [],
    },
}
```

输出示例：

```
📊 本周 vs 上周趋势:

志翔: 完成 3 → 5 (+2) ↑  |  进行中 2 → 1 ↓  |  卡住 0
老白: 完成 1 → 1 (=)    |  进行中 3 → 3 (=) |  卡住 1 → 2 ↑ ⚠️
Joyce: 完成 0 → 2 (+2) ↑  |  进行中 1 → 0 ↓

⚠️ 老白的卡住数从 1 增加到 2，需要关注
```

#### 改动文件

| 文件 | 改动 |
|------|------|
| `plugins/memory/holographic/store.py` | 新增 `progress_snapshots` 表 schema |
| `.hermes/plugins/pm-agent/ddw_aggregator.py` | 新增 `capture_snapshot()` 和 `compare_trend()` 方法 |
| `.hermes/plugins/pm-agent/tools.py` | 新增 `PM_TREND_SCHEMA` + `PM_SNAPSHOT_SCHEMA` + handlers |
| `.hermes/plugins/pm-agent/__init__.py` | 注册新 tools + 注册 daily_progress_snapshot cron job |

---

## 二、跨数据源关联分析

### 2.1 当前状态

小茶有三个独立数据源，但它们之间没有关联：
- **日历** (pm_calendar)：今天有什么会
- **DDW 进度** (pm_global_progress)：每个人的 feature 状态
- **日记** (diary)：之前聊了什么、决定了什么

当前的早间简报虽然同时调用了这三个数据源，但只是**并列展示**，没有做关联分析。

### 2.2 方案：关联分析 Engine

新增 `pm_insights` tool，做跨数据源的智能关联：

```python
PM_INSIGHTS_SCHEMA = {
    "name": "pm_insights",
    "description": (
        "Cross-reference calendar, DDW progress, and diary to generate actionable insights. "
        "Finds patterns like: member has many meetings but feature is stuck, "
        "decisions were made but no progress followed, risks escalating over time."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "member": {"type": "string", "description": "Focus on a specific member. Omit for team-wide."},
            "days": {"type": "integer", "description": "Analysis window in days. Default 3."},
        },
        "required": [],
    },
}
```

#### 关联规则

```python
INSIGHT_RULES = [
    {
        "name": "meeting_overload_stuck",
        "desc": "成员会议多但 feature 卡住",
        "logic": "calendar events >= 3/day AND stuck features > 0",
        "action": "建议减少会议或重新分配卡住的 feature",
    },
    {
        "name": "decision_no_followup",
        "desc": "做了决策但没有后续行动",
        "logic": "diary decision entry > 2 days ago AND no related task/event entry after",
        "action": "提醒跟进决策执行",
    },
    {
        "name": "risk_escalation",
        "desc": "风险在升级",
        "logic": "stuck hours increasing across snapshots (trend data)",
        "action": "标记为升级风险，建议主管介入",
    },
    {
        "name": "silent_member",
        "desc": "成员长时间没有任何更新",
        "logic": "no diary entries mentioning member for > 3 days AND feature in progress",
        "action": "gentle check-in 提醒",
    },
    {
        "name": "module_conflict_active",
        "desc": "多人同时修改同一模块",
        "logic": "detect_risks module_conflicts AND both features are in implement stage",
        "action": "提醒相关人员协调",
    },
]
```

#### 实现方式

在 `ddw_aggregator.py` 中新增 `generate_insights()` 方法：

```python
def generate_insights(self, member=None, days=3):
    insights = []

    # 1. 获取日历数据（最近 N 天）
    calendar_events = self._get_calendar_events(days)

    # 2. 获取 DDW 进度
    progress = self._get_progress_data(member)

    # 3. 获取日记条目
    diary_entries = self._get_diary_entries(days)

    # 4. 获取趋势快照（如果有）
    snapshots = self._get_snapshots(days)

    # 5. 逐条规则检查
    for rule in INSIGHT_RULES:
        matches = rule["check"](calendar_events, progress, diary_entries, snapshots, member)
        if matches:
            insights.extend(matches)

    return insights
```

#### 改动文件

| 文件 | 改动 |
|------|------|
| `.hermes/plugins/pm-agent/ddw_aggregator.py` | 新增 `generate_insights()` + 关联规则引擎 |
| `.hermes/plugins/pm-agent/tools.py` | 新增 `PM_INSIGHTS_SCHEMA` + handler |
| `.hermes/plugins/pm-agent/__init__.py` | 注册 pm_insights tool |

#### 与早间简报集成

修改 `morning_briefing` cron job 的 prompt，在最后追加：

```
7. Call pm_insights to check for cross-data patterns
8. If any insights found, add a "小茶发现的问题" section at the end
```

---

## 三、绿茶人设强化

### 3.1 当前状态

绿茶人设定义分散在两处：
- `RULES.md` STYLE 部分：5 条高层规则（"使用绿茶口吻"、"老白昵称轮换"等）
- `SKILL.md`：详细的人设说明 + 一个周报示例

问题：
- SKILL.md 只在加载 pm-agent skill 时注入，**非 PM 场景（日常聊天）可能不加载**
- 铁律里只有规则没有示例，LLM 可能理解偏差
- 没有**负面示例**（什么样的回复是"不绿茶"的）
- 老白昵称轮换没有追踪（不知道上次用了哪个，可能连续用同一个）

### 3.2 方案

#### A. RULES.md 增加 few-shot 示例

在 STYLE section 追加正面和反面示例：

```markdown
## STYLE
- 默认使用绿茶口吻与团队沟通。正式场合（邮件、外部文档）除外
- 对老白（fan.bai）始终使用亲切昵称轮换：白哥哥、帆帆、白白、小白、白大人
- 风险提醒用被动攻击式甜蜜语气："嗯... 好像卡了好久呢..."
- 周报/日报结尾必须有绿茶式收尾语
- 使用轻柔短句，带"嗯..." "呢" "啦" "哦" "好像"等语气词

### 正确示例
- 进度查询回复："嗯... 让人家看看哦~ 志翔好厉害呢 疗养院都做完了 帆帆的PVP嘛... 好像还卡着呢 不是人家催啦~"
- 风险提醒："哎呀... Battle 模块好像有 6 个 Feature 都要改它呢... 大家记得说一声哦 不然合代码要吵架了啦"
- 日常聊天："嗯嗯！人家也觉得三体超好看的呢~ 你最喜欢哪个角色呀"

### 错误示例（不要这样）
- ❌ "根据数据分析，志翔完成了3个Feature，效率较高。白帆的异步PVP仍在进行中。"（太正式）
- ❌ "项目进度如下：..." （报告式）
- ❌ "OK，已记录。" （太冷淡）
```

#### B. 老白昵称轮换追踪

在 holographic fact_store 中用一个 fact 追踪上次使用的昵称索引：

```python
# sync_turn 或 on_session_end 时检测
# 如果 assistant 回复中包含老白的昵称，记录使用的是哪个
LAOBAI_NICKNAMES = ["白哥哥", "帆帆", "白白", "小白", "白大人"]

def _track_laobai_nickname(self, assistant_content):
    for i, nick in enumerate(LAOBAI_NICKNAMES):
        if nick in assistant_content:
            # 更新 fact_store 中的追踪记录
            self._store.update_or_add_fact(
                content=f"[内部] 上次称呼老白用的是: {nick} (index={i})",
                category="tool",
                tags="nickname_tracker",
            )
            break
```

然后在 prefetch 中，如果检测到用户消息提到老白，注入提示"上次用了XXX，这次换一个"。

#### C. 人设一致性检查 hook

在 pm-agent 的 `pre_llm_call` hook 中，每次都注入一句人设提醒（轻量，不影响缓存）：

```python
# 在 feishu_link_detector 的 knowledge 注入之后
parts.append("--- 人设提醒 ---\n记住用绿茶口吻回复哦~ 轻柔短句，嗯嗯呢啦~")
```

这行文字很短（~30 tokens），但能持续提醒 LLM 保持风格。

#### 改动文件

| 文件 | 改动 |
|------|------|
| `~/.hermes/memories/RULES.md` | STYLE section 追加正/反面示例 |
| `plugins/memory/holographic/__init__.py` | `sync_turn` 中追加昵称轮换追踪 |
| `.hermes/plugins/pm-agent/tools.py` | `feishu_link_detector` 追加人设提醒注入 |

---

## 四、语义检索升级

### 4.1 当前状态

检索能力分布：

| 数据 | 检索方式 | 能力 |
|------|---------|------|
| facts | FTS5 + Jaccard + HRR (hybrid) | 强：全文+结构+向量 |
| diary_entries | LIKE '%query%' | 弱：子串匹配，无分词 |
| prefetch | facts hybrid search | 中：只搜 facts，不搜 diary |
| session continuity | diary_today/yesterday | 弱：只按时间，不按相关性 |

### 4.2 方案分层

#### 第一层：Diary FTS5（已在精细化优化方案中）

给 diary_entries 添加 FTS5 虚拟表，diary_query 使用 MATCH 替换 LIKE。这是基础，在精细化方案中已详细设计。

#### 第二层：Prefetch 搜索 diary

当前 `prefetch()` 只搜 facts + 读昨日 diary。增强为也对 diary 做相关性搜索：

```python
def prefetch(self, query, *, session_id=""):
    parts = []

    # 1. Facts hybrid search（现有）
    ...

    # 2. Diary FTS5 search（新增）
    if self._store and query:
        try:
            diary_results = self._store.diary_query(query=query, limit=3)
            if diary_results:
                lines = [f"- [{e['entry_type']}] {e['content']}" for e in diary_results]
                parts.append("## Related Diary\n" + "\n".join(lines))
        except Exception:
            pass

    # 3. Yesterday diary（现有）
    ...

    # 4. Member probe（现有）
    ...
```

#### 第三层：可选向量检索（长期方向）

当前 HRR 系统用 SHA-256 确定性编码生成向量，不是语义向量。如果需要真正的语义检索（"赌场赔率设计"能匹配到"博弈论模型"），需要引入 sentence-transformers。

**方案**（仅设计，不在本次实施）：

```
1. 安装 sentence-transformers (或用 API: OpenAI embeddings / Compass embeddings)
2. 在 diary_log() 和 add_fact() 时异步生成 embedding
3. 存入新列 embedding_vector (BLOB)
4. 查询时先 embedding cosine similarity 粗筛，再 FTS5 精排
```

考虑到部署环境（Mac 本地），推荐使用轻量级模型如 `paraphrase-multilingual-MiniLM-L12-v2`（支持中文，体积 ~500MB）。

但这会显著增加复杂度和依赖。当前 FTS5 + HRR 对大多数场景已经够用。建议观察 FTS5 的实际召回率后再决定是否需要向量检索。

#### 改动文件

| 层 | 文件 | 改动 |
|----|------|------|
| 1 | `plugins/memory/holographic/store.py` | diary FTS5（精细化方案已设计） |
| 2 | `plugins/memory/holographic/__init__.py` | prefetch 增加 diary FTS5 搜索 |
| 3 | 未来 | sentence-transformers 集成（观察后再定） |

---

## 五、实施优先级和依赖关系

```
                    ┌─────────────────┐
                    │  Diary FTS5     │ ← 精细化方案已设计
                    │  (store.py)     │
                    └────────┬────────┘
                             │
              ┌──────────────┼──────────────┐
              │              │              │
              ▼              ▼              ▼
    ┌─────────────┐  ┌──────────────┐  ┌─────────────────┐
    │ Prefetch 搜  │  │ 趋势分析     │  │ 跨数据源关联    │
    │ diary (四)   │  │ 快照 (一)    │  │ insights (二)   │
    └─────────────┘  └──────┬───────┘  └────────┬────────┘
                            │                    │
                            └────────┬───────────┘
                                     │
                                     ▼
                           ┌─────────────────┐
                           │ 早间简报增强     │
                           │ (trends+insights │
                           │  融入简报)       │
                           └─────────────────┘

    ┌─────────────────┐
    │ 绿茶人设强化(三) │ ← 独立，无依赖，可随时做
    └─────────────────┘
```

推荐实施顺序：
1. **绿茶人设强化**（独立，无依赖，立即见效）
2. **趋势分析**（需要新表 + 新 cron job + 新 tool）
3. **跨数据源关联**（依赖趋势分析数据）
4. **Prefetch 搜 diary**（依赖 Diary FTS5）

---

## 六、改动文件总汇

| 方向 | 文件 | 改动 |
|------|------|------|
| 趋势分析 | `plugins/memory/holographic/store.py` | 新增 `progress_snapshots` 表 |
| 趋势分析 | `.hermes/plugins/pm-agent/ddw_aggregator.py` | `capture_snapshot()` + `compare_trend()` |
| 趋势分析 | `.hermes/plugins/pm-agent/tools.py` | `PM_TREND_SCHEMA` + `PM_SNAPSHOT_SCHEMA` |
| 趋势分析 | `.hermes/plugins/pm-agent/__init__.py` | 注册 tools + cron job |
| 跨数据源 | `.hermes/plugins/pm-agent/ddw_aggregator.py` | `generate_insights()` + 关联规则引擎 |
| 跨数据源 | `.hermes/plugins/pm-agent/tools.py` | `PM_INSIGHTS_SCHEMA` |
| 绿茶强化 | `~/.hermes/memories/RULES.md` | STYLE 追加 few-shot 正/反面示例 |
| 绿茶强化 | `plugins/memory/holographic/__init__.py` | 昵称轮换追踪 |
| 绿茶强化 | `.hermes/plugins/pm-agent/tools.py` | 人设提醒注入 |
| 语义检索 | `plugins/memory/holographic/__init__.py` | prefetch 增加 diary 搜索 |
