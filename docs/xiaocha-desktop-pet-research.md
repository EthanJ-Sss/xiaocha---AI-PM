# 小茶桌宠 — Mac 桌面应用调研报告

## 需求

将小茶从 web dashboard 插件升级为 **Mac 原生桌宠应用**：
- 角色在桌面上自由走动（透明窗口 overlay）
- 桌面上直接对话（气泡 / 弹出面板）
- 与现有小茶后端集成（LLM 流式 + TTS + 记忆系统）

---

## 一、对标项目全景

### Tier 1：高度相关 — AI + 桌宠 + 桌面走动

| 项目 | Stars | 技术栈 | 平台 | 亮点 | 局限 |
|------|-------|--------|------|------|------|
| [**Agentic-Desktop-Pet**](https://github.com/jihe520/Agentic-Desktop-Pet) | ~2k | Godot 4 + Python FastAPI | Win/Mac/Linux | LLM + 记忆(Cognee) + 情感引擎 + RPG 属性 + Claude Code 集成 | Godot 打包体积较大；仍在早期 |
| [**DyberPet**](https://github.com/ChaozhongLiu/DyberPet) | ~4k | PySide6 (Qt) | Win/Mac | LLM 集成 + 环境感知(检测当前 app) + 长期记忆 + 背包/金币系统 + 丰富动画 | Python 打包体积大；macOS 兼容性需额外调试 |
| [**CodeWalkers**](https://github.com/you-want/CodeWalkers) | 新项目 | Tauri V2 + React | Win/Mac/Linux | 像素角色桌面走动 + AI 编程助手(Copilot/Gemini CLI) + 思考气泡 + 60fps 透明 overlay | 偏编程辅助，不是通用聊天 |
| [**AI Mac Pet**](https://github.com/chengyixu/ai_mac_pet) | - | Electron | Mac | AI 视觉（截屏 + 理解屏幕内容）+ 多角色 + 无需编程自定义角色 | Electron 体积大(~150MB) |

### Tier 2：桌宠框架 — 桌面走动/互动（无 AI）

| 项目 | Stars | 技术栈 | 平台 | 亮点 | 局限 |
|------|-------|--------|------|------|------|
| [**WindowPet**](https://github.com/SeakMengs/WindowPet) | ~1.5k | Tauri + React | Win/Mac/Linux | 多角色 overlay + 透明窗口 + 爬行/跳跃动画 + 有 [CrabNebula 官方教程](https://crabnebula.dev/blog/building-a-desktop-pet-with-tauri/) | 无 AI/聊天功能 |
| [**BongoCat**](https://github.com/ayangweb/BongoCat) | ~5k | Tauri V2 | Win/Mac/Linux | 跨平台 + 实时键鼠互动 + 高性能 | 只是键鼠跟随动画，无走动/AI |
| [**pet-therapy**](https://github.com/geeknees/pet-therapy) | ~500 | Swift / SwiftUI | macOS only | 纯原生 macOS + 多种宠物 + 桌面走动 | Swift only，无 AI/聊天 |
| [**Cat (mmar)**](https://github.com/mmar/Cat) | - | Swift + SpriteKit | macOS only | 猫跟随鼠标 + GameplayKit 行为树 | 极简，单一行为 |
| [**Shijima-Qt**](https://github.com/pixelomer/Shijima-Qt) | - | Qt6/C++ | Win/Mac/Linux | Shimeji 兼容 + 丰富的 XML 动画定义 | 无 AI |

### Tier 3：AI Agent 桌面状态展示（无走动）

| 项目 | Stars | 技术栈 | 平台 | 亮点 | 局限 |
|------|-------|--------|------|------|------|
| [**OpenPets**](https://github.com/alterhq/openpets) | 新项目 | Swift (macOS native) | macOS only | MCP 协议 + 多 Agent 共享一个桌宠 + Codex Pets 兼容 + 消息气泡 | 不走动，静态 overlay；无 LLM 对话 |
| [**Peon Pet**](https://github.com/PeonPing/peon-pet) | 新项目 | Electron + Three.js | macOS | Claude Code 事件驱动 sprite 动画 + 状态反映 | 不走动，固定在角落 |

---

## 二、技术栈对比

| 技术栈 | 包体积 | 性能 | macOS 原生感 | 开发效率 | 代表项目 |
|--------|--------|------|-------------|---------|---------|
| **Tauri V2 + React** | ~5MB | 高(WKWebView) | 中-高 | 高(Web 前端 + Rust 后端) | WindowPet, CodeWalkers, BongoCat |
| **Swift + SwiftUI** | ~2MB | 最高 | 最高 | 中(需 Swift 经验) | pet-therapy, OpenPets, Cat |
| **Electron** | ~150MB | 低-中 | 低 | 最高(纯 Web) | Vixie, AI Mac Pet, Peon Pet |
| **Godot 4** | ~30MB | 中 | 低 | 中(GDScript) | Agentic-Desktop-Pet |
| **PySide6 (Qt)** | ~80MB | 中 | 中 | 中(Python) | DyberPet |

---

## 三、推荐方案：Tauri V2 + React

### 为什么选 Tauri V2

1. **包体积 ~5MB**（vs Electron 150MB），用系统 WKWebView 而非 bundled Chromium
2. **透明窗口 + Always-on-top** 已验证可用（WindowPet、CodeWalkers 都基于此）
3. **macOS click-through** 原生支持 — 透明像素自动穿透点击
4. **Rust 后端** — 可直接调用系统 API、WebSocket 连接、进程管理
5. **React 前端** — 复用现有 SVG 角色 + CSS 动画 + 聊天 UI 的代码
6. **CrabNebula 官方教程** 详细记录了桌宠的 Tauri 实现方式
7. **跨平台** — macOS 优先，后续可扩展 Windows/Linux

### 为什么不选其他

| 方案 | 不选原因 |
|------|---------|
| Swift 原生 | 团队无 Swift 经验；无法复用现有 Web 代码 |
| Electron | 150MB 包体积；内存占用高；对桌宠过重 |
| Godot | 打包体积大；学习成本高；与 hermes-agent 集成不如 Web 方便 |
| PySide6 | 打包体积大；macOS 兼容性问题多 |

### 对标项目

**主要对标：WindowPet + CodeWalkers**
- WindowPet 的透明 overlay + 角色走动 + Tauri 架构
- CodeWalkers 的 AI 集成 + 思考气泡 + 对话面板

**参考学习：DyberPet**
- 动画状态机设计（idle/walk/sit/drag/talk）
- 环境感知系统

---

## 四、功能规划

### MVP（第一阶段）

| 功能 | 描述 | 参考项目 |
|------|------|---------|
| 透明 overlay 窗口 | 全屏透明 + always-on-top + 鼠标穿透 | WindowPet |
| 角色桌面走动 | idle(站立) -> walk(随机方向走动) -> idle 循环 | WindowPet, DyberPet |
| 屏幕边界检测 | 不走出屏幕，到边界自动转向 | WindowPet |
| 点击唤起对话 | 点击角色弹出气泡/对话框 | CodeWalkers |
| WebSocket 对话 | 连接 hermes-agent 后端，流式 LLM 回复 | 复用现有 api.py |
| 语音播放 | TTS 音频播放 | 复用现有 AudioPlayer |
| 状态动画 | idle/walking/thinking/speaking 四种状态 | 复用现有 SVG + CSS |
| 可拖拽 | 鼠标拖拽角色到任意位置 | DyberPet, WindowPet |

### 第二阶段（进阶）

| 功能 | 描述 |
|------|------|
| 屏幕边缘停靠 | 走到任务栏/Dock 附近时坐下 |
| 主动消息 | hermes cron job 推送消息时，角色主动弹气泡 |
| 表情系统 | 根据对话内容切换表情（开心/困惑/生气） |
| 系统托盘 | 菜单栏图标 + 退出/设置/显示隐藏 |
| 多角色皮肤 | 可切换不同角色外观 |

### 第三阶段（未来）

| 功能 | 描述 |
|------|------|
| 屏幕感知 | 截屏 + AI 理解当前屏幕内容 |
| 语音输入 | 麦克风 -> STT -> 对话 |
| 物理交互 | 重力效果、窗口边缘攀爬 |
| MCP 集成 | 暴露 MCP tools，让其他 AI agent 也能控制桌宠 |

---

## 五、技术架构设计

```
┌─────────────────────────────────────────────────┐
│                  Tauri V2 App                    │
│                                                 │
│  ┌──────────────────────────────────────────┐   │
│  │           React Frontend (WebView)        │   │
│  │                                           │   │
│  │  ┌─────────┐  ┌──────────┐  ┌─────────┐ │   │
│  │  │ SVG 角色 │  │ 对话气泡  │  │ 聊天面板 │ │   │
│  │  │ + CSS   │  │          │  │ (可折叠) │ │   │
│  │  │ 动画    │  │          │  │         │ │   │
│  │  └────┬────┘  └────┬─────┘  └────┬────┘ │   │
│  │       │            │             │       │   │
│  │  ┌────▼────────────▼─────────────▼────┐  │   │
│  │  │        State Manager (React)        │  │   │
│  │  │  position / status / messages       │  │   │
│  │  └────────────────┬───────────────────┘  │   │
│  └───────────────────┼──────────────────────┘   │
│                      │ Tauri IPC                 │
│  ┌───────────────────▼──────────────────────┐   │
│  │           Rust Backend                    │   │
│  │                                           │   │
│  │  ┌──────────┐  ┌──────────┐  ┌────────┐ │   │
│  │  │ 窗口管理  │  │ WebSocket│  │ 系统   │ │   │
│  │  │ 透明/置顶 │  │ Client   │  │ 托盘   │ │   │
│  │  │ 穿透     │  │ → hermes │  │        │ │   │
│  │  └──────────┘  └──────────┘  └────────┘ │   │
│  └──────────────────────────────────────────┘   │
└─────────────────────────────────────────────────┘
                        │
                   WebSocket
                        │
                        ▼
          ┌──────────────────────────┐
          │    hermes-agent 后端      │
          │                          │
          │  api.py (现有)            │
          │  - /ws WebSocket         │
          │  - LLM streaming         │
          │  - TTS generation        │
          │  - SKILL.md 人设         │
          │  - holographic 记忆      │
          └──────────────────────────┘
```

### 关键 Tauri 配置

```json
{
  "app": {
    "windows": [{
      "transparent": true,
      "decorations": false,
      "alwaysOnTop": true,
      "maximized": true,
      "skipTaskbar": true
    }]
  },
  "macOSPrivateApi": true
}
```

### 角色走动逻辑（React + requestAnimationFrame）

```
参考 CodeWalkers 的做法：
- 不把 position 放入 React state（避免每帧 re-render）
- 用 ref 直接操作 DOM transform
- requestAnimationFrame 驱动位置更新
- 状态机：idle(3-8s) → walk(随机方向, 2-5s) → idle → ...
```

---

## 六、项目结构

```
xiaocha-pet/
├── src-tauri/           # Rust 后端
│   ├── src/
│   │   ├── main.rs      # Tauri 入口 + 窗口配置
│   │   ├── ws_client.rs # WebSocket 连接 hermes-agent
│   │   └── tray.rs      # 系统托盘
│   ├── Cargo.toml
│   └── tauri.conf.json
├── src/                 # React 前端
│   ├── App.tsx          # 主组件
│   ├── Character.tsx    # SVG 角色（复用现有）
│   ├── ChatBubble.tsx   # 对话气泡
│   ├── ChatPanel.tsx    # 展开式聊天面板
│   ├── PetEngine.ts     # 走动引擎(rAF + 状态机)
│   ├── AudioPlayer.ts   # TTS 播放（复用现有）
│   └── styles.css       # 样式
├── package.json
└── README.md
```

---

## 七、资源链接汇总

### 对标项目
- [WindowPet](https://github.com/SeakMengs/WindowPet) — Tauri + React 桌宠 overlay
- [CodeWalkers](https://github.com/you-want/CodeWalkers) — Tauri V2 AI 编程桌宠
- [DyberPet](https://github.com/ChaozhongLiu/DyberPet) — PySide6 桌宠框架，功能最丰富
- [Agentic-Desktop-Pet](https://github.com/jihe520/Agentic-Desktop-Pet) — Godot 4 AI 桌宠
- [BongoCat](https://github.com/ayangweb/BongoCat) — Tauri V2 键鼠互动桌宠
- [OpenPets](https://github.com/alterhq/openpets) — macOS MCP 桌宠协议

### 教程/参考
- [Building a Desktop Pet with Tauri (CrabNebula)](https://crabnebula.dev/blog/building-a-desktop-pet-with-tauri/) — Tauri 桌宠官方教程
- [Building a macOS AI Companion Avatar (DEV)](https://dev.to/xadenai/giving-an-ai-a-body-building-a-desktop-companion-avatar-for-macos-5el9) — 架构对比分析
- [CodeWalkers 开发日志 (DEV)](https://dev.to/rain9/tired-of-boring-ai-assistants-i-built-a-desktop-pet-copilot-that-wanders-around-your-screen-and-52pg) — 透明窗口 + AI 集成实践

### 技术文档
- [Tauri V2 Window Customization](https://v2.tauri.app/learn/window-customization/) — 透明窗口配置
- [Tauri V2 Window API](https://v2.tauri.app/reference/javascript/api/namespacewindow/) — 窗口操作 API
