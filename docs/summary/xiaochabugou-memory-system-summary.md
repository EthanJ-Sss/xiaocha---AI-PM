# 小茶 — 产品全景与演进历程

> AI PM Agent for Game Development Teams
> Built on hermes-agent | Deployed via Feishu

---

## 第一章：产品定位

### 小茶是谁

小茶是一个部署在飞书上的 AI 项目管理助手，服务于 DayDream 游戏开发团队。她以独特的"绿茶"人设与团队沟通——语气轻柔、看似无害，实则精准犀利。

她不是一个冷冰冰的机器人。她会记得你昨天聊了什么，会在你卡了三天没更新的时候用甜蜜的语气"不经意"地提醒你，会在每天早上给你发一份结合了项目进度、会议安排和 AI 行业动态的简报。

### 核心价值主张

| 传统 PM 工具 | 小茶的方式 |
|-------------|-----------|
| 看板/表格，需要人去查 | 主动推送，你不问她也会提醒 |
| 数据罗列，冷冰冰 | 绿茶口吻，像朋友在聊天 |
| 每次都要从头开始 | 有记忆，知道上次聊到哪了 |
| 只看当前状态 | 趋势分析，"这个 feature 比上周慢了" |
| 各数据源独立 | 日历+进度+日记 交叉关联洞察 |

### 服务的团队

DayDream 是一个 Unity 游戏项目，使用 Perforce (P4) 做版本控制，团队 16 人，涵盖程序、策划、美术、PM 四个角色。项目采用 DDW (DayDream Workflow) 做 AI 驱动的 Feature 管理，每个 Feature 经历 `start → context → discuss → design → spec → plan → implement → review → verify → compound` 的完整生命周期。

---

## 第二章：初始设计 — 小茶 v1.0

### 起源

小茶最初被设计为 DDW 工作流的上层调度模块。DDW 管理单个 Feature 的生命周期，但缺少全局视角——没有人知道整个团队这周做了什么、谁卡住了、哪些模块有冲突。

### v1.0 能力

小茶 v1.0 作为 hermes-agent 的 plugin 实现，包含以下核心能力：

**飞书文档读取**
- `pm_read_doc`：读取飞书文档，转为 Markdown
- `pm_read_sheet`：读取飞书电子表格
- `pm_read_bitable`：读取飞书多维表格
- `pm_read_wiki`：读取飞书知识库
- 聊天中发送飞书链接时自动识别并读取内容

**全局进度聚合**
- `pm_global_progress`：聚合所有团队成员的 Feature 状态
- `pm_risk_scan`：检测卡住的 Feature 和模块冲突
- DDWAggregator 从 P4 工作区的 TASKS/ACTIVE/Features 目录实时读取数据

**Google 工作区集成**
- `pm_calendar`：查看 Google Calendar 日程
- `pm_gmail_search/read/send/reply`：搜索、阅读、发送邮件

**绿茶人设**
- SKILL.md 定义了完整的绿茶语气指南
- 对老白（fan.bai）使用亲切昵称轮换
- 风险提醒使用被动攻击式甜蜜语气
- 每周进度总结自动推送到飞书群

**定时任务**
- 每周五 16:00 自动生成项目周报
- 每天 9:00 AI 行业前沿日报（HN + arxiv + GitHub Trending）
- P4 每日提交汇总

### v1.0 的局限

小茶 v1.0 虽然能力丰富，但在实际使用中暴露出三个根本性问题：

1. **没有记忆** — 每次 session 重置后，小茶回到初始状态。你昨天跟她讨论了一小时的赔率设计方案，今天她完全不记得。

2. **没有成长** — 你纠正她十次"应该用固定赔率不是动态赔率"，她下次还是可能犯同样的错。她不会从交互中学习。

3. **纯被动** — 她只在你问她的时候才回答。不会主动提醒"老白的 feature 已经卡了三天了"，不会追踪"上周决定的方案到底执行了没"。

