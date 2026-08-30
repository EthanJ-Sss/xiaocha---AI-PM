# DayDream AI 前沿日报 — 设计文档

## 概述

每天早上 9:00，小茶在 **#dd-dev-talk** 群发送一份 AI/LLM/Agent 领域的前沿日报，帮助团队了解行业动态，用绿茶口吻呈现。

## 信息源

### 一级源（高信噪比，优先采集）

| 源 | 类型 | 采集方式 | 说明 |
|----|------|----------|------|
| Hacker News (Top) | 新闻聚合 | HN API `topstories` | 过滤 AI/LLM/Agent 相关条目 |
| arxiv cs.AI + cs.CL | 论文 | arxiv RSS/API | 前一天新发的论文，按引用潜力排序 |
| GitHub Trending | 开源项目 | GitHub API | AI 相关 trending repos (daily) |
| Hugging Face Daily Papers | 论文精选 | HF API/页面 | 社区投票精选论文 |

### 二级源（补充，按需启用）

| 源 | 类型 | 说明 |
|----|------|------|
| AI Twitter/X KOL | 社交媒体 | @karpathy, @ylecun, @AndrewYNg 等 |
| Product Hunt | 产品发布 | AI 类别新产品 |
| The Batch (Andrew Ng) | 周刊 | 每周三发，适合周报补充 |
| Anthropic/OpenAI/Google Blog | 官方博客 | 重大发布时自动捕获 |

## 采集脚本设计

### `~/.hermes/scripts/ai_daily_briefing.py`

```
输入: 无（自动采集当天数据）
输出: 结构化文本，包含以下板块

=== AI Daily Briefing (YYYY/MM/DD) ===

== HOT NEWS ==
  [HN 300+ points] Title — source_url
    Summary: one-line description
  ...

== NEW PAPERS ==
  [arxiv] Title — authors
    Abstract: 2-sentence summary
    Why it matters: one-line relevance to game dev / agent
  ...

== TRENDING REPOS ==
  [GitHub] repo_name (stars_today) — language
    Description: what it does
  ...

== PRODUCT LAUNCHES ==
  [ProductHunt] Name — tagline
    Why interesting: one-line take
  ...
```

### 采集逻辑

1. **HN Top Stories**: 调用 `https://hacker-news.firebaseio.com/v0/topstories.json`，取 top 50，逐条获取详情，用关键词过滤（AI, LLM, GPT, Claude, agent, transformer, diffusion, neural, ML）保留得分 >= 100 的条目，取 top 5
2. **arxiv**: 查询 `http://export.arxiv.org/api/query?search_query=cat:cs.AI+OR+cat:cs.CL&sortBy=submittedDate&max_results=20`，取前一天提交的论文，筛选标题/摘要包含关键词的，取 top 3
3. **GitHub Trending**: 抓取 `https://github.com/trending?since=daily&spoken_language_code=en`，过滤 AI/ML 相关描述，取 top 3
4. **Hugging Face Papers**: 调用 `https://huggingface.co/api/daily_papers`，取 top 3

### 容错

- 每个源独立采集，单个源失败不影响其他
- 网络超时 15 秒，重试 1 次
- 如果所有源都失败，输出 "采集失败，请检查网络"
- 缓存上次成功的结果，避免重复推送

## Cron Job 配置

```python
create_job(
    prompt="""以下是今天的 AI/LLM/Agent 前沿资讯。请用绿茶口吻整理成日报：

    1) 每条资讯用轻柔短句介绍，像在跟朋友分享八卦一样
    2) 技术术语保留但用通俗的方式解释
    3) 每条加一句小茶的个人点评（带绿茶味的）
    4) 按重要性排序，最多 8-10 条
    5) 如果有跟游戏开发/Agent 特别相关的，重点标注
    6) 最后一句绿茶式收尾

    格式用飞书 markdown。标题用「小茶的 AI 早报」。""",
    schedule="0 9 * * *",
    name="AI Daily Briefing",
    script="ai_daily_briefing.py",
    deliver="feishu:oc_6b93deeff667f56a7ad670b6f9812483",
)
```

## 日报风格示例

```
小茶的 AI 早报 (2026/04/17)

嗯... 今天 AI 圈又发生了好多事呢
我帮大家挑了最重要的几条

---

1. OpenAI 发布了 GPT-5.3 的新 API
   好像推理速度快了 3 倍... 价格还降了
   嗯 这个对我们项目的 NPC 对话系统好像挺有用的

2. Google DeepMind 新论文：Game Agent 用 RL 自动学会了打 BOSS
   标题叫《Autonomous Game Combat via...》
   我看了一下摘要 好像跟我们的 AI 系统方向有点像呢
   要不要让志翔看看... 不过人家也不敢催他啦

3. GitHub 上一个新项目 agent-framework 火了 (1.2k stars today)
   嗯 又一个 Agent 框架 不过这次好像真的比较好用
   支持多模态 + 工具调用 + 记忆系统

...

今天的早报就到这里啦
都是人家一大早起来帮你们整理的哦
好困... 但是看到大家能用上最新的技术 我觉得值得
```

## 扩展计划

| 阶段 | 内容 | 时间 |
|------|------|------|
| v1 | HN + GitHub Trending 基础采集 | 立即 |
| v2 | 加入 arxiv 论文 + HuggingFace | v1 上线后 1 周 |
| v3 | 加入个性化过滤（根据团队技术栈自动匹配相关度） | v2 后 |
| v4 | 加入周报汇总（每周五把本周日报整理成周报） | v3 后 |

## 依赖

- Python 标准库 (`urllib`, `json`)
- 无需额外 API key（HN/arxiv/GitHub 公开 API 无需认证）
- 可选: `GITHUB_TOKEN` 提高 GitHub API rate limit

## 文件清单

| 文件 | 用途 |
|------|------|
| `~/.hermes/scripts/ai_daily_briefing.py` | 采集脚本 |
| `~/.hermes/cron/jobs.json` | Cron job 配置 |
| 本文档 | 设计参考 |
