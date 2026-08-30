# PM Agent 设计方案 v2

## 1. 概述

### 1.1 定位

PM Agent 是 **DDW (DayDream Workflow) 生态的上层调度模块**。DDW 管理单个 Feature 的完整生命周期（spec → plan → implement → verify → compound），PM Agent 站在全局视角，负责：

- 读取和总结飞书文档/表格/知识库
- 聚合所有人的 Feature 状态，生成全局进度视图
- 识别跨人依赖与风险，协调沟通
- 每周自动生成进度总结

**核心原则：PM Agent 是 DDW 的消费者，不是替代者。**

### 1.2 设计原则

| 原则 | 说明 |
|------|------|
| DDW-first | 复用 DDW 已有的 `ddw-feishu` 命令体系，不重新实现任务/文档 CRUD |
| Plugin-first | 以 hermes plugin 形式接入，不侵入 gateway 核心代码 |
| 轻量运营 | 只做每周进度总结，不做站会/周报/Sprint 仪式 |
| 飞书原生 | 充分利用飞书卡片、按钮、表格等富交互能力 |

### 1.3 参考来源

| 来源 | 借鉴点 |
|------|--------|
| **DDW 现有体系** | `ddw-feishu` 命令体系、TASKS-*.md 任务索引、Feature 目录结构、WORKFLOW_CONFIG.md |
| `lark-toolkit` (openclaw) | 飞书 API 全覆盖：文档/表格/知识库读取模式 |
| `boss-ai-agent` (openclaw) | 全局风险信号扫描、跨人协调理念 |

---

## 2. 架构设计

### 2.1 系统分层

```
┌──────────────────────────────────────────────────────────┐
│                    PM Agent (本方案)                      │
│  全局进度聚合 | 文档总结 | 风险扫描 | 每周进度总结         │
└────────────────────────┬─────────────────────────────────┘
                         │ 读取 / 调用
                         ▼
┌──────────────────────────────────────────────────────────┐
│              DDW 现有体系 (不改动)                        │
│                                                          │
│  命令层:                                                  │
│    ddw-feishu task-*    任务 CRUD                         │
│    ddw-feishu doc-*     文档上传/同步/搜索/抓取            │
│    ddw-feishu wiki-*    知识库操作                         │
│    ddw-feishu status    Feature 状态汇总                   │
│    ddw-feishu summary   Feature 摘要                      │
│                                                          │
│  数据层:                                                  │
│    TASKS-{短码}.md      按人分配的任务索引                  │
│    ACTIVE-{短码}.md     活跃 Feature 指针                  │
│    WORKFLOW_CONFIG.md   版本/Sprint 配置                   │
│    MODULE_OWNERS.md     模块负责人                         │
│    Features/FT-xxx/*    Feature 产物目录                   │
│      state.md / spec.md / plan.md / verify.md / compound.md │
└────────────────────────┬─────────────────────────────────┘
                         │
                         ▼
┌──────────────────────────────────────────────────────────┐
│              飞书 API (lark_oapi)                        │
│  docx | sheets | bitable | wiki | im                     │
└──────────────────────────────────────────────────────────┘
```

### 2.2 文件结构

```
~/.hermes/plugins/pm-agent/
├── plugin.yaml                 # 插件元数据
├── __init__.py                 # register(ctx) 入口
├── services/
│   ├── __init__.py
│   ├── feishu_doc_reader.py    # 飞书文档/表格/知识库读取（新增能力）
│   ├── ddw_aggregator.py       # DDW 数据聚合（读取 TASKS/ACTIVE/Features）
│   └── feishu_card_builder.py  # 交互卡片构建
├── tools/
│   ├── __init__.py
│   ├── doc_tools.py            # 文档读取 agent tools
│   └── progress_tools.py       # 进度聚合 agent tools
├── commands/
│   ├── __init__.py
│   └── pm_command.py           # /pm 命令处理
└── skills/
    └── SKILL.md                # PM Agent skill 定义
```

### 2.3 插件注册

