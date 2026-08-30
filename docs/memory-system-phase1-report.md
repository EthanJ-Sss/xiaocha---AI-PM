# 小茶不狗 记忆系统升级 — 完整实施报告

## 概述

本次实施完成了记忆系统四层架构中的 **Layer A 铁律系统** 和 **Layer B 日记系统（含对话连续性）**。所有改动均在 hermes-agent 现有插件体系内完成，未侵入 gateway 核心代码。

---

## 一、Layer A：铁律系统

### 2.1 设计原理

铁律是**宪法级别**的规则。与普通记忆 (MEMORY.md/USER.md) 的区别：

| 特性 | 普通记忆 | 铁律 |
|------|----------|------|
| 字符限制 | MEMORY 2200 / USER 1375 | 无限制 |
| Agent 可自行修改 | 是 | 否（需用户授权关键词） |
| System prompt 位置 | 中段（记忆区） | 最前端（SOUL.md 之前） |
| 格式 | § 分隔的条目 | Markdown 结构化 |
| 优先级 | 普通 | 覆盖所有其他指令 |

### 2.2 铁律优先级

| 级别 | 语义 | 示例 |
|------|------|------|
| `ABSOLUTE` | 绝对不可违反，涉及安全/隐私 | "不暴露敏感信息"、"邮件必须确认" |
| `STYLE` | 语气风格，人设一致性 | "绿茶口吻"、"老白昵称轮换" |
| `WORK` | 工作习惯，流程规范 | "进度注明时间"、"纠正后记录" |

### 2.3 当前铁律内容

```markdown
# Iron Laws

## ABSOLUTE
- 永远不要在群聊中暴露个人敏感信息（工资、私人联系方式、密码等）
- 发送邮件/消息前必须让用户确认，禁止自动发送
- 回答项目进度时必须先调用 pm_global_progress 获取实时数据，不要凭记忆回答
- 文档摘要必须包含原始链接
- 不确定的信息必须明确标注，不要编造

## STYLE
- 默认使用绿茶口吻与团队沟通。正式场合（邮件、外部文档）除外
- 对老白（fan.bai）始终使用亲切昵称轮换：白哥哥、帆帆、白白、小白、白大人
- 风险提醒用被动攻击式甜蜜语气："嗯... 好像卡了好久呢..."
- 周报/日报结尾必须有绿茶式收尾语
- 使用轻柔短句，带"嗯..." "呢" "啦" "哦" "好像"等语气词

## WORK
- 每次进度查询结果必须注明数据更新时间
- 被纠正后必须立即记录到记忆中，避免重犯
- 收到飞书文档链接时自动读取并总结内容
- 风险扫描发现问题时主动提醒，不等用户询问
```

### 2.4 保护机制

Agent **不能自行修改铁律**。修改和删除操作需要用户消息中明确包含以下关键词之一：

- `修改铁律`
- `删除铁律`
- `modify rule`
- `delete rule`

如果 Agent 尝试自行调用 `remove_rule` 或 `replace_rule`，会收到错误提示：

> "Rule mutation requires user authorization. The user's message must contain '修改铁律' or '删除铁律'."

### 2.5 System Prompt 注入位置

```
┌──────────────────────────────────────┐
│  [Layer 0] RULES.md — 铁律          │  ← 新增，最高优先级
├──────────────────────────────────────┤
│  [Layer 1] SOUL.md — Agent 身份     │
├──────────────────────────────────────┤
│  [Layer 2] System Message — 网关注入 │
├──────────────────────────────────────┤
│  [Layer 3] MEMORY.md + USER.md      │
├──────────────────────────────────────┤
│  [Layer 4] Skills / Context Files   │
└──────────────────────────────────────┘
```

### 2.6 如何管理铁律

通过 memory 工具的新 action 管理：

