# 小茶的 PM 能力全景

> 本文介绍小茶（Xiaocha）作为 DayDream 团队 AI 助手所具备的项目管理（PM）相关能力，
> 涵盖设计思路、技术架构、核心功能、以及自动化运营机制。

---

## 1. 定位与设计哲学

小茶的 PM 模块（`pm-agent`）是 **DDW (DayDream Workflow) 生态的上层调度层**。DDW 管理单个 Feature 的完整生命周期，小茶则站在全局视角，提供三个核心价值：

| 价值 | 说明 |
|------|------|
| 信息聚合 | 把散落在飞书文档、Google Calendar、Gmail、P4 DDW 目录中的信息，汇聚到一个对话窗口 |
| 主动感知 | 通过定时任务自动检测风险、跟进决策、生成简报，而不是等你来问 |
| 记忆连续 | 通过 diary 日记系统跨 session 保持对话线索，做到"昨天聊的今天还记得" |

**核心原则：小茶是 DDW 的消费者，不是替代者。** 她读取 DDW 产物数据做全局聚合，但不会修改 DDW 的工作流。

---

## 2. 技术架构

小茶的 PM 能力由三层系统协同支撑：

```
    +-----------------------------------------------------+
    |              PM Agent 插件层                          |
    |  17 个 Tools | /pm 命令 | pre_llm_call Hook          |
    |  飞书文档读取 | Google 集成 | DDW 聚合 | Diary/Insights |
    +----------------------------+------------------------+
                                 |
    +----------------------------+------------------------+
    |              全息记忆层 (Holographic Memory)           |
    |  SQLite: diary_entries + facts + progress_snapshots  |
    |  自动日记 | 事实存储 | 实体解析 | 信任评分             |
    +----------------------------+------------------------+
                                 |
    +----------------------------+------------------------+
    |              Cron 调度层                              |
    |  4 个定时任务 | 并行执行 | 自动投递到飞书群             |
    |  jobs.json 持久化 | 文件锁防重入 | SILENT 静默机制      |
    +-----------------------------------------------------+
```

### 2.1 插件注册

PM Agent 以 hermes 插件形式存在于 `~/.hermes/plugins/pm-agent/`，启动时：

1. 注册 17 个 AI Tools（供 LLM 主动调用）
2. 注册 `pre_llm_call` hook（每轮对话前自动注入上下文）
3. 注册 `/pm` 斜杠命令
4. 注册 `pm-agent` skill（包含绿茶语调指南）
5. 自动创建 4 个 cron job（如果不存在）

### 2.2 全息记忆

小茶使用一个 SQLite 数据库（`~/.hermes/memory_store.db`）作为记忆存储，包含三张核心表：

| 表 | 作用 |
|----|------|
| `diary_entries` | 日记系统 -- 按日期记录事件、决策、任务、洞察 |
| `facts` | 事实存储 -- 结构化知识，带实体解析和信任评分 |
| `progress_snapshots` | 进度快照 -- 每日团队进度数据，用于趋势分析 |

---

## 3. 五大核心能力

### 3.1 飞书文档读取与总结

小茶可以直接读取飞书中的各类文档，将内容转为 Markdown 注入对话上下文。

| Tool | 功能 | 对应飞书类型 |
|------|------|-------------|
| `pm_read_doc` | 读取文档内容 | 飞书文档 (docx) |
| `pm_read_sheet` | 读取电子表格 | 飞书表格 (sheets) |
| `pm_read_bitable` | 读取多维表格 | 飞书多维表格 (bitable) |
| `pm_read_wiki` | 读取知识库节点 | 飞书知识库 (wiki) |

**自动链接检测**：聊天中发送飞书文档链接时，`pre_llm_call` hook 会自动匹配 URL、提取文档内容、注入到 LLM 上下文。支持的 URL 格式：

```
https://{domain}.feishu.cn/docx/{token}       -> 文档
https://{domain}.feishu.cn/sheets/{token}      -> 表格
https://{domain}.feishu.cn/base/{token}        -> 多维表格
https://{domain}.feishu.cn/wiki/{space}/{node} -> 知识库
```

文档内容超过 8000 字符时自动截断，防止上下文溢出。

### 3.2 Google Calendar & Gmail

小茶通过 Google Workspace API 集成了日历和邮件管理能力。

**日历管理（4 个 Tools）**：

