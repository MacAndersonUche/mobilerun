"""Ells open_send no-op skip + last-resort force-stop restart + IME re-ensure.

Evidence:
  task_4080446a03539735 — open_send on Ells tree stayed 2015 (no Direct sheet)
  until same-step×3 fail after 5 good cards.
  task_1da13e7453bcc4d4 — Go Public / lost-deck loops; restart instead of fail.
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
    assert a1["action"] == "tap"
    assert st["yubo_card"]["open_send_tries"] == 1
    assert st["yubo_card"]["card"] == "Ells"
    # Still on deck — retry (try 2)
    a2 = _p(tree, st)
    assert a2["fastpath_step"] == "yubo_card_open_send"
    assert st["yubo_card"]["open_send_tries"] == MAX_OPEN_SEND_TRIES
    assert "retry" in (a2.get("reason") or "").lower()
    # Third plan: skip swipe, not sent
    a3 = _p(tree, st)
    assert a3["fastpath_step"] == "yubo_card_skip_open_send"
    assert a3["action"] == "swipe"
    assert a3["x2"] > a3["x1"]
    assert st["yubo_card"]["sent"] == 0
    assert int(st["yubo_card"].get("unconfirmed") or 0) >= 1
    assert st["bulk_message_new"]["skipped_n"] >= 1
    # Next card can still be messaged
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


def test_last_resort_restart_ladder_and_ime_flag():
    st = _lib()
    yc = st.setdefault("yubo_card", {"sent": 3, "cards": 5, "phase": "open"})
    a0 = begin_yubo_last_resort_restart(yc, st, reason="same step x3")
    assert a0 is not None
    assert a0["action"] == "force_stop"
    assert a0["fastpath_step"] == "yubo_card_force_stop"
    assert a0.get("package") == PKG
    assert yc["restarts"] == 1
    assert st.get("ime_ensured") is False
    # After force_stop executed → relaunch
    a1 = _p(_deck(), st)
    assert a1["fastpath_step"] == "yubo_card_relaunch"
    assert a1["action"] == "open_app"
    assert a1.get("open_mode") == "launch_intent"
    # Settle
    a2 = _p(_deck(), st)
    assert a2["fastpath_step"] == "yubo_card_restart_settle"
    assert a2["action"] == "wait"
    # Re-ensure Portal IME with full picker path flag
    a3 = _p(_deck(), st)
    assert a3["fastpath_step"] == "yubo_card_reensure_ime"
    assert a3["action"] == "ensure_ime"
    assert a3.get("_yubo_portal_ime_full") is True
    # Clear stage → normal open_send on deck
    a4 = _p(_deck("Sam"), st)
    assert a4["fastpath_step"] == "yubo_card_open_send"
    assert "Sam" in (a4.get("reason") or "")
    assert st.get("ime_ensured") is True
    assert st.get("yubo_ime_active") is True
    # Sent count preserved across restart
    assert yc["sent"] == 3


def test_restart_budget_then_fail_on_lost_deck():
    st = _lib()
    yc = st.setdefault("yubo_card", {"sent": 0, "cards": 0, "phase": "open"})
    # Exhaust restarts
    for i in range(MAX_RESTARTS):
        a = begin_yubo_last_resort_restart(yc, st, reason=f"test {i}")
        assert a is not None
        # Drain ladder so next begin can run
        yc["restart_stage"] = ""
    assert yubo_restarts_remaining(yc) == 0
    assert begin_yubo_last_resort_restart(yc, st, reason="nope") is None
    # Lost-deck path fails cleanly after budget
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
    assert "restarts" in (a.get("reason") or "").lower()


def test_lost_deck_triggers_restart_before_fail():
    st = _lib()
    yc = st.setdefault(
        "yubo_card",
        {"sent": 1, "cards": 2, "phase": "open", "open_settle_done": True},
    )
    yc["recover"] = MAX_RECOVER
    blank = (
        '<hierarchy packages="co.yellw.yellowapp" mode="compact">'
        '<n t="Go Public" xy="200,500" b="42,470,360,540"/>'
        "</hierarchy>"
    )
    a = _p(blank, st)
    assert a["action"] == "force_stop"
    assert a["fastpath_step"] == "yubo_card_force_stop"
    assert yc["restarts"] == 1


def test_execute_reensure_ime_uses_full_portal_path(monkeypatch):
    calls = []

    def fake_ensure(device_id, call_device, action):
        calls.append("full")
        action["_yubo_ime_via"] = "picker"
        action["_yubo_ime_selected"] = True

    monkeypatch.setattr("backend.cloud_agent._ensure_yubo_portal_ime", fake_ensure)
    monkeypatch.setattr(
        "backend.cloud_agent.call_device",
        MagicMock(),
        raising=False,
    )
    # execute_action imports call_device inside — patch device_rpc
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
    assert "Portal" in msg or "picker" in msg.lower() or "MacAuto" in msg


def test_execute_force_stop_calls_device(monkeypatch):
    import backend.device_rpc as rpc

    seen = []

    def fake_call(device_id, command, params=None, timeout_s=10):
        seen.append((command, params))
        return {"ok": True, "package": PKG}

    monkeypatch.setattr(rpc, "call_device", fake_call)
    msg = execute_action(
        "dev1",
        {
            "action": "force_stop",
            "package": PKG,
            "app": "Yubo",
            "fastpath_step": "yubo_card_force_stop",
        },
    )
    assert seen and seen[0][0] == "force_stop"
    assert PKG in msg


def test_deck_tab_xy_unchanged():
    assert DECK_TAB_XY == (140, 2194)
