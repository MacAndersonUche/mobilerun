"""Yubo-only Portal IME: once at job start, hold whole run, restore at end.

Mac confirmed: Facebook Dating breaks with Mobilerun Keyboard active;
Yubo Direct needs it. Match the 00:41 good run (task_dab6f415): ensure
Portal once at Yubo job start (picker fallback only there), keep it on for
every card's type+verify+send, restore Samsung HoneyBoard only when the
Yubo job ends/fails. No restore_ime between messages or between type/send.

#144 restored after every type and broke Mac's phone (partial text, retypes,
missed sends).
"""

from __future__ import annotations

import pytest

from backend.cloud_agent import (
    _action_is_yubo,
    _ensure_yubo_portal_ime,
    _instruction_is_yubo,
    _maybe_restore_ime,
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


def test_ensure_yubo_portal_ime_ok_when_selected():
    def call_device(device_id, command, params=None, timeout_s=5):
        return {"ok": True, "selected": True, "already": True}

    action: dict = {}
    _ensure_yubo_portal_ime("dev1", call_device, action)
    assert action.get("_yubo_ime_selected") is True
    assert action.get("_yubo_ime_via") == "ensure_ime"


def test_ensure_yubo_portal_ime_picker_fallback(monkeypatch):
    """needs_user → show_ime_picker → tap MacAuto Keyboard (start-of-run only)."""
    import backend.cloud_agent as ca

    calls: list = []

    def call_device(device_id, command, params=None, timeout_s=5, **kw):
        calls.append(command)
        if command == "ensure_ime":
            return {
                "ok": False,
                "selected": False,
                "needs_user": True,
                "previous": "com.samsung.android.honeyboard/.service.HoneyBoardService",
            }
        if command == "show_ime_picker":
            return {"ok": True, "shown": True}
        if command == "get_device_info":
            if "tap" in calls:
                return {"ok": True, "ime_selected": True}
            return {"ok": True, "ime_selected": False}
        if command == "tap":
            return {"ok": True}
        return {"ok": True}

    monkeypatch.setattr(
        ca,
        "_fetch_ui_tree_retry",
        lambda *a, **k: {
            "tree": (
                '<node text="Samsung Keyboard" bounds="[0,100][400,200]"/>'
                '<node text="MacAuto Keyboard" bounds="[100,400][500,500]"/>'
            ),
            "package": "android",
            "empty": False,
        },
    )
    action: dict = {}
    _ensure_yubo_portal_ime("dev1", call_device, action)
    assert action.get("_yubo_ime_selected") is True
    assert action.get("_yubo_ime_via") == "picker"
    assert action.get("_ime_picker_tap", {}).get("label") == "MacAuto Keyboard"
    assert "show_ime_picker" in calls
    assert "tap" in calls
    assert calls.index("ensure_ime") < calls.index("show_ime_picker")
    assert calls.index("show_ime_picker") < calls.index("tap")


def test_ensure_yubo_portal_ime_timeout_falls_through_to_picker(monkeypatch):
    """task_c61d16189de9aab7: ensure_ime 5s timeout must not skip #144 picker."""
    import backend.cloud_agent as ca

    calls: list = []
    timeouts: list = []

    def call_device(device_id, command, params=None, timeout_s=5, **kw):
        calls.append(command)
        timeouts.append((command, timeout_s))
        if command == "ensure_ime":
            raise TimeoutError(f"Command ensure_ime timed out after {timeout_s}s")
        if command == "show_ime_picker":
            return {"ok": True, "shown": True}
        if command == "get_device_info":
            if "tap" in calls:
                return {"ok": True, "ime_selected": True}
            return {"ok": True, "ime_selected": False}
        if command == "tap":
            return {"ok": True}
        return {"ok": True}

    monkeypatch.setattr(
        ca,
        "_fetch_ui_tree_retry",
        lambda *a, **k: {
            "tree": (
                '<node text="Samsung Keyboard" bounds="[0,100][400,200]"/>'
                '<node text="MacAuto Keyboard" bounds="[100,400][500,500]"/>'
            ),
            "package": "android",
            "empty": False,
        },
    )
    action: dict = {}
    _ensure_yubo_portal_ime("dev1", call_device, action)
    assert action.get("_yubo_ime_selected") is True
    assert action.get("_yubo_ime_via") == "picker"
    assert "ensure_ime" in (action.get("_yubo_ime_ensure_err") or "")
    assert "show_ime_picker" in calls
    ensure_timeouts = [t for c, t in timeouts if c == "ensure_ime"]
    assert ensure_timeouts and ensure_timeouts[0] >= 12


def test_ensure_yubo_portal_ime_raises_when_picker_fails(monkeypatch):
    import backend.cloud_agent as ca

    calls: list = []

    def call_device(device_id, command, params=None, timeout_s=5, **kw):
        calls.append(command)
        if command == "ensure_ime":
            return {
                "ok": False,
                "selected": False,
                "needs_user": True,
                "previous": "com.samsung.android.honeyboard/.service.HoneyBoardService",
            }
        if command == "show_ime_picker":
            return {"ok": True, "shown": True}
        if command == "get_device_info":
            return {"ok": True, "ime_selected": False}
        return {"ok": True}

    monkeypatch.setattr(
        ca,
        "_fetch_ui_tree_retry",
        lambda *a, **k: {
            "tree": '<node text="Other Keyboard" bounds="[0,100][400,200]"/>',
            "package": "android",
            "empty": False,
        },
    )
    action: dict = {}
    with pytest.raises(RuntimeError, match="IME picker tap failed"):
        _ensure_yubo_portal_ime("dev1", call_device, action)
    assert "ensure_ime" in calls
    assert "show_ime_picker" in calls


def test_executor_yubo_type_no_ensure_no_restore(monkeypatch):
    """Per-type path must not touch IME — start-of-run already selected Portal."""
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
    assert "input_text" in calls
    assert "ensure_ime" not in calls
    assert "restore_ime" not in calls
    assert "show_ime_picker" not in calls


def test_executor_yubo_send_no_restore(monkeypatch):
    """Send must not restore — Portal stays on for the next card."""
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
    assert "restore_ime" not in calls


def test_maybe_restore_ime_once_at_job_end():
    calls: list = []

    def call_device(device_id, command, params=None, timeout_s=10, **kw):
        calls.append(command)
        if command == "restore_ime":
            return {"ok": True, "restored": True}
        if command == "get_device_info":
            return {"ok": True, "ime_selected": False}
        return {"ok": True}

    job = {"state": {"ime_ensured": True, "yubo_ime_active": True}}
    _maybe_restore_ime(job, "dev1", call_device)
    assert "restore_ime" in calls
    assert job["state"].get("ime_restored") is True
    # Second call is a no-op
    n = len(calls)
    _maybe_restore_ime(job, "dev1", call_device)
    assert len(calls) == n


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
        if command == "get_device_info":
            return {"ok": True, "ime_selected": False}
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
    assert "show_ime_picker" not in calls


def test_executor_facebook_picker_restore_when_portal_stuck(monkeypatch):
    """If Portal IME left on, FB restore falls back to Samsung via picker."""
    import backend.cloud_agent as ca
    import backend.device_rpc as rpc
    import backend.message_text_guard as guard

    calls: list = []
    portal_on = True

    def fake_call_device(device_id, command, params=None, timeout_s=25.0, **kw):
        nonlocal portal_on
        calls.append(command)
        if command == "restore_ime":
            return {"ok": False, "restored": False}
        if command == "show_ime_picker":
            return {"ok": True, "shown": True}
        if command == "tap":
            portal_on = False
            return {"ok": True}
        if command == "get_device_info":
            return {"ok": True, "ime_selected": portal_on}
        return {"ok": True, "via": "a11y", "acked": True}

    monkeypatch.setattr(rpc, "call_device", fake_call_device)
    monkeypatch.setattr(
        guard, "enforce_message_text", lambda action, instr, **kw: action
    )
    monkeypatch.setattr(
        ca,
        "_fetch_ui_tree_retry",
        lambda *a, **k: {
            "tree": (
                '<node text="MacAuto Keyboard" bounds="[0,100][400,200]"/>'
                '<node text="Samsung Keyboard" bounds="[100,400][500,500]"/>'
            ),
            "package": "android",
            "empty": False,
        },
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
    assert "show_ime_picker" in calls
    assert "tap" in calls
    assert calls.index("restore_ime") < calls.index("show_ime_picker")
    assert calls.index("show_ime_picker") < calls.index("input_text")


def test_restore_user_ime_best_effort():
    seen: list = []

    def call_device(device_id, command, params=None, timeout_s=10):
        seen.append(command)
        raise RuntimeError("offline")

    action: dict = {}
    _restore_user_ime("dev1", call_device, action)  # must not raise
    assert seen[0] == "restore_ime"
    assert "show_ime_picker" not in seen


def test_restore_user_ime_picker_when_portal_stuck(monkeypatch):
    import backend.cloud_agent as ca

    calls: list = []
    portal_on = True

    def call_device(device_id, command, params=None, timeout_s=10, **kw):
        nonlocal portal_on
        calls.append(command)
        if command == "restore_ime":
            return {"ok": False, "restored": False}
        if command == "get_device_info":
            return {"ok": True, "ime_selected": portal_on}
        if command == "show_ime_picker":
            return {"ok": True, "shown": True}
        if command == "tap":
            portal_on = False
            return {"ok": True}
        return {"ok": True}

    monkeypatch.setattr(
        ca,
        "_fetch_ui_tree_retry",
        lambda *a, **k: {
            "tree": '<node text="Samsung Keyboard" bounds="[100,400][500,500]"/>',
            "package": "android",
            "empty": False,
        },
    )
    action: dict = {}
    _restore_user_ime("dev1", call_device, action)
    assert action.get("_ime_restored_via") == "picker"
    assert action.get("_ime_picker_tap", {}).get("label") == "Samsung Keyboard"
    assert "show_ime_picker" in calls
    assert "tap" in calls