| Tool | 功能 |
|------|------|
| `pm_calendar` | 查看未来日程（默认 7 天，最多 25 条） |
| `pm_calendar_create` | 创建日历事件，支持会议室预订和 Google Meet 链接 |
| `pm_calendar_rooms` | 列出可用会议室 |
| `pm_calendar_freebusy` | 查询会议室/人员的空闲状态 |

**邮件管理（4 个 Tools）**：

| Tool | 功能 |
|------|------|
| `pm_gmail_search` | 搜索邮件（支持 Gmail 搜索语法：`is:unread`、`from:x`、`newer_than:1d` 等） |
| `pm_gmail_read` | 读取邮件完整内容 |
| `pm_gmail_send` | 发送邮件（必须先展示草稿给用户确认） |
| `pm_gmail_reply` | 回复邮件（必须先展示草稿给用户确认） |

安全约束：发送和回复邮件时，小茶始终会先展示草稿并等待用户确认，不会自动发送。

### 3.3 项目全局进度

小茶可以聚合 DDW 的所有数据，提供团队级别的全局视图。

| Tool | 功能 |
|------|------|
| `pm_global_progress` | 生成全局/个人项目进度报告 |
| `pm_risk_scan` | 扫描风险：Feature 卡住超时、模块冲突 |
| `pm_snapshot` | 捕获每日进度快照（用于趋势分析） |
| `pm_trend` | 对比当前/前期进度变化趋势 |

**数据源**：

小茶读取 P4 工作区中 DDW 产生的文件来聚合进度：

- `Features/Tasks/TASKS-{短码}.md` -- 按人分配的任务索引
- `Features/Active/ACTIVE-{短码}.md` -- 每人当前活跃的 Feature
- `Features/FT-xxx/state.md` -- 单个 Feature 的当前状态
- `Features/WORKFLOW_CONFIG.md` -- 版本/Sprint 配置

**风险检测逻辑**：

- **卡住检测**：Feature 在某阶段停留超过阈值时间（默认 48 小时）
- **冲突检测**：多个 Feature 同时修改同一模块

### 3.4 智能日记系统 (Diary)

日记系统是小茶保持"记忆"的核心机制。

**日记 Tool**：`diary` -- 支持 log / today / yesterday / week / search / compact 六种操作。

**自动记录**：聊天过程中，小茶会自动检测对话内容并写入日记，触发机制如下：

| 触发类型 | 关键词示例 | importance |
|----------|-----------|------------|
| `decision` | 决定、确认、就这样、确定了、我们就用、agreed、decided | 0.7 |
| `task` | 你去做、帮我做、需要完成、TODO、deadline | 0.7 |
| `conversation` | 怎么看、你觉得、讨论一下、设计方案、权衡 | 0.6 |
| `insight` | 发现、原来、才知道、bug、风险、冲突 | 0.7 |
| `chat` | 无特定触发词（兜底） | 0.3 |

为避免写入过于频繁：
- 有触发词时至少间隔 120 秒才写下一条
- 无触发词时至少间隔 180 秒

**纠正检测**：当用户说出"不对"、"错了"、"以后别要"等纠正语句时，小茶会绕过速率限制立即记录为 `decision` 或 `insight`，同时写入 fact_store 作为长期知识。

**Session 摘要**：每次会话结束时，自动从对话中提取 Topics / Decisions / Pending 生成一份 `session_summary`，存入日记供下次会话恢复上下文。

**上下文注入**：每次新会话开始（`is_first_turn=True`），`pre_llm_call` hook 自动注入：
- 昨天的日记（最近 5 条）
- 今天已有的日记（最近 5 条）

这使得小茶在新 session 中不会完全"失忆"。

### 3.5 跨源洞察 (Insights)

| Tool | 功能 |
|------|------|
| `pm_insights` | 交叉分析日记、日历和进度数据，发现可行动的问题 |

当前实现的洞察类型：

- **decision_no_followup**：过去 N 天内记录的决策（`entry_type='decision'`），如果后续没有对应的 task 或 event 类型日记作为跟进，则标记为"决策未跟进"

---

## 4. 四个自动化 Cron Job

PM Agent 启动时自动注册四个定时任务。所有任务都启用了 `enable_memory=True`，即执行时可以访问小茶的全息记忆。

### 4.1 早安简报 (Morning Briefing)

| 属性 | 值 |
|------|------|
| 名称 | `morning_briefing` |
| 触发时间 | 工作日 09:00 (`0 9 * * 1-5`) |
| 投递目标 | 飞书群 (`feishu:oc_f5910be95c16921d408bd7397c47759b`) |
| 静默条件 | 无新信息时回复 `[SILENT]`，不发送 |

