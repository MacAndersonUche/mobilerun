"""Boo Super Love / shared-interests upsell: never tap full-screen Dismiss centre.

Live task_a34377fddcc83479 (9 Dec 2026): after a free like, Boo showed a
bottom sheet with SEND SUPER LOVE and a full-screen Dismiss scrim. Tapping
the scrim centre (540,1200) landed on the sheet; the same tap ×3 stopped
the run. Close via dimmed area above the sheet or Back; never paid CTAs.
"""

from __future__ import annotations

from pathlib import Path

from backend import cloud_agent as ca
from backend.hily_interrupts import handle_interrupt, safe_close
from backend.paid_popup import (
    is_paid_popup,
    paid_close_target,
    paid_popup_action,
)
from backend.tap_firewall import guard_tap_action

FIX = Path(__file__).resolve().parent / "fixtures" / "dm"
TREE = (FIX / "boo_super_love_shared_interests.xml").read_text(encoding="utf-8")
INST = "fixed boo message_likes messages 0 likes 10"
SCRIM_CENTRE = (540, 1200)
SEND_SUPER_LOVE = (540, 2100)


def test_super_love_sheet_is_paid_popup():
    assert is_paid_popup(TREE)


def test_paid_close_never_taps_fullscreen_dismiss_centre():
    hit = paid_close_target(TREE)
    assert hit is not None
    x, y, lab = hit
    assert (x, y) != SCRIM_CENTRE
    assert y < 1140  # dimmed band above the sheet
    assert "dismiss" in lab
    assert y >= 100  # clear of status-bar firewall


def test_paid_popup_action_closes_above_sheet_then_back():
    st: dict = {"boo_run": {"likes": 1, "awaiting": True, "phase": "likes"}}
    a1 = paid_popup_action(TREE, planner="paid_popup_guard", state=st)
    assert a1 is not None and a1["action"] == "tap"
    assert (a1["x"], a1["y"]) != SCRIM_CENTRE
    assert a1["y"] < 1140
    assert (
        "super love" not in (a1.get("reason") or "").lower()
        or "never" in (a1.get("reason") or "").lower()
    )
    assert st["boo_run"].get("awaiting") is False
    # Same sheet still up → Back (do not repeat the close tap)
    a2 = paid_popup_action(TREE, planner="paid_popup_guard", state=st)
    assert a2 is not None
    assert a2["action"] == "press_button" and a2["button"] == "back"


def test_safe_close_skips_scrim_centre():
    hit = safe_close(TREE)
    assert hit is not None
    assert (hit[0], hit[1]) != SCRIM_CENTRE
    assert hit[1] < 1140


def test_handle_interrupt_falls_back_to_back_after_one_close():
    hr: dict = {}
    a1 = handle_interrupt(
        TREE,
        hr,
        "hey",
        "boo_fixed_run",
        pkg="enterprises.dating.boo",
        prefix="boo",
        chrome=lambda _t: False,
        app="Boo",
    )
    assert a1 is not None and a1["action"] == "tap"
    assert (a1["x"], a1["y"]) != SCRIM_CENTRE
    a2 = handle_interrupt(
        TREE,
        hr,
        "hey",
        "boo_fixed_run",
        pkg="enterprises.dating.boo",
        prefix="boo",
        chrome=lambda _t: False,
        app="Boo",
    )
    assert a2 is not None
    assert a2["action"] == "press_button" and a2["button"] == "back"


def test_cloud_agent_never_taps_send_super_love_or_scrim_centre():
    st: dict = {"boo_run": {"likes": 0, "phase": "likes", "awaiting": True}}
    a = ca.plan_next_action(
        INST,
        TREE,
        [],
        package="enterprises.dating.boo",
        agent_state=st,
    )
    assert a["action"] in ("tap", "press_button")
    if a["action"] == "tap":
        assert (a.get("x"), a.get("y")) != SCRIM_CENTRE
        assert (a.get("x"), a.get("y")) != SEND_SUPER_LOVE
        assert a.get("y", 0) < 1140
    reason = (a.get("reason") or "").lower()
    assert "send super love" not in reason or "never" in reason


def test_tap_firewall_refuses_send_super_love():
    out = guard_tap_action(
        {
            "action": "tap",
            "x": SEND_SUPER_LOVE[0],
            "y": SEND_SUPER_LOVE[1],
            "label": "SEND SUPER LOVE",
        },
        TREE,
        dry_run=False,
    )
    assert out["action"] == "fail"
    assert "paid" in out["reason"].lower() or "super love" in out["reason"].lower()