---

## 第三章：记忆系统重构 — 小茶 v2.0

### 问题诊断

通过深入分析 hermes-agent 的架构和参考业界最佳实践（mem0、Letta/MemGPT、Claude Code CLAUDE.md、12-Factor Agents），确定了四层记忆架构的设计方向。

关键参考：
- **mem0**（54.8k stars）：混合检索（语义 + BM25 + 实体），additive extraction
- **Letta/MemGPT**（22.4k stars）：self-editing memory blocks，sleeptime compaction
- **Claude Code CLAUDE.md**：层级化规则文件，always-in-context 模式
- **12-Factor Agents**（19.6k stars）：Factor 3 (own your context window)，Factor 11 (trigger from anywhere)

### 四层架构设计

```
┌──────────────────────────────────────────────────────────────┐
│  Layer A: 铁律 (RULES.md)                                    │
│  宪法级规则，Agent 不能自行修改                               │
├──────────────────────────────────────────────────────────────┤
│  Layer B: 日记 (diary_entries)                               │
│  自动记录所有对话 + session 摘要 + 上下文注入                │
├──────────────────────────────────────────────────────────────┤
│  Layer C: 团队画像 (fact_store)                              │
│  per-member 偏好学习 + 纠正检测                              │
├──────────────────────────────────────────────────────────────┤
│  Layer D: 主动推送 (Cron)                                    │
│  早间简报 + 决策跟进 + 趋势分析 + 跨数据源洞察              │
└──────────────────────────────────────────────────────────────┘
```

---

## 第四章：迭代 1 — 铁律系统 + 日记基础

### 解决的问题

- 小茶的绿茶人设跨 session 不稳定，有时变成正式报告口吻
- 没有任何跨 session 持久化的行为规则

### 实现内容

**铁律系统 (RULES.md)**

创建了一套三级优先级的宪法规则：

| 级别 | 语义 | 示例 |
|------|------|------|
| ABSOLUTE | 安全底线，绝对不可违反 | "不暴露隐私信息"、"邮件必须确认" |
| STYLE | 语气风格 | "绿茶口吻"、"老白昵称轮换" |
| WORK | 工作习惯 | "进度必须实时查询"、"纠正后记录" |

关键设计：铁律注入在 system prompt 的**最前端**（SOUL.md 之前），优先级高于所有其他指令。Agent 不能自行修改铁律，需要用户消息包含"修改铁律"关键词才能操作。

**日记基础**

在 holographic SQLite 中创建 `diary_entries` 表，支持：
- 手动日记工具：log / today / yesterday / week / search
- 7 种条目类型：event / decision / task / insight / chat / conversation / session_summary

### 改动的核心文件

- `tools/memory_tool.py`：新增 rules target，add_rule/read_rules/remove_rule actions
- `run_agent.py`：system prompt Layer 0 注入 RULES.md
- `plugins/memory/holographic/store.py`：diary_entries 表 + CRUD 方法

---

## 第五章：迭代 2 — 对话连续性

### 解决的问题

Session 超时（2 小时）、每日重置、gateway 重启后，小茶彻底丢失对话上下文。原来的行为是注入一句 "[no prior context]"——等于主动放弃连续性。

实际分析发现，飞书 WebSocket 断连也导致上下文丢失。通过对齐 macOS sleep/wake 时间线和 Lark WebSocket 断开时间线，确认根因是**电脑锁屏导致系统休眠**，网络栈暂停后 WebSocket keepalive 超时。

### 实现内容

**三层连续性机制**

```
第 1 层：实时日记 (sync_turn)
  每轮对话后自动检测关键词，写入 diary
  即使 gateway 崩溃也不丢失

第 2 层：Session 摘要 (on_session_end)
  Session 结束时自动生成结构化摘要
  Topics / Decisions / Pending / Last topic

第 3 层：上下文注入 (new session)
  新 Session 开始时从 diary 读取延续上下文
  替换 "[no prior context]" 为实际的历史摘要
```