```python
# __init__.py
def register(ctx: PluginContext) -> None:
    # 1. 文档读取 tools（DDW 没有的新能力）
    ctx.register_tool("pm_read_doc", read_doc_schema, read_doc_handler)
    ctx.register_tool("pm_read_sheet", read_sheet_schema, read_sheet_handler)
    ctx.register_tool("pm_read_bitable", read_bitable_schema, read_bitable_handler)
    ctx.register_tool("pm_read_wiki", read_wiki_schema, read_wiki_handler)

    # 2. 进度聚合 tools（DDW 之上的全局视角）
    ctx.register_tool("pm_global_progress", global_progress_schema, global_progress_handler)
    ctx.register_tool("pm_risk_scan", risk_scan_schema, risk_scan_handler)

    # 3. /pm 命令
    ctx.register_command("pm", pm_command_handler)

    # 4. hook: 聊天中自动识别飞书文档链接
    ctx.register_hook("pre_llm_call", feishu_link_detector)

    # 5. skill
    ctx.register_skill("pm-agent", Path(__file__).parent / "skills" / "SKILL.md")
```

---

## 3. 核心能力

### 3.1 飞书文档读取与总结（新增能力）

DDW 的 `ddw-feishu doc-fetch` 可以抓取文档为 Markdown，但它是一个 DDW Skill 命令，不能被 PM Agent 在 hermes 侧直接调用。PM Agent 需要在 hermes plugin 层直接调用 `lark_oapi` SDK 读取文档。

#### 3.1.1 支持的文档类型

| 类型 | 飞书 API | SDK 模块 | 输出格式 |
|------|----------|----------|----------|
| 文档 (docx) | `GET /docx/v1/documents/{id}/raw_content` | `lark_oapi.api.docx` | Markdown |
| 电子表格 | `GET /sheets/v3/spreadsheets/{id}/sheets/{sheet_id}` | `lark_oapi.api.sheets` | Markdown table |
| 多维表格 | `GET /bitable/v1/apps/{token}/tables/{id}/records` | `lark_oapi.api.bitable` | 结构化记录 |
| 知识库 | `GET /wiki/v2/spaces/{id}/nodes` | `lark_oapi.api.wiki` | 节点树 + 内容 |

#### 3.1.2 链接自动识别

`pre_llm_call` hook 检测聊天消息中的飞书链接，自动提取内容注入 LLM 上下文：

```
匹配规则:
  https://{domain}.feishu.cn/docx/{token}       → 文档
  https://{domain}.feishu.cn/sheets/{token}     → 表格
  https://{domain}.feishu.cn/base/{token}       → 多维表格
  https://{domain}.feishu.cn/wiki/{space}/{node} → 知识库
  https://{domain}.feishu.cn/minutes/{token}    → 会议纪要
```

#### 3.1.3 Tool Schema

```yaml
pm_read_doc:
  description: "读取飞书文档内容并转为 Markdown"
  parameters:
    doc_id:
      type: string
      description: "文档 token 或完整 URL"
      required: true
    format:
      type: string
      enum: [markdown, summary]
      default: markdown
      description: "summary 模式返回 LLM 摘要而非全文"

pm_read_sheet:
  description: "读取飞书电子表格数据"
  parameters:
    spreadsheet_id: { type: string, required: true }
    sheet_name: { type: string, description: "工作表名，默认第一个" }
    range: { type: string, description: "如 A1:F20，默认全部" }
    max_rows: { type: integer, default: 200 }

pm_read_bitable:
  description: "读取飞书多维表格记录"
  parameters:
    app_token: { type: string, required: true }
    table_id: { type: string, required: true }
    filter: { type: object, description: "筛选条件" }
    page_size: { type: integer, default: 100 }

pm_read_wiki:
  description: "读取飞书知识库节点内容"
  parameters:
    node_token: { type: string, required: true }
    space_id: { type: string, description: "知识空间 ID，可从 URL 提取" }
```

### 3.2 全局进度聚合（DDW 之上的新视角）

DDW 是单人单 Feature 视角。PM Agent 聚合所有人的数据，提供全局视图。

#### 3.2.1 数据源

| 数据源 | 路径 | 内容 |
|--------|------|------|
| TASKS-{短码}.md | `Features/Tasks/` | 按人分配的任务索引，含 Feature ID、标题、当前阶段 |
| ACTIVE-{短码}.md | `Features/Active/` | 每人当前活跃的 Feature 指针 |
| state.md | `Features/FT-xxx/` | 单个 Feature 的当前状态、阶段、阻塞信息 |
| WORKFLOW_CONFIG.md | `Features/` | 当前版本 ID、飞书清单 ID、归档策略 |
| MODULE_OWNERS.md | `Features/` | 模块 → 负责人映射 |
| 飞书任务 | DDW `ddw-feishu task-list` | 飞书侧的任务状态 |

#### 3.2.2 聚合逻辑

