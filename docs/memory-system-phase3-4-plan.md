# 小茶不狗 Phase 3-4 实施方案

## 概述

Phase 1-2 已完成并部署验证：铁律系统、日记系统（含闲聊记录）、对话连续性（session summary + context injection）。

本方案覆盖剩余三个模块，按优先级排序实施：

| 模块 | 内容 | 核心价值 |
|------|------|---------|
| **Phase 3** | 团队画像 + 纠正学习 | 让小茶认识每个人、记住偏好、从纠正中学习 |
| **Phase 3.5** | 周度日记压缩 | 防止 diary_entries 表无限膨胀 |
| **Phase 4** | 主动推送 (Cron) | 早间简报、决策跟进、定时任务可读取记忆 |

---

## 一、Phase 3: 团队画像 + 纠正学习

### 1.1 当前问题

| 问题 | 现状 | 目标 |
|------|------|------|
| 小茶不认识团队成员 | `_TEAM_ROSTER` 只在 ddw_aggregator.py 中，fact_store 不知道 | 初始化时自动 seed 16 人到 fact_store |
| SKILL.md 和 ddw_aggregator 不同步 | SKILL.md 缺 5 人 (LT/CW/XX/ZM/JQ) | 补全 roster 表 |
| 不记得个人偏好 | 没有 per-member 记忆 | 对话中提到成员时自动 probe 其偏好 |
| 纠正后还会犯同样的错 | 纠正没有被持久化 | 自动检测纠正并存为高信任度 fact |

### 1.2 团队 Roster 自动初始化

**文件**：`plugins/memory/holographic/__init__.py`

**逻辑**：在 `initialize()` 末尾调用 `_seed_team_roster()`。

条件：`has_facts(category="team_member")` 为 False 时才执行（只在首次初始化时 seed，后续不重复）。

数据源：动态 import `ddw_aggregator._TEAM_ROSTER`（16 人，包含 nickname、p4_username、role）。

每个成员存储为：
```
content: "老白 (BF) - 程序. P4: fan.bai"
category: "team_member"
tags: "team,程序"
entity aliases: "fan.bai,BF"
entity_type: "person"
```

初始化后效果：
```
fact_store(action='probe', entity='老白')
→ [{content: "老白 (BF) - 程序. P4: fan.bai", category: "team_member", trust: 0.5}]

fact_store(action='probe', entity='fan.bai')
→ 同上 (通过 alias 匹配)
```

### 1.3 团队成员感知 Prefetch

**文件**：`plugins/memory/holographic/__init__.py`

**逻辑**：在 `prefetch()` 末尾，检测用户消息中是否提到了团队成员。如果提到，自动 probe 该成员的 facts（包括基本信息和后续学习到的偏好）。

```
用户："老白的异步PVP进展怎么样"
↓ prefetch 检测到 "老白"
↓ probe_entity("老白") → 返回其基本信息 + 已学习的偏好
↓ 注入到 user message 中
```

成员检测方法：从 `team_member` 类型的 facts 中提取所有名字，逐个在用户消息中查找。

### 1.4 纠正检测 + 自动学习

**文件**：`plugins/memory/holographic/__init__.py`

**检测模式**（两类）：

| 类型 | 触发词 | 处理 |
|------|--------|------|
| **纠正** | 不对、不是、搞错了、别这样、that's wrong | 存为 `team_pref` fact (high trust) + diary insight |
| **铁律候选** | 永远不要、每次都要、一定要、绝对不能 | 存为 `team_pref` fact + diary decision |

**关键设计**：纠正检测**不受 rate limit 限制**。因为用户说 "不对" 是关键信号，必须被捕获，即使 3 分钟内已经记录过日记。

纠正存储格式：
```
content: "[纠正] 不对，应该用固定赔率不是动态赔率"
category: "team_pref"
tags: "correction,learned"
trust_score: 0.5 (默认，但通过 fact_feedback 可提升)
```

后续效果：下次 prefetch 搜索到 "赔率" 相关话题时，纠正记录会被检索到，提醒小茶正确的做法。

### 1.5 fact_store Category 扩展

**文件**：`plugins/memory/holographic/__init__.py`

在 `FACT_STORE_SCHEMA` 的 `category` enum 中追加：
- `team_member`：团队成员基本信息（roster seed）
- `team_pref`：团队成员偏好和纠正记录（自动学习）

### 1.6 SKILL.md Roster 同步

**文件**：`.hermes/plugins/pm-agent/skills/SKILL.md`

从 ddw_aggregator 的 `_TEAM_ROSTER` 补全缺失的 5 人：
- LT (刘田/美术)
- CW (晨伟/美术)
- XX (辛鑫/美术)
- ZM (张敏/程序)
- JQ (佳琪)

---

## 二、Phase 3.5: 周度日记压缩

### 2.1 问题

`sync_turn()` 每 2-3 分钟自动生成一条日记。一个月活跃使用后，`diary_entries` 可能有 3000-5000 条记录，影响查询性能。

### 2.2 方案

**新增 store 方法**：`plugins/memory/holographic/store.py`

```python
diary_compact_old(keep_days=14) -> int
```

删除 `keep_days` 天前的所有日记条目，但保留 `session_summary` 类型（这些是压缩后的精华，永久保留）。返回删除的条目数。

**新增 diary tool action**：`compact`

在 `DIARY_SCHEMA` 中追加 `compact` action，通过 diary 工具调用压缩。参数 `keep_days` 默认 14 天。