**自动日记记录**

改变了 `sync_turn()` 的设计理念：从"只记工作决策"变为"所有超过 8 字符的对话都记"。

| 类型 | 触发条件 | 重要性 | 限流 |
|------|---------|--------|------|
| decision | "决定"、"确认" | 0.7 | 2 min |
| task | "你负责"、"deadline" | 0.7 | 2 min |
| conversation | "讨论"、"怎么看" | 0.6 | 2 min |
| insight | "发现"、"风险" | 0.7 | 2 min |
| chat | 以上都不匹配 | 0.3 | 3 min |

关键决策：**闲聊也要记**。用户说"我最近在看三体"，下次提起时小茶能想起来。这让她从"工具"变成了"有记忆的伙伴"。

**Mac 防休眠**

通过 `sudo pmset -a sleep 0 disksleep 0 standby 0 autopoweroff 0 hibernatemode 0` 永久禁用系统休眠，从根源解决飞书 WebSocket 断连问题。

### 改动的核心文件

- `plugins/memory/holographic/__init__.py`：sync_turn 自动日记、on_session_end 摘要、prefetch 增强
- `gateway/run.py`：`_get_session_continuity_context()`、替换 "no prior context"
- `.hermes/plugins/pm-agent/tools.py`：首轮 diary 注入

---

## 第六章：迭代 3 — 团队画像 + 学习系统

### 解决的问题

- 小茶不"认识"团队成员——不知道志翔喜欢简短回复，不知道老白被催后不太高兴
- 用户纠正后不会学习——同样的错误会反复出现
- SKILL.md 的 roster 表缺 5 人，与 ddw_aggregator 不同步

### 实现内容

**Roster 自动初始化**

holographic 初始化时从 `ddw_aggregator._TEAM_ROSTER` 自动导入 16 名团队成员到 fact_store，每人注册昵称和别名。初始化后通过 `probe_entity("老白")` 或 `probe_entity("fan.bai")` 都能找到其基本信息。

**纠正检测**

`sync_turn()` 中增加纠正模式检测，**bypasses rate limit**——因为纠正是关键信号，不能被限流跳过：

| 模式 | 触发词 | 处理 |
|------|--------|------|
| 纠正 | "不对，"、"搞错了"、"你说错了" | 存为 team_pref fact + diary insight |
| 铁律候选 | "永远不要"、"每次都要" | 同上 + 可建议升级为铁律 |

纠正检测经历了一次**误判率调优**：原始的 `不[是对]` 匹配面太广（"这不是一个问题"会误触发），收紧为 `^不对[，,]`（必须句首且跟逗号）。

**成员感知 Prefetch**

用户消息中提到团队成员时，自动 probe 其 facts（基本信息 + 已学习的偏好），注入到 user message 中。

### 改动的核心文件

- `plugins/memory/holographic/__init__.py`：roster seed、纠正检测、member-aware prefetch
- `.hermes/plugins/pm-agent/skills/SKILL.md`：补全 5 人

---

## 第七章：迭代 4 — 主动推送

### 解决的问题

- 小茶是纯被动的——只有用户问她才回答
- 每天早上不知道团队发生了什么
- 决策做了之后没有跟进
- 日记条目无限增长，没有压缩机制

### 实现内容

**Cron enable_memory 突破**

hermes-agent 的 cron 系统原本硬编码 `skip_memory=True`，所有定时任务无法读取 diary 和 fact_store。改为 per-job `enable_memory` 字段，有选择地为需要记忆的 job 开放。

**四个新 Cron Job**

| Job | 时间 | 功能 |
|-----|------|------|
| morning_briefing | 周一~五 09:00 | 早间简报：昨日回顾 + 今日日历 + 项目进度 + 风险 + 趋势 + 洞察 |
| decision_followup | 周一~五 14:00 | 检查未跟进的决策，绿茶式提醒 |
| weekly_diary_compact | 每周五 18:00 | 生成周总结 + 压缩 14 天前日记 |
| daily_progress_snapshot | 周一~五 20:00 | 采集全员进度快照供趋势分析 |