```python
class DDWAggregator:
    """聚合 DDW 数据源，生成全局进度视图。"""

    async def collect_all_features(self) -> list[FeatureStatus]:
        """扫描所有 ACTIVE-*.md，读取每个活跃 Feature 的 state.md。"""
        ...

    async def collect_all_tasks(self) -> dict[str, list[Task]]:
        """读取所有 TASKS-*.md，按人分组返回。"""
        ...

    async def build_global_progress(self) -> GlobalProgress:
        """聚合全局进度：
        - 每人: 活跃 Feature 数、当前阶段、阻塞项
        - 全局: 总 Feature 数、各阶段分布、风险项
        """
        ...

    async def detect_risks(self) -> list[Risk]:
        """风险扫描：
        - Feature 长时间停留在某阶段（卡住）
        - 同一模块被多个 Feature 修改（冲突风险）
        - L2/L3 Feature 缺少 review
        """
        ...
```

#### 3.2.3 Tool Schema

```yaml
pm_global_progress:
  description: "生成全局项目进度视图，聚合所有团队成员的 Feature 状态"
  parameters:
    member:
      type: string
      description: "指定成员昵称查看个人进度，空则全局"
    version:
      type: string
      description: "指定版本，默认当前版本（从 WORKFLOW_CONFIG.md 读取）"

pm_risk_scan:
  description: "扫描项目风险：卡住的 Feature、模块冲突、缺失 review"
  parameters:
    threshold_hours:
      type: integer
      default: 48
      description: "Feature 在某阶段停留超过此时间视为卡住"
```

### 3.3 /pm 命令体系

```
/pm                         → 显示帮助（交互卡片）
/pm summary <doc_url>       → 总结指定飞书文档
/pm progress                → 全局进度视图
/pm progress @志翔           → 查看志翔的 Feature 进度
/pm risk                    → 风险扫描
/pm tasks                   → 展示当前版本任务概览（调用 DDW 数据）
/pm tasks @老白              → 查看老白的任务
/pm doc <url>               → 读取飞书文档/表格/知识库内容
/pm weekly-update           → 手动触发本周进度总结
```

### 3.4 每周进度总结

唯一的定时任务：每周五下午自动生成本周进度总结并发到群里。

**数据采集**：
1. 读取所有 `TASKS-*.md`，统计本周完成/新增/carry-over 的 Feature
2. 读取本周所有已完成 Feature 的 `compound.md`，提取关键决策和新规则
3. 读取当前活跃 Feature 的 `state.md`，汇总进行中的工作
4. 风险扫描结果

**输出格式**：

```
本周进度总结 (04/14 - 04/18)

完成:
  FT-xxx 商店限时折扣 (@煜冬) → compound 已归档
  FT-xxx NPC 对话系统 v2 (@志翔) → compound 已归档

进行中:
  FT-xxx 赌场系统 (@Joyce) → 实现阶段，Phase 2/3
  FT-xxx 疗养院改版 (@午阳) → spec 已完成，待实现

风险:
  FT-xxx 存档迁移 (@老白) → 卡在 discuss 阶段超 3 天
  ShopSystem 被 2 个 Feature 同时修改（FT-xxx, FT-xxx）

新规则/发现:
  MetaTime 禁止使用 System.DateTime（来自 FT-xxx compound）
```

### 3.5 交互卡片

#### 进度总结卡片

```
┌──────────────────────────────────────┐
│  本周进度总结 (04/14 - 04/18)        │
│                                      │
│  完成: 2 | 进行中: 3 | 风险: 2       │
│                                      │
│  ████████░░ 完成率 40% (2/5)         │
│                                      │
│  风险项:                              │
│    存档迁移卡住 3 天 (@老白)           │
│    ShopSystem 模块冲突                │
│                                      │
│  [查看详情] [查看风险]                │
└──────────────────────────────────────┘
```

#### 文档摘要卡片

```
┌──────────────────────────────────────┐
│  文档摘要: 赌场系统设计文档            │
│                                      │
│  核心内容:                            │
│  - 赌场包含 3 种小游戏...             │
│  - 货币使用金币，赔率配置在 CSV...     │
│  - 依赖 ShopSystem 和 ItemSystem      │
│                                      │
│  [查看原文]                           │
└──────────────────────────────────────┘
```

---

## 4. 服务层设计

### 4.1 FeishuDocReader

