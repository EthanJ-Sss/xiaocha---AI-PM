# 小绿健身辅助 Agent 设计方案

> 日期：2026-05-09
> 状态：设计完成，待实施
> 作者：wuyang.zhang

## 一、背景与现状

小绿 (Xiaocha) 是基于 Tauri V2 + React 的桌面宠物应用，后端连接 hermes-agent。当前健身能力仅限于 `optional-skills/health/fitness-nutrition` 中的被动查询（运动搜索、食物热量查询、BMI/TDEE 计算器），缺乏**主动教练能力**。用户需要一个能日常陪伴、主动提醒、追踪进度的健身瘦身助手 Agent。

### 已有能力（fitness-nutrition skill）

| 能力 | 实现位置 | 数据源 |
|------|---------|--------|
| 运动搜索 | `optional-skills/health/fitness-nutrition/SKILL.md` | wger API（690+ 动作） |
| 食物营养查询 | 同上 | USDA FoodData Central（380k+ 食物） |
| BMI 计算 | `scripts/body_calc.py` | 离线 Mifflin-St Jeor 公式 |
| TDEE 计算 | 同上 | 同上 |
| 1RM 估算 | 同上 | Epley/Brzycki/Lombardi |
| 宏量营养素分配 | 同上 | 离线 |
| 体脂率估算 | 同上 | US Navy 方法 |

### 缺失能力（需要补强）

1. 无食物拍照识别（视觉热量估算）
2. 无每日饮食/运动/体重记录系统
3. 无主动提醒（喝水、运动、进食）
4. 无个性化训练计划生成
5. 无进度追踪与趋势分析
6. 无 Apple Health / 可穿戴设备数据接入
7. 无游戏化激励机制
8. 无桌宠 UI 层面的健身交互
9. 现有 skill 只是被动 Q&A，不是主动教练

---

## 二、竞品调研

### 开源项目

