<div align="center">

<img src="https://raw.githubusercontent.com/zjj1280637679-ship-it/astrbot_plugin_forward/main/logo.png" width="116" height="116" alt="帮我转发一下 Logo" />

# 📨 帮我转发一下 (`astrbot_plugin_forward`)

**防广播风暴的 AI 群聊引用转发引擎：原样保真透传图文与 B 站分享卡 · 严格群号契约 · 8 重去重/血缘/冷却/扇出守卫**

[![Version](https://img.shields.io/badge/version-v1.1.0-3b82f6?style=flat-square)](https://github.com/zjj1280637679-ship-it/astrbot_plugin_forward)
[![AstrBot](https://img.shields.io/badge/AstrBot-%3E%3D4.26.7-10b981?style=flat-square)](https://github.com/AstrBotDevs/AstrBot)
[![Platform](https://img.shields.io/badge/Platform-aiocqhttp%20%2F%20OneBot%20v11-8b5cf6?style=flat-square)](https://github.com/zjj1280637679-ship-it/astrbot_plugin_forward)
[![LLM Tools](https://img.shields.io/badge/LLM%20Tools-2%20精准槽位-f59e0b?style=flat-square)](#工具与指令速查)
[![License](https://img.shields.io/badge/License-MIT-64748b?style=flat-square)](LICENSE)

</div>

---

## 为什么要做「帮我转发一下」？

在多群场景里让机器人转发一条文字、图片或 B 站小程序分享卡片，看似简单，实机上全是暗雷：
1. **名称模糊匹配误发不可撤销**：群名相近时猜错目标群，撤回窗口只有 ~2 分钟，一旦发错就是社死现场；
2. **指令误当正文发出去**：用户引用一条消息后说“帮我发到测试群”，模型传错参数就会把“帮我发到测试群”这 7 个字广播到所有群；
3. **广播风暴与无限回声循环**：多群转发缺乏去重指纹、URL/BV 锚点与血缘深度限制时，极易引发刷屏与死循环。

**帮我转发一下 v1.1.0** 把所有价值做在**编排守卫层**：**永不自动转发**、**原样透传零载荷重建**、**AI 先查实时群表再传精确群号**、**`return` 静默回执由 AI 自然转述**，并经真机实测与 20+ 条形式化不变式单测验证。

---

## 核心架构与 8 重防风暴守卫

```mermaid
flowchart LR
    U["用户引用消息 + 指令"] --> AI["主 AI / /转发 命令"]
    AI -->|Step 1: 实时查表| T1["list_forward_targets()<br/>群名 ↔ 群号 + 可投递状态"]
    T1 -->|Step 2: 精确群号| T2["forward_message(source, scope, group_ids)"]
    T2 --> G["编排守卫层<br/>G2 指纹+锚点去重 · G3 冷却<br/>G4 扇出上限 · G6 管理员鉴权 · G8 血缘深度"]
    G -->|拒绝| REJ["结构化中文错误码<br/>(零幽灵记录)"]
    G -->|放行 · 先占位后投递| SEND["原样透传 MessageChain<br/>MessageSession(GroupMessage)"]
    SEND --> REC["三值回执: SENT / FAILED / UNKNOWN<br/>(return 给 AI，不刷硬回执)"]
```

### 核心契约：`group_ids` 只收精确群号

```text
用户："转发到技术交流群"
  ↓
AI ① list_forward_targets()        → 拿到实时「群名 ↔ 群号」对照表
AI ② 表里将「技术交流群」翻成 123456789  → 语义消歧由 AI 负责（歧义时反问用户）
AI ③ forward_message(scope="only", group_ids="123456789")
  ↓
插件 只校验精确数字群号（在列表内 / 可投递），绝不做模糊名称猜测
```

---

## 工具与指令速查

### 1. LLM 工具（`return str`，不刷硬回执）

| 工具 | 作用 |
|---|---|
| `list_forward_targets()` | 实时读取「群名 ↔ 群号」对照表（含 `available` / `reason`） |
| `forward_message(source, scope, group_ids)` | 按策略执行受控转发，返回 `SENT`/`FAILED`/`UNKNOWN` 三值回执给 AI 转述 |

- **四种策略（`scope`）**：`all`（全体可投群，自动排除来源群）、`only`（白名单）、`except`（黑名单）、`here`（本群），同时兼容中文别名「全体 / 白名单 / 黑名单 / 本群」；
- **`source` 防误发护栏**：默认 `source="quoted"`；若传入 `source="current"` 但消息带有引用且当前正文为短指令，插件自动拒绝执行并提示改用 `quoted`，杜绝把用户指令本身转发出去。

### 2. 手动聊天指令

```text
/转发 <all|only|except|here> [群号1,群号2,...]
```

---

## 编排守卫与关键配置

| 守卫 | 作用 | 对应配置键（默认值） |
|---|---|---|
| **G2 去重** | 内容指纹 + URL/BV 号锚点双重去重，改写措辞仍拦截 | `dedup_ttl_seconds` (`600`) |
| **G8 血缘深度** | 不依赖指纹的终止性保证，彻底阻断多跳循环 | `max_hop` (`1`) |
| **G3 冷却** | 两次广播之间的最小间隔，被拒不留幽灵记录 | `broadcast_cooldown_seconds` (`60`) |
| **G4 扇出上限** | 单次广播最大目标群数量 | `max_fanout` (`20`) |
| **G6 权限与范围** | 默认收窄目标集，广播全部群强制管理员权限 | `broadcast_scope` (`allowlist`) |
| **I8/T4 三值回执** | 每个目标严格汇报 `SENT` / `FAILED` / `UNKNOWN`，不允许静默消失 | 强制开启 |

> ⚠️ **内容拦截边界声明**：内置内容拦截为规则层（关键词 / 链接数 / @数 / 长度），用于阻挡明显广告刷屏，不宣称具备通用语义审核能力。

---

## 安全设计与架构边界

- **永不自动触发**：仅由 AI 工具调用或管理员显式指令触发，从结构上消灭无监督广播；
- **原样保真零重建**：经 OneBot v11 真机验收，`com.tencent.miniapp_01` 等 B 站分享卡片直接通过 `MessageSession(GroupMessage)` 原样透传，叶子字段 100% 一致；
- **零密钥与隐私隔离**：插件内不保存任何 API Key / Base URL，不复用带 `rkey` 的临时图片 URL；
- 完整设计契约与安全边界见 [TECH_SPEC.md](TECH_SPEC.md)。

---

## 安装与测试

```text
https://github.com/zjj1280637679-ship-it/astrbot_plugin_forward
```

> 仅支持 `aiocqhttp`（OneBot v11）。

运行全套不变式单元测试：

```bash
python -m pytest tests -q
```

## 开源许可

[MIT License](LICENSE)
