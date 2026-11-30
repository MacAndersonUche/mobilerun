"""Ells open_send no-op skip + last-resort restart (force_stop / Recents) + IME.

Evidence:
  task_4080446a03539735 — open_send on Ells tree stayed 2015 (no Direct sheet)
  until same-step×3 fail after 5 good cards.
  task_1da13e7453bcc4d4 — Go Public / lost-deck loops; restart instead of fail.
  Mac review #158: am force-stop lacks permission on non-root phone; old APK
  has no force_stop command — must fall back to Recents gesture close.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from backend.yubo_card_first_contact import (
    DECK_TAB_XY,
    MAX_OPEN_SEND_TRIES,
    MAX_RECOVER,
    MAX_RESTARTS,
    PKG,
    begin_yubo_last_resort_restart,
    plan_yubo_card_first_contact,
    yubo_restarts_remaining,
)
from backend.cloud_agent import execute_action

FIX = Path(__file__).parent / "fixtures" / "dm"
DECK = (FIX / "yubo_card_deck_chloe_r46.xml").read_text(encoding="utf-8")
DIRECT = (FIX / "yubo_card_direct_r46.xml").read_text(encoding="utf-8")
INSTR = "send 10 first contact messages on yubo"
MSG = "hey how are you"


def _deck(name: str = "Ells") -> str:
    """People card with CTA — sheet not open (Ells no-op case)."""
    return (
        '<hierarchy windows="1" nodes="6" partial="false" empty="false" '
        'mode="compact" packages="co.yellw.yellowapp">\n'
        f'<n t="{name}" cls="TextView" xy="100,1680" b="42,1643,200,1720"/>\n'
        '<n t="Send a message" cls="TextView" xy="210,2000" '
        'b="95,1974,428,2028"/>\n'
        "</hierarchy>\n"
    )


def _go_public() -> str:
    return (
        '<hierarchy packages="co.yellw.yellowapp" mode="compact">'
        '<n t="Go Public" xy="200,500" b="42,470,360,540"/>'
        "</hierarchy>"
    )


def _lib() -> dict:
    return {
        "opener_library": {
            "templates": [{"id": "n01", "text": MSG, "bucket": "any", "enabled": True}]
        }
    }


def _p(tree: str, st: dict, target: int = 10):
    return plan_yubo_card_first_contact(
        INSTR, tree, [], state=st, message=MSG, target=target
    )


def test_ells_open_send_noop_skips_after_two_tries():
    """task_4080446a03539735: two pill taps without Direct → swipe skip."""
    st = _lib()
    tree = _deck("Ells")
    a1 = _p(tree, st)
    assert a1["fastpath_step"] == "yubo_card_open_send"
    assert st["yubo_card"]["open_send_tries"] == 1
    a2 = _p(tree, st)
    assert a2["fastpath_step"] == "yubo_card_open_send"
    assert st["yubo_card"]["open_send_tries"] == MAX_OPEN_SEND_TRIES
    a3 = _p(tree, st)
    assert a3["fastpath_step"] == "yubo_card_skip_open_send"
    assert a3["action"] == "swipe"
    assert st["yubo_card"]["sent"] == 0
    assert int(st["yubo_card"].get("unconfirmed") or 0) >= 1
    a4 = _p(_deck("Chloe"), st)
    assert a4["fastpath_step"] == "yubo_card_open_send"
    assert "Chloe" in (a4.get("reason") or "")


def test_open_send_then_sheet_resets_tries():
    st = _lib()
    a = _p(_deck("Ells"), st)
    assert a["fastpath_step"] == "yubo_card_open_send"
    a = _p(DIRECT, st)
    if a["fastpath_step"] == "yubo_card_select_direct":
        a = _p(DIRECT, st)
    assert a["fastpath_step"] == "yubo_card_type"
    assert int(st["yubo_card"].get("open_send_tries") or 0) == 0


def test_restart_when_force_stop_ok_relaunches_then_ime():
    st = _lib()
    yc = st.setdefault("yubo_card", {"sent": 3, "cards": 5, "phase": "open"})
    a0 = begin_yubo_last_resort_restart(yc, st, reason="same step x3")
    assert a0["action"] == "force_stop"
    assert a0.get("_yubo_force_stop_soft") is True
    # Simulate successful force_stop execute
    yc["force_stop_ok"] = True
    a1 = _p(_deck(), st)
    assert a1["fastpath_step"] == "yubo_card_relaunch"
    assert a1.get("open_mode") == "launch_intent"
    a2 = _p(_deck(), st)
    assert a2["fastpath_step"] == "yubo_card_restart_settle"
    # settle → verify same tick with People deck tree → ensure_ime
    a3 = _p(_deck("Sam"), st)
    assert a3["fastpath_step"] == "yubo_card_reensure_ime"
    assert a3.get("_yubo_portal_ime_full") is True
    assert yc.get("restart_verified") is True
    a4 = _p(_deck("Sam"), st)
    assert a4["fastpath_step"] == "yubo_card_open_send"
    assert yc["sent"] == 3


def test_restart_force_stop_ok_false_uses_recents_gesture():
    """Non-root phone: force_stop ok=false → Home/Recents/swipe/Home/relaunch."""
    st = _lib()
    yc = st.setdefault("yubo_card", {"sent": 1, "cards": 2, "phase": "open"})
    begin_yubo_last_resort_restart(yc, st, reason="ok=false path")
    yc["force_stop_ok"] = False
    steps = []
    tree = _go_public()
    for _ in range(8):
        a = _p(tree, st)
        steps.append(a["fastpath_step"])
        if a["fastpath_step"] == "yubo_card_relaunch":
            break
    assert "yubo_card_restart_home" in steps
    assert "yubo_card_restart_recents" in steps
    assert "yubo_card_restart_dismiss" in steps
    assert "yubo_card_restart_home2" in steps
    assert steps[-1] == "yubo_card_relaunch"
    assert yc.get("restart_via") == "gesture"


def test_restart_unknown_command_treated_as_force_stop_fail(monkeypatch):
    """Old APK: unknown force_stop command → soft ok=false, no job kill."""
    import backend.device_rpc as rpc

    def boom(device_id, command, params=None, timeout_s=10):
        raise RuntimeError(f"Unknown command: {command}")

    monkeypatch.setattr(rpc, "call_device", boom)
    action = {
        "action": "force_stop",
        "package": PKG,
        "app": "Yubo",
        "fastpath_step": "yubo_card_force_stop",
        "_yubo_force_stop_soft": True,
    }
    msg = execute_action("dev1", action)
    assert "Recents" in msg or "skipped" in msg.lower()
    assert action.get("_force_stop", {}).get("ok") is False


def test_execute_force_stop_ok_false_does_not_raise(monkeypatch):
    import backend.device_rpc as rpc

    monkeypatch.setattr(
        rpc,
        "call_device",
        lambda *a, **k: {"ok": False, "package": PKG, "method": "am_force_stop"},
    )
    action = {
        "action": "force_stop",
        "package": PKG,
        "fastpath_step": "yubo_card_force_stop",
        "_yubo_force_stop_soft": True,
    }
    msg = execute_action("dev1", action)
    assert action.get("_force_stop_ok") is False
    assert "ok=false" in msg.lower() or "Recents" in msg


def test_restart_verify_fails_without_people_deck():
    st = _lib()
    yc = st.setdefault("yubo_card", {"sent": 0, "cards": 0, "phase": "open"})
    begin_yubo_last_resort_restart(yc, st, reason="verify fail")
    yc["force_stop_ok"] = True
    # relaunch
    assert _p(_go_public(), st)["fastpath_step"] == "yubo_card_relaunch"
    # settle
    assert _p(_go_public(), st)["fastpath_step"] == "yubo_card_restart_settle"
    # verify → deck_tab once
    a = _p(_go_public(), st)
    assert a["fastpath_step"] == "yubo_card_restart_deck_tab"
    # still no People → fail cleanly
    a = _p(_go_public(), st)
    assert a["action"] == "fail"
    assert a["fastpath_step"] == "yubo_card_restart_unverified"


def test_restart_budget_then_fail_on_lost_deck():
    st = _lib()
    yc = st.setdefault("yubo_card", {"sent": 0, "cards": 0, "phase": "open"})
    for i in range(MAX_RESTARTS):
        a = begin_yubo_last_resort_restart(yc, st, reason=f"test {i}")
        assert a is not None
        yc["restart_stage"] = ""
    assert yubo_restarts_remaining(yc) == 0
    yc["recover"] = MAX_RECOVER
    yc["open_settle_done"] = True
    blank = (
        '<hierarchy packages="co.yellw.yellowapp" mode="compact">'
        '<n t="Conversations" xy="200,400" b="40,380,360,420"/>'
        '<n t="Reactions" xy="200,600" b="40,580,360,640"/>'
        "</hierarchy>"
    )
    a = _p(blank, st)
    assert a["action"] == "fail"
    assert a["fastpath_step"] == "yubo_card_lost"


def test_lost_deck_triggers_restart_before_fail():
    st = _lib()
    yc = st.setdefault(
        "yubo_card",
        {"sent": 1, "cards": 2, "phase": "open", "open_settle_done": True},
    )
    yc["recover"] = MAX_RECOVER
    a = _p(_go_public(), st)
    assert a["action"] == "force_stop"
    assert yc["restarts"] == 1


def test_execute_reensure_ime_uses_full_portal_path(monkeypatch):
    calls = []

    def fake_ensure(device_id, call_device, action):
        calls.append("full")
        action["_yubo_ime_via"] = "picker"
        action["_yubo_ime_selected"] = True

    monkeypatch.setattr("backend.cloud_agent._ensure_yubo_portal_ime", fake_ensure)
    import backend.device_rpc as rpc

    monkeypatch.setattr(rpc, "call_device", MagicMock(return_value={"ok": True}))
    msg = execute_action(
        "dev1",
        {
            "action": "ensure_ime",
            "fastpath_step": "yubo_card_reensure_ime",
            "_yubo_portal_ime_full": True,
            "reason": "re-ensure",
        },
    )
    assert calls == ["full"]
    assert "Portal" in msg or "MacAuto" in msg


def test_execute_force_stop_ok_true(monkeypatch):
    import backend.device_rpc as rpc

    monkeypatch.setattr(
        rpc, "call_device", lambda *a, **k: {"ok": True, "package": PKG}
    )
    action = {
        "action": "force_stop",
        "package": PKG,
        "app": "Yubo",
        "fastpath_step": "yubo_card_force_stop",
    }
    msg = execute_action("dev1", action)
    assert action.get("_force_stop_ok") is True
    assert "ok" in msg.lower()


def test_deck_tab_xy_unchanged():
    assert DECK_TAB_XY == (140, 2194)