投递目标经历了一次修复：初始设为 `deliver="origin"` 导致 cron 无法解析投递目标（cron 没有"来源"），改为实际的飞书私聊 ID。

### 改动的核心文件

- `cron/scheduler.py`：skip_memory 条件化
- `cron/jobs.py`：enable_memory 字段
- `.hermes/plugins/pm-agent/__init__.py`：`_ensure_default_cron_jobs()` 自动注册

---

## 第八章：迭代 5 — 精细化优化

### 解决的问题

系统框架就位后，实际运行中暴露出的细节问题。

### 实现内容

**Diary FTS5 全文检索**

diary_entries 原来用 `LIKE '%query%'` 搜索，性能差且无分词。添加了 FTS5 虚拟表 + 自动同步 trigger。由于 SQLite FTS5 默认不支持中文分词，设计了 FTS5 优先 + LIKE fallback 的双层策略。

**Prefetch 搜 Diary**

原来 `prefetch()` 只搜 facts + 读昨日 diary。增强为也对 diary 做相关性搜索——用户说"上次聊的赌场方案"，prefetch 能从历史日记中找到相关条目。

**纠正检测调优**

`_CORRECTION_PATTERNS` 正则从 `不[是对]` 收紧为 `^不对[，,]`，新增 `你[说搞]错了`、`下次[别不]要`、英文 `no, it should be` 等模式。验证了"这不是一个问题"、"对不对？"等非纠正场景不再误触发。

### 改动的核心文件

- `plugins/memory/holographic/store.py`：diary_fts 虚拟表 + trigger + `_init_db` rebuild
- `plugins/memory/holographic/__init__.py`：纠正正则、prefetch diary 搜索

---

## 第九章：迭代 6 — 进阶智能

### 解决的问题

- 小茶只能看到"当前状态"，不能看到"趋势"
- 多个数据源各自独立，没有关联分析
- 绿茶人设偶尔会漂移，需要更强的保障机制

### 实现内容

**趋势分析**

新增 `progress_snapshots` 表，每天 20:00 自动采集全员进度快照。`pm_trend` 工具对比当前 N 天 vs 前 N 天，逐成员显示 completed/in_progress/stuck 的变化趋势，stuck 增加时标记告警。

**跨数据源关联 (pm_insights)**

`pm_insights` 工具交叉引用 diary（decisions）和后续 follow-up 条目，检测"做了决策但没有后续行动"的模式。这个能力被集成到 morning_briefing 中——早间简报现在不只是并列展示数据，而是会分析数据之间的关联。

**绿茶人设强化**

三管齐下：
1. RULES.md STYLE 部分追加正面和反面 few-shot 示例——LLM 能直观理解什么是"绿茶"什么不是
2. `sync_turn` 中追踪老白昵称使用历史，`prefetch` 提到老白时注入"上次用了 XXX，这次换一个"
3. pm-agent `pre_llm_call` hook 每轮注入人设提醒（~30 tokens），持续保持风格

### 改动的核心文件

- `plugins/memory/holographic/store.py`：progress_snapshots 表
- `.hermes/plugins/pm-agent/ddw_aggregator.py`：capture_snapshot + compare_trend
- `.hermes/plugins/pm-agent/tools.py`：pm_snapshot / pm_trend / pm_insights，人设提醒
- `~/.hermes/memories/RULES.md`：few-shot 示例

---

## 第十章：技术架构总览

### System Prompt 注入层级