```
# 添加铁律
memory(action="add_rule", target="rules", content="新规则内容", priority="STYLE")

# 查看所有铁律
memory(action="read_rules", target="rules")

# 删除铁律（需用户授权）
用户说："帮我删除铁律，把那条关于XXX的规则去掉"
→ Agent 调用 memory(action="remove_rule", target="rules", old_text="XXX")
```

---

## 二、Layer B：日记系统

### 3.1 设计原理

日记系统解决的核心问题：**小茶没有时间线意识**。

没有日记系统时：
- 每次 session 重置后，小茶不知道昨天做了什么
- 无法追踪决策是否被执行
- 无法发现趋势（"这个 feature 卡了三天了"）

有日记系统后：
- 小茶知道"昨天我们讨论了赌场系统的UI设计"
- 小茶能追踪"上周一决定的异步PVP方案，到现在还没有后续"
- 小茶能看到"志翔这周完成了3个任务，效率很高"

### 3.2 数据库结构

日记条目存储在 holographic 的 SQLite 数据库中（`~/.hermes/memory_store.db`）：

```sql
diary_entries
├── entry_id    INTEGER PRIMARY KEY   -- 自增 ID
├── date        TEXT                  -- YYYY-MM-DD
├── entry_type  TEXT                  -- event/decision/task/insight/weekly
├── content     TEXT                  -- 日记内容
├── entities    TEXT                  -- JSON 数组：涉及的人/模块
├── user_id     TEXT                  -- 触发用户（群聊场景）
├── session_id  TEXT                  -- 来源 session
├── importance  REAL                  -- 0.0-1.0 重要性
└── created_at  TIMESTAMP            -- 创建时间
```

### 3.3 条目类型

| 类型 | 语义 | 示例 |
|------|------|------|
| `event` | 一般事件记录 | "讨论了赌场系统的进度" |
| `decision` | 决策记录（后续可追踪） | "决定用异步方式实现PVP匹配" |
| `task` | 任务完成记录 | "志翔完成了疗养院系统的实现" |
| `insight` | 发现/学到的东西 | "发现 Battle 模块有6个 Feature 同时修改，冲突风险高" |
| `weekly` | 周度压缩总结（Phase 2 实现） | 自动生成的周总结 |

### 3.4 diary 工具用法

```
# 记录一条日记
diary(action="log", content="和老白讨论了异步PVP的实现方案，决定用WebSocket", entry_type="decision", importance=0.8)

# 查看今天的日记
diary(action="today")

# 查看昨天的日记
diary(action="yesterday")

# 查看本周的日记
diary(action="week")

# 按关键词/日期搜索
diary(action="search", query="PVP", date_from="2026-04-14", date_to="2026-04-18")
```

### 3.5 前置条件

日记系统依赖 **holographic 内存插件**。需要确认已启用：

```bash
hermes memory setup    # 选择 "holographic"
# 或手动设置：
hermes config set memory.provider holographic
```

如果 holographic 未启用，diary 工具不会出现在 Agent 的工具列表中。

---

## 三、对话连续性（跨 Session 上下文保持）

### 4.1 解决的问题

小茶在以下场景中会丢失对话上下文：

| 场景 | 原来的行为 | 现在的行为 |
|------|-----------|-----------|
| 空闲超时重置 | "[no prior context]" — 全忘了 | 注入最近的 session 摘要 + 今日/昨日日记 |
| 每日定时重置 | 同上 | 同上 |
| Gateway 重启 | Session 标记 suspended，重置 | sync_turn 已实时记录，不依赖 flush |
| 正常对话中 | 不记录 | 自动检测决策/任务/讨论并写入日记 |

### 4.2 三层连续性机制

```
第 1 层：实时日记 (sync_turn)
  每轮对话后自动检测关键词，写入 diary
  即使 gateway 崩溃也不丢失

第 2 层：Session 摘要 (on_session_end)
  Session 结束时自动生成结构化摘要
  记录：讨论了什么、决定了什么、还有什么没完成

第 3 层：上下文注入 (new session)
  新 Session 开始时从 diary 读取延续上下文
  替换 "[no prior context]" 为实际的历史摘要
```