| 项目 | 核心能力 | 技术栈 | 参考价值 |
|------|---------|--------|---------|
| [Smart AI Gym Trainer](https://github.com/Preethamn15/Smart-AI-Gym-Trainer-With-RealTime-Exercise-Tracking-and-Nutrition-Assistant) | YOLO 姿态检测 + 食物识别 + 个性化计划 | Python + YOLOv5 + MySQL | 食物图像识别架构、姿态检测思路 |
| [awesome-llm-apps / ai_health_fitness_agent](https://github.com/Shubhamsaboo/awesome-llm-apps/tree/main/advanced_ai_agents/single_agent_apps/ai_health_fitness_agent) | 双 Agent（饮食专家 + 健身专家）| Agno/Phidata | 多 Agent 分工模式、输入参数设计 |
| [AI-Agents-as-Personal-Trainers](https://github.com/imanoop7/AI-Agents-as-Personal-Trainers--Customizing-Fitness-Routines-with-LLMs) | LangChain + LangGraph 多 Agent 健身教练 | LangChain + LangGraph | 多 Agent 协作流程、计划生成逻辑 |
| [Good-GYM](https://github.com/yo-WASSUP/Good-GYM) | 实时姿态估计 + 动作计数 + 反馈 | Python + MediaPipe | 实时运动追踪参考 |
| [fitness-assistant (RAG)](https://github.com/alexeygrigorev/fitness-assistant) | RAG 健身知识问答 | LLM + RAG | RAG 健身知识库构建 |

### 商业 App 特性对标

| App | 核心特性 | 小绿可借鉴 |
|-----|---------|-----------|
| FitnessAI | 基于 4 万人数据的渐进超负荷算法 | 训练计划的自动调参逻辑 |
| SnapCalorie | 食物拍照 AI 识别 + 语音记录 | 拍照识别流程、UI 交互 |
| FitWit AI | Apple Watch 联动 + AI 教练聊天 | HealthKit 集成方式（Phase 未来） |
| Calorie Mama | 深度学习食物图像分类 | Vision 模型选型参考 |
| MyFitnessPal | 食物条码扫描 + 社区 | 食物数据库 + 记录 UX |
| Fit N Lean AI | TDEE 实时计算 + AI Coach 聊天 | 对话式教练交互设计 |

### 关键洞察

1. **食物拍照**是用户记录饮食的最低门槛方式 — 无需手动搜索数据库
2. **主动提醒**是留存的关键 — 被动工具用户会忘记使用
3. **游戏化**延长用户生命周期 — 徽章/连续打卡/进度可视化
4. **渐进超负荷**是科学训练的核心 — 根据历史数据自动调参
5. **人格化教练**是小绿的独特优势 — 绿茶人格的激励方式

---

## 三、FitCoach Agent 架构设计

### 整体架构

```
┌──────────────────────────────────────────────────────────┐
│                    小绿桌宠 (Tauri V2)                     │
│                                                          │
│  ┌──────────┐  ┌──────────────┐  ┌───────────────────┐  │
│  │ 健身仪表板 │  │ 食物拍照上传  │  │ 运动记录 UI      │  │
│  │ (热量环/  │  │ (相机/截图)   │  │ (今日训练/完成)   │  │
│  │  趋势图)  │  │              │  │                   │  │
│  └────┬─────┘  └──────┬───────┘  └────────┬──────────┘  │
│       └───────────────┼───────────────────┘              │
│                       │ HTTP API / WebSocket              │
└───────────────────────┼──────────────────────────────────┘
                        │
                        ▼
┌──────────────────────────────────────────────────────────┐
│                hermes-agent 后端                          │
│                                                          │
│  ┌──────────────────────────────────────────────────┐   │
│  │            FitCoach Skill (SKILL.md)              │   │
│  │  - 用户画像 + 目标解析                             │   │
│  │  - 训练计划生成 + 调整                             │   │
│  │  - 饮食建议 + 营养分析                             │   │
│  │  - 进度评估 + 动态调参                             │   │
│  └──────────────────────────────────────────────────┘   │
│                                                          │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐   │
│  │ fitness_tool  │  │ vision_tools │  │ memory_tool  │   │
│  │ (新增)        │  │ (已有)       │  │ (已有)       │   │
│  │              │  │              │  │              │   │
│  │ - log_meal   │  │ - 食物拍照   │  │ - 用户身体   │   │
│  │ - log_workout│  │   热量识别   │  │   数据存储   │   │
│  │ - log_weight │  │              │  │ - 进度历史   │   │
│  │ - get_stats  │  │              │  │              │   │
│  │ - get_plan   │  │              │  │              │   │
│  └──────────────┘  └──────────────┘  └──────────────┘   │
│                                                          │
│  ┌──────────────────────────────────────────────────┐   │
│  │            Cron Jobs (定时任务)                    │   │
│  │  - 早安提醒 + 今日计划 (每日 7:30)                 │   │
│  │  - 午餐/晚餐记录提醒 (12:00 / 18:30)              │   │
│  │  - 喝水提醒 (每 2 小时)                            │   │
│  │  - 运动提醒 (根据训练计划)                         │   │
│  │  - 晚间总结 + 进度报告 (每日 21:30)                │   │
│  │  - 周报 (每周日 20:00)                             │   │
│  └──────────────────────────────────────────────────┘   │
│                                                          │
│  ┌──────────────────────────────────────────────────┐   │
│  │        数据存储 (~/.hermes/fitness/)              │   │
│  │  - profile.json     用户身体数据 + 目标           │   │
│  │  - meals/           每日饮食记录                   │   │
│  │  - workouts/        运动记录                      │   │
│  │  - weights/         体重趋势                      │   │
│  │  - plans/           训练计划                      │   │
│  └──────────────────────────────────────────────────┘   │
└──────────────────────────────────────────────────────────┘
```

### 数据流

```
用户拍照 → 前端上传 → vision_tools 分析 → LLM 结构化 → fitness_tool.log_meal → 存储
用户报告训练 → LLM 解析 → fitness_tool.log_workout → 存储
Cron 触发 → 读取 fitness 数据 → LLM 生成报告 → deliver 推送
用户问进度 → fitness_tool.get_stats → LLM 分析趋势 → 回复
```

---

## 四、模块详细设计

### 模块一：FitCoach Skill

**文件**：`skills/health/fitcoach/SKILL.md`

在现有 `fitness-nutrition` 技能之上，增加主动教练能力。整合现有的 wger API、USDA API 和 body_calc.py 脚本，同时引入新的训练计划生成和进度追踪逻辑。

#### 核心能力

**1. 用户画像建立**

首次对话时引导收集：
- 基础数据：身高(cm)、体重(kg)、年龄、性别(M/F)
- 运动经验：初学者(< 6 月) / 中级(6 月-2 年) / 高级(2 年+)
- 目标：减脂(cut) / 增肌(bulk) / 塑形(recomp) / 健康维护(maintain)
- 可用器材：自重 / 哑铃 / 杠铃 / 器械 / 弹力带
- 时间安排：每周可训练天数、每次可用时长
- 饮食偏好：正常 / 素食 / 低碳 / 生酮 / 地中海

自动计算（调用现有 body_calc.py）：
- BMI → 体重分类
- TDEE → 维持热量
- 目标热量 = TDEE + 目标偏移（减脂 -500, 增肌 +300, 维持 0）
- 目标宏量 = macros(target_calories, goal)

存入 `~/.hermes/fitness/profile.json`

**2. 智能训练计划生成**

根据用户画像生成周训练计划：

| 经验 | 频率 | 推荐方案 |
|------|------|---------|
| 初学者 | 3 天/周 | 全身训练 x3 |
| 初学者 | 4 天/周 | 上下肢 x2 |
| 中级 | 4 天/周 | 上下肢 x2 |
| 中级 | 5 天/周 | 推/拉/腿 + 上/下 |
| 高级 | 5-6 天/周 | PPL x2 |

每个训练日包含：
```json
{
  "day": "mon",
  "name": "推日 (胸+肩+三头)",
  "exercises": [
    {
      "name": "Bench Press",
      "wger_id": 192,
      "sets": 4,
      "reps": "8-10",
      "rest_sec": 90,
      "notes": "渐进超负荷：上次完成 4x10 则加 2.5kg",
      "alternatives": ["Dumbbell Press", "Push-ups"]
    }
  ],
  "estimated_duration_min": 50
}
```

渐进超负荷逻辑：
- 若用户完成所有组的目标次数上限 → 下次增加重量（上肢 +2.5kg，下肢 +5kg）
- 若用户未能完成最低次数 → 维持重量或减少 5%
- 每 4 周 deload（减量周）：重量减 40%，组数减半

**3. 饮食管理**

三种记录方式：

| 方式 | 触发 | 流程 |
|------|------|------|
| 拍照识别 | 用户上传食物照片 | vision_tools → JSON → fitness_tool.log_meal |
| 文字描述 | "我吃了一碗牛肉面" | LLM 估算 → 确认 → fitness_tool.log_meal |
| 精确查询 | "查一下鸡胸肉热量" | USDA API → 用户输入份量 → fitness_tool.log_meal |

每日热量追踪：
```
目标: 2100 kcal | 已摄入: 1450 kcal | 剩余: 650 kcal
蛋白质: 120/168g (71%) | 脂肪: 45/70g (64%) | 碳水: 150/210g (71%)
```

**4. 进度追踪与分析**

数据维度：
- 体重趋势：7 日移动平均 + 30 日移动平均
- 训练量：每周总组数(sets)、总重量(tonnage)
- 热量摄入：日均热量、蛋白质摄入达标率
- 打卡记录：连续天数、总天数

阶段性评估（每 2 周或用户主动查询）：
- 体重变化速率（目标：减脂 0.5-1%体重/周，增肌 0.25-0.5%/周）
- 若体重停滞 > 2 周 → 建议调整热量（减脂减 100kcal，增肌加 100kcal）
- 若训练量持续增长 → 正反馈激励
- 若训练量停滞 → 建议 deload 或调整计划

**5. 主动激励人格**

保持小绿的"绿茶"人格特征：

| 场景 | 示例对话 |
|------|---------|
| 蛋白质不足 | "嗯...你今天才吃了这么少蛋白质呀，难怪没力气呢~ 要不要让小绿帮你查查高蛋白食物？" |
| 达成每日目标 | "哇！你今天好棒哦！热量和蛋白质都达标了呢~ 小绿好开心！继续保持！" |
| 连续打卡 | "连续第 7 天了耶！你比小绿想象的还要自律呢~ 送你一个毅力之星徽章！" |
| 偷懒没训练 | "欸...今天的训练好像还没做呢...不过小绿才不会催你啦，毕竟是你自己的身体嘛~" |
| 暴饮暴食 | "今天吃得有点多呢...不过偶尔放纵一下也没关系啦~ 明天少吃 200 大卡就补回来了！" |

---

### 模块二：fitness_tool.py

**文件**：`tools/fitness_tool.py`

新增 hermes-agent tool，提供结构化的健身数据 CRUD 操作。遵循 hermes-agent 现有的 tool 模式（参考 `tools/memory_tool.py` 的实现方式）。

#### Tool Schema

```python
fitness_tool_schema = {
    "name": "fitness",
    "description": "健身数据管理工具。记录饮食、运动、体重，获取统计和训练计划。",
    "input_schema": {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": [
                    "setup_profile", "get_profile",
                    "log_meal", "log_workout", "log_weight", "log_water",
                    "get_today", "get_stats", "get_streak",
                    "get_plan", "save_plan"
                ]
            },
            # action-specific parameters...
        },
        "required": ["action"]
    }
}
```

#### Actions 详细设计

| Action | 输入参数 | 输出 |
|--------|---------|------|
| `setup_profile` | height_cm, weight_kg, age, sex, activity_level, goal, equipment[], available_days[] | 计算结果(BMI/TDEE/target) + 保存确认 |
| `get_profile` | (无) | 当前 profile 数据 |
| `log_meal` | name, calories, protein, fat, carbs, time?, source? | 今日累计热量 |
| `log_workout` | exercises[{name, sets[{weight, reps}]}], duration_min? | 今日训练汇总 |
| `log_weight` | weight_kg, date? | 与上次对比 + 趋势 |
| `log_water` | ml | 今日累计 / 目标 |
| `get_today` | (无) | 今日饮食 + 运动 + 热量汇总 |
| `get_stats` | days?(默认 7) | 期间统计(平均热量/训练量/体重变化) |
| `get_streak` | (无) | 连续打卡天数 + 总天数 + 徽章 |
| `get_plan` | (无) | 当前训练计划 |
| `save_plan` | plan(JSON) | 保存确认 |

#### 数据存储结构

```
~/.hermes/fitness/
├── profile.json              # 用户画像
│   {
│     "height_cm": 175,
│     "weight_kg": 80,
│     "age": 28,
│     "sex": "M",
│     "activity_level": 3,
│     "goal": "cut",
│     "experience": "intermediate",
│     "target_calories": 2100,
│     "target_protein_g": 168,
│     "target_fat_g": 70,
│     "target_carbs_g": 210,
│     "bmi": 26.1,
│     "tdee": 2600,
│     "equipment": ["dumbbell", "pull-up bar", "bench"],
│     "available_days": ["mon", "wed", "fri", "sat"],
│     "diet_preference": "normal",
│     "created_at": "2026-05-09T10:00:00",
│     "updated_at": "2026-05-09T10:00:00"
│   }
│
├── meals/
│   └── 2026-05-09.jsonl       # JSONL 格式，每行一条记录
│       {"id":"m001","time":"08:30","name":"鸡蛋三明治","calories":350,"protein":22,"fat":15,"carbs":30,"source":"photo"}
│       {"id":"m002","time":"12:15","name":"牛肉面","calories":650,"protein":35,"fat":20,"carbs":80,"source":"text"}
│
├── workouts/
│   └── 2026-05-09.json
│       {
│         "date": "2026-05-09",
│         "plan_day": "push",
│         "exercises": [
│           {
│             "name": "Bench Press",
│             "wger_id": 192,
│             "sets": [
│               {"weight": 60, "reps": 10},
│               {"weight": 62.5, "reps": 8},
│               {"weight": 62.5, "reps": 7},
│               {"weight": 60, "reps": 9}
│             ]
│           }
│         ],
│         "duration_min": 50,
│         "notes": "最后一组力竭",
│         "tonnage": 4850
│       }
│
├── weights/
│   └── weights.jsonl           # 追加写入，全部体重历史
│       {"date":"2026-05-01","weight_kg":80.5}
│       {"date":"2026-05-03","weight_kg":80.2}
│       {"date":"2026-05-09","weight_kg":79.5}
│
├── water/
│   └── 2026-05-09.json
│       {"target_ml": 2000, "entries": [{"time":"09:00","ml":300}, {"time":"11:00","ml":250}], "total_ml": 550}
│
├── plans/
│   └── current_plan.json       # 当前训练计划（完整周计划）
│
├── gamification/
│   └── progress.json           # EXP、徽章、连续打卡记录
│       {
│         "exp": 450,
│         "level": 3,
│         "streak_current": 7,
│         "streak_best": 14,
│         "total_days": 23,
│         "badges": ["first_workout", "7_day_streak"],
│         "last_active_date": "2026-05-09"
│       }
│
└── history/                    # 阶段性评估报告
    └── assessment_2026-05-09.json
```

---

### 模块三：食物拍照识别（Vision 集成）

复用已有的 `tools/vision_tools.py` 的 `vision_analyze_tool`，设计专门的食物分析 prompt。

#### 工作流程

```
1. 用户 → 小绿桌宠上传食物照片（截图粘贴 / 文件选择）
2. 前端 → Tauri IPC → Rust 读取文件 → 转 base64
3. 前端 → HTTP POST /v1/chat/completions（附带图片）
4. hermes-agent → 检测到图片 → 触发 vision_tools
5. vision_tools → 调用多模态 LLM（GPT-4o / Claude）分析
6. LLM → 返回结构化食物分析 JSON
7. Agent → 调用 fitness_tool.log_meal 记录
8. Agent → 回复用户确认 + 今日热量汇总
```

#### Vision Prompt 模板

```
你是一位专业营养师。分析这张食物照片，识别所有可见的食物，
估算每种食物的份量（克），并计算营养成分。

注意事项：
- 中国菜的份量参考标准餐厅份量
- 参考碗/盘/杯的大小估算份量
- 优先识别主食、肉类、蔬菜、调味品
- 加工食品按包装标准份量计算

返回严格的 JSON 格式：
{
  "foods": [
    {
      "name": "食物名称",
      "name_en": "English name",
      "weight_g": 150,
      "calories": 230,
      "protein": 15.0,
      "fat": 8.0,
      "carbs": 25.0
    }
  ],
  "total_calories": 460,
  "total_protein": 30.0,
  "total_fat": 16.0,
  "total_carbs": 50.0,
  "confidence": "medium",
  "notes": "份量基于中号碗估算，酱汁热量未精确计算"
}
```

#### 准确度预期

| 食物类型 | 预期误差 | 说明 |
|---------|---------|------|
| 单一食材（鸡胸肉、米饭）| < 20% | 份量估算较准 |
| 中餐混合菜 | 20-30% | 油量和配料不确定 |
| 外卖/包装食品 | < 15% | 标准化份量 |
| 酱汁/调味品 | 30-50% | 不可见成分多 |

建议：用户可在 AI 分析后修改份量和热量，逐步校准。

---

### 模块四：主动提醒系统（Cron Jobs）

利用 hermes-agent 现有的 cron 系统（`cron/jobs.py` + `cron/scheduler.py`），创建健身相关定时任务。

#### 提醒计划

| 任务 | Cron 表达式 | Deliver | 内容模板 |
|------|------------|---------|---------|
| 早安+今日计划 | `30 7 * * *` | origin(飞书) | 读取 profile + plan → 生成今日安排 |
| 上午喝水 | `0 10 * * *` | origin | 读取 water 记录 → 提醒进度 |
| 午餐记录 | `0 12 * * 1-5` | origin | 提醒拍照记录午餐 |
| 下午喝水 | `0 15 * * *` | origin | 喝水进度 + 下午茶陷阱警告 |
| 运动提醒 | 动态(根据 plan) | origin | 今日训练内容预览 |
| 晚餐记录 | `30 18 * * *` | origin | 提醒记录晚餐 |
| 晚间总结 | `30 21 * * *` | origin | 今日热量/蛋白/训练总结 |
| 周报 | `0 20 * * 0` | origin | 本周统计 + 趋势 + 下周建议 |

#### 提醒内容示例

**早安提醒（7:30）：**
```
早上好呀~ 今天是你连续打卡的第 8 天！

今日安排：
  训练：推日（胸+肩+三头）预计 50 分钟
  热量目标：2100 kcal
  蛋白质目标：168g

昨日回顾：
  热量 2050/2100 kcal (97%)
  蛋白质 155/168g (92%)
  
别忘了先称体重记录一下哦！
```

**晚间总结（21:30）：**
```
今日总结来啦~

饮食：
  早餐 350 kcal | 午餐 650 kcal | 晚餐 580 kcal | 加餐 220 kcal
  总计：1800 / 2100 kcal (86%)
  蛋白质：140 / 168g (83%) — 稍微低了一点哦
  
训练：
  推日完成！总训练量 4850 kg
  卧推：60kg x 10, 62.5kg x 8, 62.5kg x 7, 60kg x 9
  建议：下次卧推维持 62.5kg，争取 4x8

体重：79.5 kg（7日均值 79.8 kg，较上周 -0.3 kg）

小绿的话：减脂速度正好在 0.5% 体重/周的理想范围内！继续保持~
```

#### Cron Job 创建方式

通过对话或 API 创建：
```python
create_job(
    prompt="读取用户健身数据，生成早安健身提醒。使用 fitness tool 的 get_today 和 get_plan 获取数据。",
    schedule="30 7 * * *",
    name="fitness_morning_briefing",
    skill="fitcoach",
    deliver="origin",
    workdir="/path/to/hermes-agent"
)
```

---

### 模块五：桌宠 UI 层健身交互

#### 新增组件

**1. FitnessDashboard.tsx** — 健身仪表板

点击小绿旁边的新增"健身"按钮打开。

```
┌─────────────────────────────────────┐
│  今日健身看板              [x]      │
│─────────────────────────────────────│
│                                     │
│   ┌────────┐    热量                │
│   │  1800  │    ━━━━━━━━━━━━━━━━    │
│   │ /2100  │    86% ████████████░░  │
│   │  kcal  │                        │
│   └────────┘    蛋白质 140/168g     │
│                 ━━━━━━━━━━━━━━━━    │
│   🔥 连续 8 天   83% ████████████░  │
│                                     │
│   脂肪 52/70g   碳水 178/210g       │
│   74% ████░░    85% ████████░░      │
│                                     │
│─────────────────────────────────────│
│  今日训练：推日（胸+肩+三头）       │
│  状态：已完成                       │
│─────────────────────────────────────│
│  体重趋势 (7日)                     │
│  80.5 ┐                             │
│       │  ╲                          │
│  79.5 ┘    ╲──╱──                   │
│  5/1  5/3  5/5  5/7  5/9           │
└─────────────────────────────────────┘
```

**2. FoodCapture.tsx** — 食物拍照/输入

```
┌──────────────────────────────────┐
│  记录饮食                 [x]    │
│──────────────────────────────────│
│                                  │
│  ┌──────────────────────────┐   │
│  │                          │   │
│  │   点击上传或粘贴食物照片  │   │
│  │                          │   │
│  └──────────────────────────┘   │
│                                  │
│  或者直接描述：                   │
│  ┌──────────────────────────┐   │
│  │ 一碗牛肉面加一个煎蛋     │   │
│  └──────────────────────────┘   │
│                                  │
│  [分析中...]                     │
│                                  │
│  分析结果：                      │
│  ┌──────────────────────────┐   │
│  │ 牛肉面    500g  580kcal  │   │
│  │ 煎蛋      60g   90kcal   │   │
│  │ ──────────────────────── │   │
│  │ 总计           670kcal   │   │
│  │ P:38g  F:22g  C:78g     │   │
│  └──────────────────────────┘   │
│                                  │
│  [修改]  [确认记录]              │
└──────────────────────────────────┘
```

**3. WorkoutTracker.tsx** — 运动记录

```
┌──────────────────────────────────┐
│  今日训练：推日           [x]    │
│──────────────────────────────────│
│                                  │
│  1. 卧推 (Bench Press)          │
│     目标: 4组 x 8-10次 @ 62.5kg │
│     ┌──────┬──────┬────────┐    │
│     │ 组1  │ 10次 │ 62.5kg │ [v]│
│     │ 组2  │ 8次  │ 62.5kg │ [v]│
│     │ 组3  │ __次 │ __kg   │ [ ]│
│     │ 组4  │ __次 │ __kg   │ [ ]│
│     └──────┴──────┴────────┘    │
│                                  │
│  2. 哑铃肩推                     │
│     目标: 3组 x 10-12次 @ 16kg  │
│     [开始记录]                   │
│                                  │
│  3. 三头绳索下压                  │
│     目标: 3组 x 12-15次         │
│     [跳过]                       │
│                                  │
│  ──────────────────────────      │
│  已完成 1/5 动作                 │
│  预计剩余：35 分钟               │
│                                  │
│  [完成训练]                      │
└──────────────────────────────────┘
```

**4. PetCharacter 状态扩展**

在现有 `PetState` 类型基础上扩展：

```typescript
// 现有: "idle" | "walking" | "thinking" | "speaking" | "dragging"
// 新增:
export type PetState =
  | "idle" | "walking" | "thinking" | "speaking" | "dragging"
  | "exercising"    // 小绿做运动的动画（俯卧撑/深蹲等）
  | "eating"        // 小绿吃东西的动画
  | "celebrating"   // 达标庆祝动画（跳跃+撒花）
  | "sleepy";       // 休息/无精打采（用户偷懒时）
```

状态触发规则：
- 用户记录运动 → `"exercising"` 持续 5 秒
- 用户记录饮食 → `"eating"` 持续 3 秒
- 达成每日目标 → `"celebrating"` 持续 8 秒
- 连续 2 天未互动 → `"sleepy"` 作为 idle 替代

---

### 模块六：游戏化激励系统

#### 经验值 (EXP) 系统

| 行为 | EXP | 说明 |
|------|-----|------|
| 记录一餐 | +5 | 每日最多 4 餐 = 20 |
| 完成训练 | +20 | 完成当日训练计划 |
| 记录体重 | +5 | 每日最多 1 次 |
| 记录饮水 | +2 | 每次记录 |
| 连续打卡 | +N*5 | 第 N 天额外加 N*5 |

等级设计：
```
Lv.1  新手      0 - 99 EXP
Lv.2  入门      100 - 299
Lv.3  坚持者    300 - 599
Lv.4  自律达人  600 - 999
Lv.5  健身达人  1000 - 1999
Lv.6  铁人      2000 - 3999
Lv.7  传奇      4000+
```

#### 徽章系统

| 徽章 | 条件 | 图标建议 |
|------|------|---------|
| 健身入门 | 完成首次训练 | 哑铃 |
| 营养师 | 首次记录饮食 | 苹果 |
| 毅力之星 | 连续 7 天打卡 | 星星 |
| 铁人意志 | 连续 30 天打卡 | 钻石 |
| 百炼成钢 | 累计训练 100 次 | 奖杯 |
| 蜕变成功 | 达成体重目标 | 蝴蝶 |
| 千磅俱乐部 | 三大项合计 1000 磅 | 皇冠 |
| 完美一天 | 热量 + 蛋白质 + 训练全达标 | 太阳 |
| 跨月坚持 | 连续 3 个月活跃 | 火焰 |

#### 小绿状态联动

| 用户行为 | 小绿表现 |
|---------|---------|
| 坚持训练（连续 3+ 天）| 走动速度 +20%，频率更高 |
| 偷懒（2 天未互动）| 走动变慢，偶尔停下来叹气 |
| 达成每日目标 | 跳跃庆祝动画 |
| 达成体重里程碑 | 解锁新皮肤/特效 |
| 连续 30 天 | 小绿获得闪光特效 |

---

## 五、技术实现要点

### 与现有系统的集成

| 组件 | 集成方式 |
|------|---------|
| fitness-nutrition skill | FitCoach SKILL.md 直接引用其 wger/USDA 查询命令和 body_calc.py |
| vision_tools | 食物拍照时调用 `vision_analyze_tool`，传入食物分析专用 prompt |
| memory_tool | 用户偏好和身体数据也写入 memory（作为对话上下文） |
| cron jobs | 通过 `cron/jobs.py` 的 `create_job` API 创建定时提醒 |
| 桌宠 gateway | 通过现有的 `gateway/platforms/api_server.py` 提供 HTTP API |
| 桌宠前端 | 新增 React 组件，通过 HTTP 调用后端 fitness API |

### 安全考虑

- 健身数据存储在 `~/.hermes/fitness/`，继承 hermes 现有的权限模型（0700 目录、0600 文件）
- 体重、体脂等敏感数据不发送到外部 API（仅用于本地计算）
- 食物照片仅在分析后丢弃，不持久存储
- Vision API 调用遵循 hermes 现有的 provider 路由和安全策略

### 性能考虑

- JSONL 格式用于饮食记录，支持追加写入，避免大文件读写
- 统计查询时按日期范围惰性加载文件
- 体重历史文件单一 JSONL，按日期排序，支持 tail 快速读取最新
- 训练计划 JSON 体积小，全量读写无性能问题

---

## 六、实施计划

### Phase 1: 数据基础 + 核心 Tool（1 周）

1. 创建 `tools/fitness_tool.py` — 全部 CRUD actions
2. 创建 `~/.hermes/fitness/` 存储结构
3. 编写 `skills/health/fitcoach/SKILL.md`
4. 单元测试：profile CRUD、meal/workout/weight 记录、stats 查询

### Phase 2: 主动提醒 + 智能教练（1 周）

1. 配置 cron jobs 提醒系统（早安/饮食/运动/总结/周报）
2. 实现训练计划生成逻辑
3. 实现食物拍照 → 识别 → 记录流程
4. 实现晚间总结和周报生成
5. 集成测试：完整的一天流程

### Phase 3: 桌宠 UI 集成（1 周）

1. FitnessDashboard 组件
2. FoodCapture 组件
3. WorkoutTracker 组件
4. PetCharacter 新状态动画
5. API 端点扩展

### Phase 4: 游戏化 + 打磨（1 周）

1. EXP / 等级 / 徽章系统
2. 小绿状态联动
3. 进度分析与计划自动调整
4. 用户测试与迭代

---

## 七、验证方式

1. **功能验证**：通过飞书/桌宠对话测试完整流程 — 设置目标 → 记录饮食 → 记录训练 → 查看统计
2. **Vision 验证**：上传 5+ 张不同类型的食物照片，检查热量估算（误差 < 30%）
3. **Cron 验证**：确认提醒按时推送，内容包含个性化数据
4. **UI 验证**：在桌宠中操作健身仪表板、食物记录、运动记录
5. **端到端测试**：模拟一周使用，验证周报、趋势图、连续打卡计数
6. **边界测试**：空数据场景、数据文件损坏恢复、跨天记录

---

## 八、未来扩展（Phase 5+）

| 方向 | 描述 | 优先级 |
|------|------|--------|
| Apple Health 集成 | 通过 Apple Health MCP Server 读取步数/心率/运动数据 | P1 |
| 语音记录 | "小绿，我刚吃了一碗牛肉面" → STT → 记录 | P1 |
| 运动姿态检测 | 摄像头 + MediaPipe 检测深蹲/俯卧撑动作质量 | P2 |
| 社交功能 | 与其他小绿用户对比进度、排行榜 | P2 |
| 智能食谱推荐 | 根据剩余热量配额 + 冰箱食材推荐食谱 | P2 |
| 睡眠追踪 | 整合睡眠数据优化恢复建议 | P3 |
| 情绪追踪 | 训练前后心情记录，分析运动对心情的影响 | P3 |