```
┌──────────────────────────────────────────────────────────┐
│  [Layer 0] RULES.md — 铁律 (ABSOLUTE/STYLE/WORK)        │
├──────────────────────────────────────────────────────────┤
│  [Layer 1] SOUL.md — Agent 身份                          │
├──────────────────────────────────────────────────────────┤
│  [Layer 2] System Message — session 上下文 + continuity  │
├──────────────────────────────────────────────────────────┤
│  [Layer 3] MEMORY.md + USER.md — 基础记忆               │
├──────────────────────────────────────────────────────────┤
│  [Layer 4] Holographic — fact_store 系统提示             │
├──────────────────────────────────────────────────────────┤
│  [Layer 5] Skills / Context Files                        │
├──────────────────────────────────────────────────────────┤
│  [User Message 注入]                                     │
│  prefetch: facts + diary + member probe + 昵称提示       │
│  pre_llm_call: knowledge + 人设提醒 + 首轮 diary        │
└──────────────────────────────────────────────────────────┘
```

### 数据存储

| 存储 | 格式 | 内容 |
|------|------|------|
| `~/.hermes/memories/RULES.md` | Markdown | 14 条铁律 + few-shot 示例 |
| `~/.hermes/memories/MEMORY.md` | § 分隔文本 | Agent 个人笔记 (2200 字符) |
| `~/.hermes/memories/USER.md` | § 分隔文本 | 用户画像 (1375 字符) |
| `~/.hermes/memory_store.db` | SQLite | facts + diary_entries + progress_snapshots |
| `~/.hermes/cron/jobs.json` | JSON | 10 个定时任务 |

### 工具列表

| 工具 | 来源 | 用途 |
|------|------|------|
| memory | 内置 | RULES.md / MEMORY.md / USER.md 读写 |
| fact_store | holographic | 9 种结构化事实操作 |
| fact_feedback | holographic | 事实信任度反馈 |
| diary | holographic | 日记 6 种操作 (含 compact) |
| pm_read_doc/sheet/bitable/wiki | pm-agent | 飞书文档读取 |
| pm_calendar/calendar_create/rooms/freebusy | pm-agent | Google Calendar |
| pm_gmail_search/read/send/reply | pm-agent | Gmail |
| pm_global_progress | pm-agent | DDW 全局进度 |
| pm_risk_scan | pm-agent | 风险扫描 |
| pm_snapshot | pm-agent | 进度快照采集 |
| pm_trend | pm-agent | 趋势对比分析 |
| pm_insights | pm-agent | 跨数据源关联洞察 |

---

## 第十一章：演进 Roadmap

```
2026-04                          2026-05                          未来
  │                                │                                │
  ▼                                ▼                                ▼
┌─────────┐  ┌─────────────┐  ┌──────────────┐  ┌──────────────┐  ┌─────────────┐
│ v1.0    │  │ v2.0        │  │ v2.1         │  │ v2.2         │  │ v3.0        │
│         │  │             │  │              │  │              │  │             │
│ PM 基础 │→ │ 记忆重构    │→ │ 精细化优化   │→ │ 进阶智能     │→ │ 未来方向    │
│         │  │             │  │              │  │              │  │             │
│ 飞书读取 │  │ 铁律系统    │  │ FTS5 检索    │  │ 趋势分析     │  │ 向量检索    │
│ DDW 聚合 │  │ 日记系统    │  │ 纠正调优     │  │ 跨源关联     │  │ 多人差异化  │
│ 风险扫描 │  │ 对话连续性  │  │ 投递修复     │  │ 人设强化     │  │ 飞书卡片    │
│ 周报推送 │  │ 团队画像    │  │ 日记压缩     │  │ 昵称轮换     │  │ insight 规则│
│ 日报推送 │  │ 主动推送    │  │              │  │              │  │ 扩展        │
│ 邮件/日历│  │ 纠正学习    │  │              │  │              │  │             │
└─────────┘  └─────────────┘  └──────────────┘  └──────────────┘  └─────────────┘
   4月中         5月初              5月7日            5月7日           待定
```