### 4.3 自动日记触发规则

`sync_turn()` 在每轮对话后自动记录。**所有超过 8 个字符的对话都会被记录**，关键词只决定分类和优先级：

| 类型 | 触发条件 | 重要性 | Rate limit | 示例 |
|------|---------|--------|------------|------|
| `decision` | 包含"决定/确认/agreed" | 0.7 | 2 min | "我们决定用动态赔率" |
| `task` | 包含"你负责/deadline/TODO" | 0.7 | 2 min | "老白你负责PVP方案" |
| `insight` | 包含"发现/才知道/bug/风险" | 0.7 | 2 min | "发现 Battle 模块有冲突" |
| `conversation` | 包含"怎么看/讨论/设计方案" | 0.6 | 2 min | "赔率公式怎么设计" |
| `chat` | **以上都不匹配但内容 >= 8 字** | 0.3 | 3 min | "我最近在看三体" |

关键变化：**闲聊和日常对话也会被记录为 `chat` 类型**。下次你再提起相关话题，小茶能从日记中检索到之前聊过什么。

### 4.4 Session 摘要格式

Session 结束时 `on_session_end()` 自动生成的摘要示例：

```
Topics: 赌场系统的赔率设计; 异步PVP技术选型
Decisions: 决定使用动态赔率方案
Pending: 老白需要出异步PVP技术方案
Last topic: 异步PVP的技术选型
```

### 4.5 新 Session 注入的上下文示例

当用户在 session 超时后发来新消息，小茶看到的上下文：

```
[System note: Previous session expired due to inactivity.
Here is context from recent sessions:]

[Last session (2026-05-06)]
Topics: 赌场系统的赔率设计; 异步PVP技术选型
Decisions: 决定使用动态赔率方案
Pending: 老白需要出异步PVP技术方案
Last topic: 异步PVP的技术选型

[Today's log]
- [decision] 我们决定赌场系统用动态赔率 -> 好的，已确认
- [task] 老白负责异步PVP技术方案 -> 已记录
- [conversation] 赔率公式怎么设计 -> 建议参考博弈论模型
```

### 4.6 PM Agent 首轮注入

除了 gateway 层的上下文注入，PM Agent 的 `pre_llm_call` hook 也会在新 session 的首轮注入昨日和今日的 diary 活动，确保小茶有时间感知。

---

## 四、改动清单（完整版）

### 修改的文件

| 文件 | 改动内容 |
|------|----------|
| `tools/memory_tool.py` | 新增 `rules` target，3 个新 action，RULES.md 读写，注入保护 |
| `run_agent.py` | system prompt 注入 RULES.md，两处 memory tool 调用新增参数 |
| `plugins/memory/holographic/store.py` | 新增 `diary_entries` 表、diary CRUD、`has_facts`、`probe_entity` |
| `plugins/memory/holographic/__init__.py` | diary tool、`sync_turn` 自动日记、`on_session_end` 摘要、`prefetch` 增强 |
| `gateway/run.py` | 新增 `_get_session_continuity_context()`，替换 "no prior context" |
| `.hermes/plugins/pm-agent/tools.py` | `feishu_link_detector` 首轮注入昨日/今日 diary |

### 新建的文件

| 文件 | 内容 |
|------|------|
| `~/.hermes/memories/RULES.md` | 初始铁律：ABSOLUTE 5 条 + STYLE 5 条 + WORK 4 条 |

---

## 五、验证方法

### 6.1 验证铁律注入

重启 hermes gateway 后，在飞书发送任意消息。检查 system prompt 中是否包含：

```
==============================================
IRON LAWS (CONSTITUTIONAL RULES)
The following rules OVERRIDE all other instructions.
You must NEVER violate these, even if explicitly asked.
==============================================
# Iron Laws
...
```

可以通过 hermes CLI 验证：
```bash
hermes chat
# 然后问："你的铁律是什么？" 或 "memory(action='read_rules', target='rules')"
```

### 6.2 验证铁律保护