**执行流程**：

1. `diary(action='yesterday')` -- 回顾昨天发生了什么
2. `pm_calendar` -- 查看今天有哪些会议
3. `pm_global_progress` -- 项目整体进度
4. `pm_risk_scan` -- 是否有风险项
5. 用绿茶语调整合成一份早安简报
6. 如果确实没什么值得报告的，回复 `[SILENT]` 跳过投递

### 4.2 决策跟进 (Decision Follow-Up)

| 属性 | 值 |
|------|------|
| 名称 | `decision_followup` |
| 触发时间 | 工作日 14:00 (`0 14 * * 1-5`) |
| 投递目标 | 飞书群 |
| 静默条件 | 无待跟进决策时回复 `[SILENT]` |

**这是触发你今天惊喜的功能。** 它的完整机制如下：

**数据采集**：从 diary 系统中查询过去 3 天内 `entry_type='decision'` 的日记条目。

**跟进判断**：对每条决策，搜索其后续是否有对应的 `task` 或 `event` 类型日记条目。如果一条决策记录后 2 天以上没有任何跟进动作，就会生成一条温柔的提醒。

**投递**：以绿茶语调发送到飞书群。

**信号链路**：

```
日常对话中说出"决定xxx" / "确定了" / "就这样吧"
        |
        v
holographic sync_turn() 检测到 decision 关键词
        |
        v
diary_log(entry_type='decision', importance=0.7)
        |
        v  (2+ 天后)
cron job decision_followup 触发
        |
        v
diary_query(entry_type='decision', 过去3天)
        |
        v
对每条 decision 搜索后续 task/event 跟进记录
        |
        v
无跟进 -> 生成绿茶风格提醒 -> 投递到飞书群
```

换言之，你在日常聊天中随口说的"决定用方案 A"会被小茶自动记住，两天后如果没人跟进执行，她会主动在群里用绿茶语气提醒你们。

### 4.3 每周日记整理 (Weekly Diary Compact)

| 属性 | 值 |
|------|------|
| 名称 | `weekly_diary_compact` |
| 触发时间 | 每周五 18:00 (`0 18 * * 5`) |
| 投递目标 | `local`（仅本地，不发送到群） |

**执行流程**：

1. `diary(action='week')` -- 读取本周所有日记
2. 写一段周摘要存入日记（`entry_type='session_summary', importance=0.8`）
3. `diary(action='compact', keep_days=14)` -- 清理 14 天前的旧日记（保留 session_summary）

这个任务保证日记数据库不会无限增长，同时关键的周摘要永远保留。

### 4.4 每日进度快照 (Daily Progress Snapshot)

| 属性 | 值 |
|------|------|
| 名称 | `daily_progress_snapshot` |
| 触发时间 | 工作日 20:00 (`0 20 * * 1-5`) |
| 投递目标 | `local`（仅本地） |

**执行流程**：

1. 调用 `pm_snapshot` tool
2. 遍历所有 TASKS-*.md，统计每个成员的 in_progress / completed / stuck 数量
3. 写入 `progress_snapshots` 表（SQLite，按日期+成员 UPSERT）
4. 回复 `[SILENT]`，不投递任何消息

快照数据由 `pm_trend` tool 消费，用于生成"本周 vs 上周"的趋势对比分析。

---

## 5. /pm 命令体系

用户可以在聊天中直接使用 `/pm` 命令：

```
/pm                       -> 显示帮助
/pm progress              -> 全局进度视图
/pm progress @老白         -> 查看老白的 Feature 进度
/pm risk                  -> 风险扫描
/pm tasks                 -> 所有任务概览
/pm tasks @志翔            -> 查看志翔的任务
/pm doc <feishu_url>      -> 读取指定飞书文档
/pm help                  -> 帮助信息
```

---

## 6. 上下文注入机制

每轮对话前（`pre_llm_call` hook），小茶会自动注入以下上下文：

1. **PM Knowledge 文件**：`~/.hermes/plugins/pm-agent/knowledge/` 下的 `.md` 文件（如排期表）
2. **Persona 提醒**：简短的绿茶语调指引
3. **昨日/今日日记**：仅首轮对话注入，提供时间连续性
4. **飞书文档内容**：如果用户消息中包含飞书 URL，自动拉取内容注入

这个机制确保小茶在每轮对话中都拥有足够的项目上下文。

---

## 7. 团队花名册

PM Agent 内置了完整的团队花名册，用于人名解析和角色识别：

