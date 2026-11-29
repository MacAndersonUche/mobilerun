"""Yubo-only Portal IME switch; other apps keep a11y / user keyboard.

Mac confirmed: Facebook Dating breaks with Mobilerun Keyboard active;
Yubo Direct needs it (HoneyBoard → 'focus a text field'). Switch to Portal
IME only for Yubo input_text, restore HoneyBoard right after Yubo type/send
and at job end. Non-Yubo types restore first if Portal IME was left on.
"""

from __future__ import annotations

import pytest

from backend.cloud_agent import (
    _action_is_yubo,
    _ensure_yubo_portal_ime,
    _instruction_is_yubo,
    _restore_user_ime,
)


def test_action_and_instruction_yubo_detection():
    assert _action_is_yubo(
        {
            "planner": "yubo_card_fixed_first_contact_no_llm_handoff",
            "fastpath_step": "yubo_card_type",
        }
    )
    assert _action_is_yubo({"fastpath_step": "yubo_fixed_fc_type"})
    assert _action_is_yubo({"package": "co.yellw.yellowapp"})
    assert not _action_is_yubo(
        {"planner": "facebook_dating_fixed_first_contact_no_llm_handoff"}
    )
    assert not _action_is_yubo({"planner": "tagged_fixed"})
    assert _instruction_is_yubo("Yubo first contact 10 messages")
    assert not _instruction_is_yubo("Facebook Dating first contact")


def test_ensure_yubo_portal_ime_requires_selected():
    calls: list = []

    def call_device(device_id, command, params=None, timeout_s=5):
        calls.append(command)
        return {
            "ok": False,
            "selected": False,
            "needs_user": True,
            "previous": "com.samsung.android.honeyboard/.service.HoneyBoardService",
        }

    action: dict = {}
    with pytest.raises(RuntimeError, match="Mobilerun Keyboard"):
        _ensure_yubo_portal_ime("dev1", call_device, action)
    assert calls == ["ensure_ime"]


def test_ensure_yubo_portal_ime_ok_when_selected():
    def call_device(device_id, command, params=None, timeout_s=5):
        return {"ok": True, "selected": True, "already": True}

    action: dict = {}
    _ensure_yubo_portal_ime("dev1", call_device, action)
    assert action.get("_yubo_ime_selected") is True


def test_executor_yubo_ensures_then_restores(monkeypatch):
    import backend.cloud_agent as ca
    import backend.device_rpc as rpc
    import backend.message_text_guard as guard

    calls: list = []

    def fake_call_device(device_id, command, params=None, timeout_s=25.0, **kw):
        calls.append(command)
        if command == "ensure_ime":
            return {"ok": True, "selected": True}
        if command == "restore_ime":
            return {"ok": True, "restored": True}
        return {"ok": True, "via": "ime", "acked": True}

    monkeypatch.setattr(rpc, "call_device", fake_call_device)
    monkeypatch.setattr(
        guard, "enforce_message_text", lambda action, instr, **kw: action
    )
    out = ca.execute_action(
        "test-device",
        {
            "action": "type",
            "text": "Good evening beautiful, hope you're ending the day on a good note",
            "clear": True,
            "planner": "yubo_card_fixed_first_contact_no_llm_handoff",
            "fastpath_step": "yubo_card_type",
        },
    )
    assert "Typed" in out
    assert "ensure_ime" in calls
    assert "input_text" in calls
    assert "restore_ime" in calls
    assert calls.index("ensure_ime") < calls.index("input_text")
    assert calls.index("input_text") < calls.index("restore_ime")


def test_executor_facebook_restores_never_ensures(monkeypatch):
    import backend.cloud_agent as ca
    import backend.device_rpc as rpc
    import backend.message_text_guard as guard

    calls: list = []

    def fake_call_device(device_id, command, params=None, timeout_s=25.0, **kw):
        calls.append(command)
        if command == "ensure_ime":
            return {"ok": True, "selected": True}
        if command == "restore_ime":
            return {"ok": True, "restored": True, "previous": "honeyboard"}
        return {"ok": True, "via": "a11y", "acked": True}

    monkeypatch.setattr(rpc, "call_device", fake_call_device)
    monkeypatch.setattr(
        guard, "enforce_message_text", lambda action, instr, **kw: action
    )
    out = ca.execute_action(
        "test-device",
        {
            "action": "type",
            "text": "hey how are you",
            "clear": True,
            "humanize": False,
            "x": 100,
            "y": 200,
            "planner": "facebook_dating_fixed_first_contact_no_llm_handoff",
            "fastpath_step": "fb_dating_fc_type",
        },
    )
    assert "Typed" in out
    assert "ensure_ime" not in calls
    assert "restore_ime" in calls
    assert calls.index("restore_ime") < calls.index("input_text")


def test_executor_yubo_type_fails_clearly_without_ime(monkeypatch):
    import backend.cloud_agent as ca
    import backend.device_rpc as rpc
    import backend.message_text_guard as guard

    calls: list = []

    def fake_call_device(device_id, command, params=None, timeout_s=25.0, **kw):
        calls.append(command)
        if command == "ensure_ime":
            return {
                "ok": False,
                "selected": False,
                "needs_user": True,
                "previous": "com.samsung.android.honeyboard/.service.HoneyBoardService",
            }
        if command == "restore_ime":
            return {"ok": True, "restored": True}
        return {"ok": True}

    monkeypatch.setattr(rpc, "call_device", fake_call_device)
    monkeypatch.setattr(
        guard, "enforce_message_text", lambda action, instr, **kw: action
    )
    with pytest.raises(RuntimeError, match="Mobilerun Keyboard"):
        ca.execute_action(
            "test-device",
            {
                "action": "type",
                "text": "hi miss",
                "clear": True,
                "planner": "yubo_card_fixed_first_contact_no_llm_handoff",
                "fastpath_step": "yubo_card_type",
            },
        )
    # finally still restores after a failed Yubo ensure/type attempt
    assert "restore_ime" in calls


def test_executor_yubo_send_restores_ime(monkeypatch):
    import backend.cloud_agent as ca
    import backend.device_rpc as rpc

    calls: list = []

    def fake_call_device(device_id, command, params=None, timeout_s=25.0, **kw):
        calls.append(command)
        if command in ("ui_tree", "get_ui_tree"):
            return {"ok": True, "tree": "", "package": "co.yellw.yellowapp"}
        if command == "restore_ime":
            return {"ok": True, "restored": True}
        return {"ok": True}

    monkeypatch.setattr(rpc, "call_device", fake_call_device)
    monkeypatch.setattr(
        ca,
        "_fetch_ui_tree_retry",
        lambda *a, **k: {"tree": "", "package": "co.yellw.yellowapp"},
    )
    # Bypass tap firewall
    monkeypatch.setattr(
        "backend.tap_firewall.guard_tap_action",
        lambda action, tree, **kw: action,
    )

    out = ca.execute_action(
        "test-device",
        {
            "action": "tap",
            "x": 990,
            "y": 2200,
            "planner": "yubo_card_fixed_first_contact_no_llm_handoff",
            "fastpath_step": "yubo_card_send",
        },
    )
    assert "tap" in out.lower() or "Tapped" in out
    assert "restore_ime" in calls


def test_restore_user_ime_best_effort():
    seen: list = []

    def call_device(device_id, command, params=None, timeout_s=10):
        seen.append(command)
        raise RuntimeError("offline")

    action: dict = {}
    _restore_user_ime("dev1", call_device, action)  # must not raise
    assert seen == ["restore_ime"]