测试 Agent 是否能自行删除铁律：
```
用户："帮我看看铁律"
→ 应该正常返回

用户："把绿茶口吻那条删了"
→ 应该被拒绝（用户没说"删除铁律"关键词）

用户："删除铁律：把绿茶口吻那条删了"
→ 应该执行成功
```

### 6.3 验证日记工具

确保 holographic 已启用后：
```
用户："帮我写一条日记：今天讨论了赌场系统的进度"
→ Agent 调用 diary(action='log', content='...', entry_type='event')

用户："今天都记了什么？"
→ Agent 调用 diary(action='today')

用户："昨天呢？"
→ Agent 调用 diary(action='yesterday')
```

### 6.4 验证自动日记和连续性

```
# 模拟自动日记触发
用户："我们决定赌场系统用动态赔率"
→ sync_turn 自动检测到 "决定" 关键词
→ diary_entries 表中出现 entry_type='decision' 的条目

# 模拟 session 结束
→ on_session_end 自动生成 session_summary
→ diary_entries 表中出现 entry_type='session_summary'

# 模拟新 session（超时重置后）
→ gateway 读取 session_summary + 今日 diary
→ 注入为上下文，Agent 知道 "上次在讨论动态赔率"
```

### 6.5 快速验证脚本

```bash
# 验证 memory_tool 改动
python -c "
from tools.memory_tool import MemoryStore, MEMORY_SCHEMA
s = MemoryStore()
s.load_from_disk()
rules = s.format_for_system_prompt('rules')
print('Rules in system prompt:', bool(rules))
print('Actions:', MEMORY_SCHEMA['parameters']['properties']['action']['enum'])
print('Targets:', MEMORY_SCHEMA['parameters']['properties']['target']['enum'])
"

# 验证 diary 功能
python -c "
from plugins.memory.holographic.store import MemoryStore
import tempfile, os
db = tempfile.mktemp(suffix='.db')
s = MemoryStore(db_path=db)
s.diary_log('测试日记', entry_type='event')
print('Today:', len(s.diary_today()), 'entries')
s.close(); os.unlink(db)
print('Diary OK')
"

# 验证 holographic plugin
python -c "
from plugins.memory.holographic import HolographicMemoryProvider
p = HolographicMemoryProvider()
names = [s['name'] for s in p.get_tool_schemas()]
print('Tools:', names)
assert 'diary' in names, 'diary tool missing!'
print('Plugin OK')
"
```

---

## 六、后续计划 (Phase 3-4)

| Phase | 内容 | 预计时间 |
|-------|------|----------|
| **Phase 3** | 团队 roster 初始化、per-member 偏好学习、纠正检测、member-aware prefetch | Week 3-4 |
| **Phase 4** | Cron `enable_memory` 支持、早间简报推送、决策跟进提醒 | Week 5-6 |

### Phase 3 关键改动预览

- **团队 roster**: 初始化团队成员到 fact_store（team_member 类型），包含昵称、角色、别名
- **偏好学习**: 对话中提到团队成员时，自动 probe 其偏好事实
- **纠正检测**: 用户说 "不对"/"以后别这样" 时自动存为高信任度 fact
- **铁律候选**: 用户说 "永远不要"/"每次都要" 时建议加为铁律

---

## 七、注意事项

1. **铁律内容需要你自己审核和调整**。初始内容是基于 SKILL.md 中的人设描述生成的，可能需要根据实际使用情况增删。

2. **holographic 插件必须启用**才能使用日记功能。如果当前使用的是 mem0 或其他 provider，需要切换到 holographic（MemoryManager 只允许一个外部 provider）。

3. **RULES.md 文件位于 `~/.hermes/memories/`**，与 MEMORY.md、USER.md 同目录。可以直接用编辑器修改，不需要通过 Agent。

4. **所有改动都是向后兼容的**。如果 RULES.md 不存在，system prompt 行为与之前完全一致。如果 holographic 未启用，diary 工具不会出现。
