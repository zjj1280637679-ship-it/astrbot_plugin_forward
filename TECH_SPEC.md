# TECH_SPEC — `astrbot_plugin_forward`（帮我转发一下）

## 1. 定位与 Non-Goals
- **核心定位**：面向 QQ（`aiocqhttp` / `napcat_qr`）的受控跨群转发与广播编排器，提供原子去重、血缘防环、冷却限流、内容过滤与三值投递回执。
- **Non-Goals**：不做自然语言群名模糊匹配（由 LLM 查 `list_targets` 映射数字群号）；永不自动触发转发；不做语义级内容审核。

## 2. 对外工具、命令与 Hook 契约
- **LLM Tool（1 个，0 新增）**：`qq_forward(action="send"|"list_targets", source="quoted"|"current", scope="all"|"only"|"except"|"here", group_ids="")`。
- **命令**：`/转发 <all|only|except|here> [群号,逗号分隔]`。
- **入站 Hook**：`_self_echo_guard`（S 守卫，阻断机器人自身广播回声进入 LLM 死循环）。

## 3. 硬边界（权限 / 隐私 / 血缘 / 防刷）
1. **分层广播权限与消极自由补偿**：
   - `admin_only_broadcast=true`（默认）时，非管理员严禁 `scope in ("all", "except")`（封堵反选绕过）；
   - 非管理员通过 `scope="only"` 跨群转发受 `non_admin_max_targets`（默认 `1`，可配）约束，保留合法单群定向转发自由并阻断多群广播绕过。
2. **跨群隐私裁剪**：`admin_only_broadcast=true` 时，非管理员调用 `list_targets` 仅返回 `available=true` 白名单群视图，不暴露黑名单/未开放外群群号与原因。
3. **内容绑定血缘（G8）**：`_hop_depth` 绑定 `fp` / `anchors` 并在来源群命中上跳目标集时叠加归一化正文包含/高相似度检测，既拦轻改写回弹环路，又确保目标群无关新消息 `0` 误伤。
4. **锁内原子与锁外限速**：`self._lock` 内原子完成血缘/去重/冷却/单用户频次/占位 `IN_FLIGHT`，锁外按 `send_interval_ms` 逐群带超时投递并输出三值回执（`sent`/`failed`/`unknown`）。

## 4. 可量化 SLO
- 非管理员越权多群广播（`all`/`except`/超额 `only`）拦截率：`100%`。
- 目标群无关新消息血缘误伤率：`0%`；同内容/轻改写回弹环路拦截率：`100%`。
- `list_targets` 对非管理员隐藏黑名单/未开放外群率：`100%`。

## 5. 补丁 vs 机制 ADR 与仓归属
- **ADR 决策**：
  - 保留轻量 JSON 状态文件（<10 KB）而不迁 SQLite/重队列；终态写入收回 `self._lock` 锁内并采用唯一 `.tmp`（含 PID + 随机后缀）经 `asyncio.to_thread` 异步原子替换，消除 Windows 并发写同一 `.tmp` 引发 `PermissionError` 隐患；
  - 启动 `_load_state()` 将崩溃遗留的 `IN_FLIGHT` 迁移为 `INTERRUPTED` 并保留 `fp`/`anchors` 直到 TTL 自然过期（**严禁直接删除**，守住崩溃后不重复轰炸已投递群的 at-most-once 不变量 I1，且绝不在运行期误杀在途任务）。
- **归属**：公开仓 `astrbot_plugin_forward` + 私有备份仓 `astrbot-plugins-assets`。
- **脱敏红线**：公开仓零真实 QQ 号/群号/本机路径/密钥；同步时严格排除 `data/`、`forward_state.json`、`__pycache__`。

## 6. 测试隔离契约
- 单测全部隔离 `_state_path` 至 `tempfile.TemporaryDirectory()`，严禁写入生产 `plugin_data/astrbot_plugin_forward/forward_state.json`；
- 使用 AstrBot venv `-B` 连续双跑 `test_official_audit.py` 与 `test_forward_security.py`（纯标准库 `unittest`，不依赖 `pytest`），验证生产目录零污染。