```python
class FeishuDocReader:
    """飞书文档读取服务。直接调用 lark_oapi SDK。"""

    def __init__(self, app_id: str, app_secret: str, domain: str = "feishu"):
        ...

    async def read_document(self, doc_token: str) -> str:
        """读取文档 block 内容，转为 Markdown。"""
        ...

    async def read_spreadsheet(
        self, token: str, sheet_name: str | None = None,
        range_str: str | None = None, max_rows: int = 200,
    ) -> str:
        """读取表格数据，返回 Markdown table。"""
        ...

    async def read_bitable(
        self, app_token: str, table_id: str,
        filter_expr: str | None = None, page_size: int = 100,
    ) -> list[dict]:
        """读取多维表格记录。"""
        ...

    async def read_wiki_node(self, node_token: str) -> str:
        """读取知识库节点内容。"""
        ...

    def parse_url(self, url: str) -> tuple[str, str] | None:
        """解析飞书 URL，返回 (类型, token)。
        类型: docx / sheets / bitable / wiki / minutes
        """
        ...
```

### 4.2 DDWAggregator

```python
class DDWAggregator:
    """读取 DDW 产物文件，聚合全局进度。"""

    def __init__(self, features_root: Path):
        """features_root: P4 工作区中 Features/ 目录的路径。"""
        ...

    def scan_active_features(self) -> dict[str, list[str]]:
        """读取所有 ACTIVE-*.md，返回 {短码: [FT-xxx, ...]}。"""
        ...

    def read_feature_state(self, ft_id: str) -> FeatureState:
        """读取 Features/FT-xxx/state.md，解析当前阶段和状态。"""
        ...

    def read_all_tasks(self) -> dict[str, list[TaskEntry]]:
        """读取所有 TASKS-*.md，返回 {短码: [任务]}。"""
        ...

    def read_workflow_config(self) -> WorkflowConfig:
        """读取 WORKFLOW_CONFIG.md，返回当前版本/清单配置。"""
        ...

    def read_module_owners(self) -> dict[str, str]:
        """读取 MODULE_OWNERS.md，返回 {模块ID: 负责人}。"""
        ...

    def detect_module_conflicts(self, features: list[FeatureState]) -> list[str]:
        """检测多个 Feature 修改同一模块的冲突。"""
        ...
```

### 4.3 FeishuCardBuilder

```python
class FeishuCardBuilder:
    """构建飞书交互卡片 JSON。"""

    def progress_card(self, summary: WeeklySummary) -> dict:
        """构建每周进度总结卡片。"""
        ...

    def doc_summary_card(self, title: str, summary: str, url: str) -> dict:
        """构建文档摘要卡片。"""
        ...

    def risk_card(self, risks: list[Risk]) -> dict:
        """构建风险列表卡片。"""
        ...
```

---

## 5. 数据流

### 5.1 文档总结流程

```
用户发送飞书文档链接
        │
        ▼
pre_llm_call hook 拦截
        │
        ├── 正则匹配飞书 URL → 提取 (类型, token)
        │
        ▼
FeishuDocReader.read_document(token)  或 .read_spreadsheet(token)
        │
        ├── lark_oapi: 获取 tenant_access_token
        ├── lark_oapi: 调用对应 API
        ├── 解析响应 → 转 Markdown
        ├── 自动截断（超过阈值时切换 summary 模式）
        │
        ▼
内容注入到 user message context（通过 pre_llm_call 返回值）
        │
        ▼
LLM 基于文档内容 + 用户指令生成回复
        │
        ▼
回复发送到飞书群
```

### 5.2 全局进度查询流程

```
/pm progress
        │
        ▼
pm_command_handler → 调用 pm_global_progress tool
        │
        ▼
DDWAggregator
        │
        ├── scan_active_features()   → 每人活跃的 FT-xxx
        ├── read_feature_state()     → 每个 Feature 的阶段/状态
        ├── read_all_tasks()         → 任务统计
        ├── detect_module_conflicts()→ 冲突检测
        │
        ▼
LLM 格式化为进度报告
        │
        ▼
FeishuCardBuilder.progress_card(summary)
        │
        ▼
飞书卡片发送到群
```

### 5.3 每周进度总结流程

```
Cron Job (每周五 16:00)
        │
        ▼
AIAgent(skills=["pm-agent"], prompt="生成本周进度总结")
        │
        ├── pm_global_progress()       → 全局状态
        ├── pm_risk_scan()             → 风险项
        ├── 读取本周完成的 compound.md  → 关键决策/新规则
        │
        ▼
LLM 生成进度总结文本
        │
        ▼
发送到 #dd-dev-feed
```

---

## 6. DDW 命令复用清单

PM Agent 不重新实现以下能力，直接复用 DDW 已有命令：

