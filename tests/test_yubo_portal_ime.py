"""Portal IME must stay selected for every input_text (all dating apps).

Yubo Direct fails under Samsung HoneyBoard with a11y 'focus a text field'
(task_90f5a5cf0294c8ca). Facebook/Tagged type via a11y SET_TEXT; with Portal
IME on the device tries IME first then FALLBACK to a11y — same path that
already lands FB/Tagged text. Prefer one shared ensure over per-app switch.
Job cleanup restores the prior IME.
"""

from __future__ import annotations

import pytest

from backend.cloud_agent import _ensure_portal_ime_before_type


def test_ensure_portal_ime_requires_selected():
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
        _ensure_portal_ime_before_type("dev1", call_device, action)
    assert calls == ["ensure_ime"]
    assert action.get("_portal_ime", {}).get("needs_user") is True


def test_ensure_portal_ime_ok_when_selected():
    def call_device(device_id, command, params=None, timeout_s=5):
        return {"ok": True, "selected": True, "already": True}

    action: dict = {}
    _ensure_portal_ime_before_type("dev1", call_device, action)
    assert action.get("_portal_ime_selected") is True


def test_executor_ensures_ime_before_every_type(monkeypatch):
    import backend.cloud_agent as ca
    import backend.device_rpc as rpc
    import backend.message_text_guard as guard

    calls: list = []

    def fake_call_device(device_id, command, params=None, timeout_s=25.0, **kw):
        calls.append(command)
        if command == "ensure_ime":
            return {"ok": True, "selected": True}
        if command in ("ui_tree", "get_ui_tree"):
            return {"ok": True, "tree": "", "package": "co.yellw.yellowapp"}
        return {"ok": True, "via": "ime", "acked": True, "focus": {"isCompose": True}}

    monkeypatch.setattr(rpc, "call_device", fake_call_device)
    monkeypatch.setattr(
        guard, "enforce_message_text", lambda action, instr, **kw: action
    )

    for action in (
        {
            "action": "type",
            "text": "Good evening beautiful, hope you're ending the day on a good note",
            "clear": True,
            "planner": "yubo_card_fixed_first_contact_no_llm_handoff",
            "fastpath_step": "yubo_card_type",
        },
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
        {
            "action": "type",
            "text": "Simple hello, how are you?",
            "clear": True,
            "x": 50,
            "y": 100,
            "planner": "tagged_fixed",
            "fastpath_step": "td_type",
        },
    ):
        calls.clear()
        out = ca.execute_action("test-device", dict(action))
        assert "Typed" in out
        assert "ensure_ime" in calls
        assert calls.index("ensure_ime") < calls.index("input_text")


def test_executor_type_fails_clearly_without_ime(monkeypatch):
    import backend.cloud_agent as ca
    import backend.device_rpc as rpc
    import backend.message_text_guard as guard

    def fake_call_device(device_id, command, params=None, timeout_s=25.0, **kw):
        if command == "ensure_ime":
            return {
                "ok": False,
                "selected": False,
                "needs_user": True,
                "previous": "com.samsung.android.honeyboard/.service.HoneyBoardService",
            }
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
                "planner": "facebook_dating_fixed_first_contact_no_llm_handoff",
                "fastpath_step": "fb_dating_fc_type",
                "x": 1,
                "y": 2,
            },
        )
