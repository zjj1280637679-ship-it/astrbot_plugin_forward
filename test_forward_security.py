from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

PLUGIN_DIR = Path(__file__).resolve().parent
PLUGINS_PARENT = PLUGIN_DIR.parent
ASTRBOT_CORE = PLUGIN_DIR.parents[2]
for p in (str(ASTRBOT_CORE), str(PLUGINS_PARENT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from astrbot.api.message_components import Plain, Reply  # noqa: E402
from astrbot_plugin_forward import main as fwd  # noqa: E402


class _FakeBot:
    def __init__(self, groups: list[str]):
        self._groups = [{"group_id": int(g), "group_name": f"群{g}"} for g in groups]

    async def get_group_list(self):
        return list(self._groups)


class _FakeContext:
    def __init__(self, groups: list[str]):
        self._bot = _FakeBot(groups)
        self.sent: list[tuple[str, object]] = []

    def get_platform_inst(self, _pid: str):
        return SimpleNamespace(bot=self._bot)

    async def send_message(self, session, chain):
        self.sent.append((str(session), chain))
        return True


class _FakeEvent:
    def __init__(
        self,
        msgs,
        *,
        group: str = "1001",
        admin: bool = False,
        platform_name: str = "aiocqhttp",
        sender: str = "20001",
    ):
        self._msgs = msgs
        self._group = group
        self._admin = admin
        self._platform_name = platform_name
        self._sender = sender

    def get_messages(self):
        return self._msgs

    def get_group_id(self):
        return self._group

    def get_platform_id(self):
        return "qq_napcat"

    def get_platform_name(self):
        return self._platform_name

    def get_self_id(self):
        return "10000"

    def get_sender_id(self):
        return self._sender

    def is_admin(self):
        return self._admin


def _make_plugin(tmp_dir: str, groups=("1001", "1002", "1003", "1004"), **cfg):
    base = {
        "enabled": True,
        "enable_llm_tool": True,
        "enable_command": True,
        "admin_only_broadcast": True,
        "non_admin_max_targets": 1,
        "broadcast_scope": "allowlist",
        "group_allowlist": ["1001", "1002", "1003"],
        "group_denylist": ["1004"],
        "max_fanout": 20,
        "max_hop": 1,
        "send_interval_ms": 0,
        "broadcast_cooldown_seconds": 0,
        "dedup_ttl_seconds": 600,
        "per_send_timeout_seconds": 5,
        "sender_window_seconds": 60,
        "sender_max_in_window": 10,
    }
    base.update(cfg)
    ctx = _FakeContext(list(groups))
    plugin = fwd.ForwardPlugin(ctx, base)
    plugin._state_path = Path(tmp_dir) / "forward_state.json"
    plugin._state = {"records": [], "sender_hits": {}}
    return plugin, ctx


class TestForwardSecurity(unittest.TestCase):
    def test_01_non_admin_broadcast_bypass_blocked_and_single_target_allowed(self):
        with tempfile.TemporaryDirectory() as tmp:
            plugin, _ = _make_plugin(tmp)
            reply = [Reply(id="1", chain=[Plain("一段普通技术分享内容")])]

            # 1. Non-admin scope=all -> blocked
            r_all = json.loads(
                asyncio.run(plugin._do_forward(_FakeEvent(reply, admin=False), "quoted", "all"))
            )
            self.assertEqual(r_all["error"], fwd.E_PERMISSION_DENIED)

            # 2. Non-admin scope=except -> blocked (closes bypass!)
            r_exc = json.loads(
                asyncio.run(
                    plugin._do_forward(
                        _FakeEvent(reply, admin=False), "quoted", "except", "1001"
                    )
                )
            )
            self.assertEqual(r_exc["error"], fwd.E_PERMISSION_DENIED)

            # 3. Non-admin scope=only with 2 targets (> non_admin_max_targets=1) -> blocked
            r_multi = json.loads(
                asyncio.run(
                    plugin._do_forward(
                        _FakeEvent(reply, admin=False), "quoted", "only", "1002,1003"
                    )
                )
            )
            self.assertEqual(r_multi["error"], fwd.E_PERMISSION_DENIED)

            # 4. Non-admin scope=only with 1 allowed target -> ALLOWED (Gate 0!)
            r_one = json.loads(
                asyncio.run(
                    plugin._do_forward(
                        _FakeEvent(reply, admin=False), "quoted", "only", "1002"
                    )
                )
            )
            self.assertTrue(r_one["ok"], f"single-target non-admin forward should pass: {r_one}")
            self.assertEqual(r_one["sent"], ["1002"])

            # 5. Non-admin scope=here -> ALLOWED
            reply2 = [Reply(id="2", chain=[Plain("另一条本群消息")])]
            r_here = json.loads(
                asyncio.run(plugin._do_forward(_FakeEvent(reply2, admin=False), "quoted", "here"))
            )
            self.assertTrue(r_here["ok"])
            self.assertEqual(r_here["sent"], ["1001"])

    def test_02_list_targets_redacts_blocked_groups_for_non_admin(self):
        with tempfile.TemporaryDirectory() as tmp:
            plugin, _ = _make_plugin(tmp)
            # Non-admin must NOT see denylisted group 1004 or its block reason
            res_user = json.loads(
                asyncio.run(plugin.list_forward_targets(_FakeEvent([], admin=False)))
            )
            user_ids = {g["id"] for g in res_user["groups"]}
            self.assertEqual(user_ids, {"1001", "1002", "1003"})
            self.assertNotIn("1004", user_ids)

            # Admin sees full snapshot including denylisted 1004
            res_admin = json.loads(
                asyncio.run(plugin.list_forward_targets(_FakeEvent([], admin=True)))
            )
            admin_ids = {g["id"] for g in res_admin["groups"]}
            self.assertEqual(admin_ids, {"1001", "1002", "1003", "1004"})

    def test_03_hop_depth_no_false_positive_but_blocks_reworded_bounce(self):
        with tempfile.TemporaryDirectory() as tmp:
            plugin, _ = _make_plugin(tmp, max_hop=0)
            ev1 = _FakeEvent(
                [Reply(id="10", chain=[Plain("明天下午三点开项目评审会，请大家准时参加")])],
                group="1001",
                admin=True,
            )
            r1 = json.loads(asyncio.run(plugin._do_forward(ev1, "quoted", "all")))
            self.assertTrue(r1["ok"])

            # Completely unrelated message from target group 1002 -> MUST SUCCEED
            ev_unrelated = _FakeEvent(
                [Reply(id="11", chain=[Plain("今天中午食堂有红烧肉")])],
                group="1002",
                admin=True,
            )
            r_unrel = json.loads(asyncio.run(plugin._do_forward(ev_unrelated, "quoted", "all")))
            self.assertTrue(r_unrel["ok"], f"unrelated msg should not hit hop limit: {r_unrel}")

            # Lightly reworded bounce-back from group 1002 -> MUST HIT E_HOP_LIMIT
            ev_reword = _FakeEvent(
                [Reply(id="12", chain=[Plain("转发：明天下午三点开项目评审会，请大家准时参加！")])],
                group="1002",
                admin=True,
            )
            r_bounce = json.loads(asyncio.run(plugin._do_forward(ev_reword, "quoted", "all")))
            self.assertEqual(r_bounce["error"], fwd.E_HOP_LIMIT)

    def test_04_napcat_qr_platform_supported_and_telegram_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            plugin, _ = _make_plugin(tmp)
            ev_qr = _FakeEvent(
                [Reply(id="20", chain=[Plain("测试 napcat_qr 适配")])],
                group="1001",
                admin=True,
                platform_name="napcat_qr",
            )
            r_qr = json.loads(asyncio.run(plugin._do_forward(ev_qr, "quoted", "only", "1002")))
            self.assertTrue(r_qr["ok"])

            ev_tg = _FakeEvent(
                [Reply(id="21", chain=[Plain("测试 telegram")])],
                group="1001",
                admin=True,
                platform_name="telegram",
            )
            r_tg = json.loads(asyncio.run(plugin._do_forward(ev_tg, "quoted", "only", "1002")))
            self.assertEqual(r_tg["error"], fwd.E_UNSUPPORTED_PLATFORM)

    def test_05_startup_in_flight_recovery_and_concurrent_atomic_save(self):
        import time as _time

        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "forward_state.json"
            msg_chain = [Plain("崩溃前正在发送的消息")]
            fp = fwd._fingerprint(msg_chain)
            state_path.write_text(
                json.dumps(
                    {
                        "records": [
                            {
                                "fp": fp,
                                "anchors": [],
                                "norm_text": fwd._normalize_lineage_text("崩溃前正在发送的消息"),
                                "epoch": "deadbeef",
                                "targets": ["1002"],
                                "scope": "only",
                                "t0": _time.time(),
                                "ttl": 600,
                                "depth": 0,
                                "state": "IN_FLIGHT",
                            }
                        ],
                        "sender_hits": {},
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            # 1. Startup _load_state migrates lingering IN_FLIGHT -> INTERRUPTED while preserving dedup
            plugin, _ = _make_plugin(tmp)
            plugin._state_path = state_path
            plugin._state = plugin._load_state()
            self.assertEqual(plugin._state["records"][0]["state"], "INTERRUPTED")

            ev_dup = _FakeEvent([Reply(id="30", chain=msg_chain)], group="1001", admin=True)
            r_dup = json.loads(asyncio.run(plugin._do_forward(ev_dup, "quoted", "only", "1002")))
            self.assertEqual(r_dup["error"], fwd.E_DUPLICATE)
            self.assertEqual(r_dup["state"], "INTERRUPTED")

            # 2. Concurrent async atomic saves use unique .tmp filenames with zero collisions
            async def _hammer_saves():
                await asyncio.gather(*(plugin._save_state_async() for _ in range(8)))

            asyncio.run(_hammer_saves())
            loaded = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertEqual(loaded["records"][0]["state"], "INTERRUPTED")
            leftover_tmps = list(Path(tmp).glob("*.tmp"))
            self.assertEqual(leftover_tmps, [])


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(TestForwardSecurity)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)