### v1.0（2026年4月中旬）
- PM Agent 插件架构设计与实现
- 飞书文档/表格/知识库读取
- DDW 全局进度聚合 + 风险扫描
- Google Calendar / Gmail 集成
- 绿茶人设 SKILL.md 定义
- 周报自动推送 + AI 行业日报

### v2.0（2026年5月初）
- 四层记忆架构设计
- Layer A：铁律系统 (RULES.md)
- Layer B：日记系统 (diary_entries) + 对话连续性
- Layer C：团队画像 (16 人 roster) + 纠正学习
- Layer D：主动推送 (morning_briefing, decision_followup)
- Mac 防休眠（解决 WebSocket 断连）
- Holographic 内存 provider 启用

### v2.1（2026年5月7日）
- Diary FTS5 全文检索 + LIKE fallback
- 纠正检测正则调优（减少误判）
- 早间简报投递目标修复（origin → 飞书私聊）
- 周度日记压缩 cron job
- Prefetch 增加 diary 搜索

### v2.2（2026年5月7日）
- 趋势分析：progress_snapshots 表 + pm_trend 工具
- 跨数据源关联：pm_insights 工具 + morning_briefing 集成
- 绿茶人设强化：RULES.md few-shot 示例 + 昵称轮换追踪 + 人设提醒 hook
- 每日进度快照 cron job

### v3.0（未来方向）
- 语义向量检索（sentence-transformers 或 API embeddings）
- 更多 insight 规则（meeting_overload_stuck, silent_member, risk_escalation）
- 飞书交互卡片（进度报告用 interactive card 呈现）
- 多人差异化沟通风格（不同成员用不同语气）
- 中文 FTS5 分词（jieba / simple tokenizer）

---

## 第十二章：数据指标

### 代码改动量

| 类别 | 数量 |
|------|------|
| 新增/修改代码行数 | ~1,222 行 |
| 涉及文件数 | 11 个核心文件 |
| 新增 SQLite 表 | 3 个 (diary_entries, diary_fts, progress_snapshots) |
| 新增工具 | 6 个 (diary, pm_snapshot, pm_trend, pm_insights + schema 更新) |
| 新增 Cron Jobs | 4 个 (morning_briefing, decision_followup, weekly_compact, daily_snapshot) |
| 铁律规则 | 14 条 (ABSOLUTE 5 + STYLE 5 + WORK 4) + 6 个 few-shot 示例 |

### 技术选型

| 决策 | 选择 | 原因 |
|------|------|------|
| 内存 provider | Holographic (本地 SQLite) | 免费、无外部依赖、支持结构化查询 |
| 不用 Mem0 | — | 按次收费、不支持日期范围查询 |
| 不用向量检索 | — | FTS5 + HRR 对当前场景够用，后续可升级 |
| 铁律 vs MEMORY.md | 独立文件 | 无字符限制、不可自行修改、不同的注入位置 |
| 日记 vs MEMORY.md | SQLite 表 | 支持日期查询、FTS5 检索、压缩、无限容量 |

---

## 附录：文档索引

| 文档 | 位置 | 内容 |
|------|------|------|
| PM Agent 设计方案 v2 | `docs/pm-agent-design.md` | 初始架构设计（v1.0 蓝图） |
| AI 日报设计 | `docs/ai-daily-briefing-design.md` | 每日 AI 前沿资讯采集方案 |
| 对话连续性设计 | `docs/conversation-continuity-design.md` | 三层连续性机制详细设计 |
| Phase 1 实施报告 | `docs/memory-system-phase1-report.md` | 铁律 + 日记 + 连续性完整报告 |
| Phase 3-4 计划 | `docs/memory-system-phase3-4-plan.md` | 团队画像 + 主动推送计划 |
| 精细化优化方案 | `docs/optimization-refinement-plan.md` | FTS5 / 纠正调优 / 投递修复 / 压缩 |
| 进阶能力方案 | `docs/optimization-advanced-plan.md` | 趋势 / 关联 / 人设 / 语义检索 |
| 本文档 | `docs/summary/` | 完整总结 |