**周度压缩 cron job**（Phase 4 创建，逻辑先实现）：

```
每周五 18:00:
1. diary(action='week') 读取本周条目
2. LLM 生成周总结
3. diary(action='log', entry_type='session_summary', importance=0.8)
4. diary(action='compact', keep_days=14)
```

---

## 三、Phase 4: 主动推送 (Cron 驱动)

### 3.1 Cron enable_memory 支持

**问题**：当前 `cron/scheduler.py:1227` 硬编码 `skip_memory=True`，所有 cron job 无法读取 diary 和 fact_store。

**改动**：

| 文件 | 改动 |
|------|------|
| `cron/scheduler.py:1227` | `skip_memory=True` → `skip_memory=not job.get("enable_memory", False)` |
| `cron/jobs.py` | job schema 追加 `"enable_memory": bool` 字段 |

**安全措施**：
- 默认 `enable_memory=False`，现有 cron job 行为不变
- `sync_turn()` 检测 `session_id.startswith("cron_")` 时跳过自动日记，避免 cron 对话污染用户日记
- cron session 的 memory flush 已被跳过（`gateway/run.py:758` 的现有逻辑）

### 3.2 早间简报

**注册方式**：pm-agent `register()` 中自动创建（如果不存在）。

**改动文件**：`.hermes/plugins/pm-agent/__init__.py`

新增 `_ensure_default_cron_jobs()` 函数，注册:

| Job | 时间 | 内容 | 投递 |
|-----|------|------|------|
| `morning_briefing` | 周一~五 09:00 | 昨日 diary + 今日日历 + 项目进度 + 风险 | 飞书群 |
| `decision_followup` | 周一~五 14:00 | 检查 3 天内未跟进的 decision diary | 飞书群 |

Prompt 包含具体的工具调用指令，用绿茶口吻。如果没什么可报的，回复 `[SILENT]`（gateway 不投递空消息）。

### 3.3 sync_turn Cron 保护

**改动文件**：`plugins/memory/holographic/__init__.py`

在 `sync_turn()` 开头增加:
```python
if session_id and session_id.startswith("cron_"):
    return
```

---

## 四、改动文件汇总

| Phase | 文件 | 改动内容 |
|-------|------|----------|
| 3 | `plugins/memory/holographic/__init__.py` | `_seed_team_roster()`, `_detect_member_mentions()`, prefetch 团队感知, sync_turn 纠正检测, FACT_STORE_SCHEMA category 扩展, cron 保护 |
| 3 | `.hermes/plugins/pm-agent/skills/SKILL.md` | Roster 表补全 5 人 |
| 3.5 | `plugins/memory/holographic/store.py` | `diary_compact_old()` 方法 |
| 3.5 | `plugins/memory/holographic/__init__.py` | DIARY_SCHEMA 追加 `compact`, `_handle_diary` 追加处理 |
| 4 | `cron/scheduler.py` | `skip_memory` 条件化 |
| 4 | `cron/jobs.py` | job schema 追加 `enable_memory` |
| 4 | `.hermes/plugins/pm-agent/__init__.py` | `_ensure_default_cron_jobs()` |

---

## 五、验证方式

### Phase 3 验证

```
1. 重启 gateway，首次初始化 holographic
   → fact_store 应有 16 条 team_member 类型 facts

2. fact_store(action='probe', entity='老白')
   → 返回 "老白 (BF) - 程序. P4: fan.bai"

3. 用户说 "不对，应该用固定赔率"
   → fact_store 自动存入 "[纠正] 不对，应该用固定赔率"
   → diary 存入 entry_type='insight' 的条目

4. 用户说 "老白的进度怎么样"
   → prefetch 检测到 "老白"
   → probe 返回老白的基本信息 + 偏好
   → 注入到 user message 中
```

### Phase 3.5 验证

```
1. diary(action='compact', keep_days=14)
   → 删除 14 天前的条目，保留 session_summary
```

### Phase 4 验证

```
1. hermes cron list | grep morning_briefing
   → 确认 cron job 已注册

2. hermes cron trigger morning_briefing
   → 手动触发，验证能读取 diary 和 DDW 数据
   → 验证输出为绿茶口吻的早间简报

3. 创建 decision diary 条目，等 2 天
   → decision_followup job 触发
   → 发送绿茶式跟进提醒
```

---

## 六、风险和注意事项

1. **Roster import 路径**：`_TEAM_ROSTER` 在 `.hermes/plugins/pm-agent/ddw_aggregator.py` 中，不在标准 Python path 上。需要动态 `sys.path.insert` 加载。如果 pm-agent 插件不存在，静默跳过。

2. **纠正误判**：中文 "不是" 在很多非纠正场景下也会出现（"这不是一个问题"）。当前用 `不[是对]` 匹配，可能会有 false positive。影响可控——多存几条无害 fact 比漏掉纠正好。后续可通过 `fact_feedback(action='unhelpful')` 降低误判 fact 的信任度。

3. **Cron enable_memory 风险**：原注释说 "cron system prompts would corrupt user representations"。通过 `sync_turn` 跳过 cron session + cron session 已有 `cron_` prefix 隔离来规避。memory flush 也已经跳过 cron session。

4. **morning_briefing 投递目标**：方案中用 `"deliver": "origin"`，即投递到触发 cron 的来源。如果是 gateway 自动触发，可能需要改为特定飞书群 ID。部署时需要确认实际的 `deliver` 目标。