| DDW 命令 | PM Agent 如何使用 |
|----------|------------------|
| `ddw-feishu task-list` | `/pm tasks` 底层调用 |
| `ddw-feishu task-create` | 从文档/会议中提取的 action items 转任务 |
| `ddw-feishu status` | `/pm progress` 的飞书侧数据源 |
| `ddw-feishu summary` | 补充 Feature 级别摘要 |
| `ddw-feishu notify` | 风险通知、进度总结的发送通道 |
| `ddw-feishu search-user` | 昵称 → open_id 解析 |
| `ddw-feishu doc-fetch` | 作为 FeishuDocReader 的备选方案 |
| `ddw-watch who` | 查询模块利益相关人 |

---

## 7. 权限

### 7.1 已有权限（够用）

| 权限 | 用途 |
|------|------|
| `docs:doc:readonly` | 读取文档 |
| `docs:document.content:read` | 读取文档内容 |
| `docs:document:export` | 导出文档 |

### 7.2 需要额外申请

| 权限 | 用途 |
|------|------|
| `sheets:spreadsheet:readonly` | 读取电子表格 |
| `bitable:app:readonly` | 读取多维表格 |
| `wiki:wiki:readonly` | 读取知识库 |

### 7.3 安全约束

- 文档内容仅注入到当前会话上下文，不写入磁盘或日志
- 表格数据自动截断（max_rows=200），防止上下文溢出
- 大文档自动切换 summary 模式（LLM 摘要）

---

## 8. Cron Job

仅一个定时任务：

```python
create_job(
    name="PM Weekly Progress",
    schedule="0 16 * * 5",                # 每周五 16:00
    skills=["pm-agent"],
    prompt="""生成本周进度总结:
    1) 聚合所有 TASKS-*.md 和 ACTIVE-*.md，统计完成/进行中/新增的 Feature
    2) 读取本周完成 Feature 的 compound.md，提取关键决策和新规则
    3) 运行风险扫描，标注卡住和冲突的 Feature
    4) 用简洁格式输出，发送到群""",
    deliver="feishu:oc_6b93deeff667f56a7ad670b6f9812483",
)
```

---

## 9. 交付计划

### Phase 1: 飞书文档读取与总结

| 项目 | 内容 |
|------|------|
| 目标 | 聊天中发送飞书链接后自动读取内容并总结 |
| 交付物 | `FeishuDocReader`、`pre_llm_call` hook、`pm_read_doc/sheet/bitable/wiki` tools |
| 依赖 | 申请 sheets/bitable/wiki 飞书权限 |
| 验收 | 发文档链接 → 返回摘要; 发表格链接 → 返回数据表 |

### Phase 2: DDW 全局进度聚合

| 项目 | 内容 |
|------|------|
| 目标 | `/pm progress` 展示全局进度，`/pm risk` 扫描风险 |
| 交付物 | `DDWAggregator`、`pm_global_progress/risk_scan` tools、`FeishuCardBuilder` |
| 依赖 | Phase 1, P4 工作区中 Features/ 目录可访问 |
| 验收 | `/pm progress` 展示全团队 Feature 状态; `/pm risk` 识别卡住和冲突 |

### Phase 3: 每周进度总结

| 项目 | 内容 |
|------|------|
| 目标 | 每周五自动生成并发送进度总结 |
| 交付物 | Cron job、进度总结卡片模板 |
| 依赖 | Phase 2 |
| 验收 | 每周五 16:00 `#dd-dev-feed` 收到进度总结卡片 |

---

## 10. 与现有系统的关系

| 系统 | 关系 |
|------|------|
| **DDW 工作流** | PM Agent 是 DDW 的上层消费者，读取 DDW 产物数据，不修改 DDW 流程 |
| **ddw-feishu 命令** | PM Agent 复用其任务/通知/搜索能力，避免重复实现 |
| **小茶 AI 日报** | 独立并行。PM 关注项目进度，日报关注行业动态 |
| **P4 提交报告** | PM Agent 可引用 P4 提交数据作为进度参考 |
| **团队成员表** | PM Agent 复用 memory 中的 team roster 做人名匹配 |

---

## 11. 技术风险

| 风险 | 缓解 |
|------|------|
| 飞书文档过大，上下文溢出 | 自动截断 + summary 模式 |
| 飞书 API 频率限制 | 指数退避 + 读取结果短期缓存 |
| 文档权限不足（bot 未被授权） | 清晰错误提示 + 引导授权 |
| P4 工作区 Features/ 目录路径不固定 | 配置化路径，plugin.yaml 中声明 |
| DDW 文件格式变更 | DDWAggregator 做容错解析，格式不匹配时 warn 而非 crash |
