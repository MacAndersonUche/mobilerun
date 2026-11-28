"""Hily message limit → close Unlock-features X → switch to Finder likes."""

from __future__ import annotations

from pathlib import Path

from backend.hily_fixed_first_contact import (
    CLOSE_XY,
    _is_message_limit_paywall,
    _is_paywall,
    plan_hily_fixed_first_contact,
)
from backend.hily_fixed_run import likes_to_do, plan_hily_fixed_run
from backend.paid_popup import is_paid_popup, paid_popup_action

FIX = Path(__file__).resolve().parent / "fixtures" / "dm"


def _paywall() -> str:
    return (FIX / "hily_unlock_features_paywall.xml").read_text(encoding="utf-8")


def test_unlock_features_detected_as_paywall_and_paid_popup():
    tree = _paywall()
    assert _is_paywall(tree)
    assert _is_message_limit_paywall(tree)
    assert is_paid_popup(tree)


def test_paid_popup_closes_top_left_x_never_crush_pack():
    tree = _paywall()
    act = paid_popup_action(tree, planner="test")
    assert act is not None
    assert act["action"] == "tap"
    assert act["x"] < 200 and act["y"] < 400
    assert (
        "Major Crush" not in (act.get("reason") or "")
        or "never" in (act.get("reason") or "").lower()
    )


def test_unsent_after_retry_switches_to_likes_not_fail():
    tree = _paywall()
    st = {
        "bulk_message_new": {
            "done": 3,
            "typed": True,
            "awaiting_sent": "good evening, how was your day?",
            "send_retry": 1,
        }
    }
    act = plan_hily_fixed_first_contact(
        "send 5 first contact messages on hily",
        tree,
        ["Opened Hily", "Hily Send again"],
        state=st,
        dry_run=False,
        message="good evening, how was your day?",
        target=5,
    )
    assert act is not None
    # First: tap X
    assert act["action"] == "tap"
    assert act["fastpath_step"] == "hily_fixed_fc_limit_close"
    assert (act["x"], act["y"]) == CLOSE_XY or act["x"] < 200
    # Second: done with message_limit
    act2 = plan_hily_fixed_first_contact(
        "send 5 first contact messages on hily",
        tree,
        ["Opened Hily", "Hily Send again", "tap X"],
        state=st,
        dry_run=False,
        message="good evening, how was your day?",
        target=5,
    )
    assert act2["action"] == "done"
    assert act2.get("stopped_reason") == "message_limit"
    assert "message limit reached, switched to likes" in (act2.get("reason") or "")
    assert act2["fastpath_step"] == "hily_fixed_fc_message_limit"


def test_hily_run_switches_to_finder_likes_after_message_limit():
    tree = _paywall()
    st = {
        "hily_run": {
            "likes": 0,
            "sent": 3,
            "phase": "message",
            "fc": {
                "bulk_message_new": {
                    "done": 3,
                    "typed": True,
                    "awaiting_sent": "hi miss",
                    "send_retry": 1,
                    "_limit_x_tapped": True,
                }
            },
        }
    }
    # After X already tapped, fc planner returns message_limit done → likes phase
    act = plan_hily_fixed_run(
        "fixed hily message 5 likes 30",
        tree,
        ["Opened Hily"],
        state=st,
        dry_run=False,
        message="hi miss",
    )
    assert act is not None
    assert st["hily_run"]["phase"] == "likes"
    assert "message limit reached, switched to likes" in (
        st["hily_run"].get("msg_end") or ""
    )
    # Remaining Finder likes = max(0, 30 - 5) = 25
    assert likes_to_do(5, 30) == 25