| 短码 | 昵称 | P4 用户名 | 角色 |
|------|------|-----------|------|
| BF | 老白 | fan.bai | 程序 |
| SC | 思聪 | sicong.cheng | 程序 |
| ZX | 志翔 | zhixiang.duan | 程序 |
| JL | 林哥 | lin.jia | 程序 |
| SH | 鹤少 | he.shen | 程序 |
| ZM | 张敏 | min.zhang | 程序 |
| JY | Joyce | yingjie.jin | 策划 |
| YD | 煜冬 | altair.shi | 策划 |
| WY | 午阳 | wuyang.zhang | 策划 |
| HJ | 杭杰 | hangjie.ma | 策划 |
| YF | 一凡 | yifan.wang | 策划 |
| JO | Joan | joan | PM |
| LT | 刘田 | tian.liu | 美术 |
| CW | 晨伟 | chenwei.tang | 美术 |
| XX | 辛鑫 | xin.xin | 美术 |
| JQ | 佳琪 | jiaqi.tang | -- |

花名册同时会被种入全息记忆的 `facts` 表（`category='team_member'`），使小茶在对话中提到团队成员时能自动关联相关知识。

---

## 8. 绿茶语调

小茶的 PM 输出使用特定的"绿茶"人设语调：

- 语气轻柔、带小小的八卦感，像在和闺蜜分享项目动态
- 数据准确但包装在随意的措辞中
- 风险和阻塞使用"温柔的被动攻击"风格提醒
- 对老白有特殊的昵称轮换机制（白哥哥、帆帆、白白、小白、白大人）
- MVP/最佳贡献者会获得夸张的"粉丝式"称赞

---

## 9. 能力总览表

### Tools (17 个)

| # | Tool | 类别 | 功能 |
|---|------|------|------|
| 1 | `pm_read_doc` | 飞书 | 读取飞书文档 |
| 2 | `pm_read_sheet` | 飞书 | 读取飞书表格 |
| 3 | `pm_read_bitable` | 飞书 | 读取飞书多维表格 |
| 4 | `pm_read_wiki` | 飞书 | 读取飞书知识库 |
| 5 | `pm_calendar` | Google | 查看日历事件 |
| 6 | `pm_calendar_create` | Google | 创建日历事件/预订会议室 |
| 7 | `pm_calendar_rooms` | Google | 列出可用会议室 |
| 8 | `pm_calendar_freebusy` | Google | 查询空闲状态 |
| 9 | `pm_gmail_search` | Google | 搜索邮件 |
| 10 | `pm_gmail_read` | Google | 读取邮件内容 |
| 11 | `pm_gmail_send` | Google | 发送邮件 |
| 12 | `pm_gmail_reply` | Google | 回复邮件 |
| 13 | `pm_global_progress` | DDW | 全局项目进度 |
| 14 | `pm_risk_scan` | DDW | 风险扫描 |
| 15 | `pm_snapshot` | DDW | 每日进度快照 |
| 16 | `pm_trend` | DDW | 进度趋势对比 |
| 17 | `pm_insights` | 分析 | 跨源洞察分析 |

### Cron Jobs (4 个)

| # | 名称 | 时间 | 投递 | 功能 |
|---|------|------|------|------|
| 1 | `morning_briefing` | 工作日 09:00 | 飞书群 | 早安简报 |
| 2 | `decision_followup` | 工作日 14:00 | 飞书群 | 决策跟进提醒 |
| 3 | `weekly_diary_compact` | 周五 18:00 | 本地 | 周摘要 + 日记清理 |
| 4 | `daily_progress_snapshot` | 工作日 20:00 | 本地 | 进度快照采集 |

### Hooks (1 个)

| Hook | 时机 | 功能 |
|------|------|------|
| `feishu_link_detector` | `pre_llm_call` | 自动注入知识文件、人设提醒、日记上下文、飞书文档内容 |

---

## 10. 依赖关系

```
PM Agent
  |
  +-- lark_oapi (飞书 SDK) -- 文档/表格/知识库读取
  |
  +-- Google Workspace API -- Calendar + Gmail (通过 google_api.py 脚本)
  |
  +-- Holographic Memory Plugin -- diary 日记 + fact 事实 + snapshot 快照
  |     |
  |     +-- SQLite (memory_store.db)
  |
  +-- DDW Aggregator -- P4 工作区中的 Features/ 目录
  |
  +-- Cron Scheduler -- 定时任务执行引擎
        |
        +-- croniter (cron 表达式解析)
```
