"""Boo Infinity daily-limit paywall → tap X → done (not failed)."""

from __future__ import annotations

from pathlib import Path

from backend.boo_fixed_run import (
    CLOSE_XY,
    is_boo_infinity_paywall,
    plan_boo_fixed_run,
)
from backend.paid_popup import is_paid_popup, paid_close_target, paid_popup_action

FIX = Path(__file__).resolve().parent / "fixtures" / "dm"


def _paywall() -> str:
    return (FIX / "boo_infinity_paywall.xml").read_text(encoding="utf-8")


def test_boo_infinity_detected_as_paywall_and_paid_popup():
    tree = _paywall()
    assert is_boo_infinity_paywall(tree)
    assert is_paid_popup(tree)


def test_paid_popup_closes_top_left_x_never_continue_or_plan():
    tree = _paywall()
    hit = paid_close_target(tree)
    assert hit is not None
    assert hit[0] < 200 and hit[1] < 400
    act = paid_popup_action(tree, planner="test", state={})
    assert act is not None
    assert act["action"] == "tap"
    assert act["x"] < 200 and act["y"] < 400
    reason = (act.get("reason") or "").lower()
    assert "continue" not in reason or "never" in reason
    assert "£150" not in (act.get("reason") or "")
    assert "£90" not in (act.get("reason") or "")


def test_paid_popup_marks_boo_run_daily_limit():
    tree = _paywall()
    st: dict = {"boo_run": {"likes": 2, "awaiting": True, "phase": "likes"}}
    act = paid_popup_action(tree, planner="paid_popup_guard", state=st)
    assert act is not None and act["action"] == "tap"
    assert st["boo_run"].get("_daily_limit") is True
    assert st["boo_run"].get("awaiting") is False


def test_boo_run_taps_x_then_ends_done_not_fail():
    tree = _paywall()
    st: dict = {}
    act = plan_boo_fixed_run(
        "fixed boo message_likes messages 5 likes 30",
        tree,
        ["Opened Boo"],
        state=st,
        dry_run=False,
    )
    assert act is not None
    assert act["action"] == "tap"
    assert act["fastpath_step"] == "boo_limit_close"
    assert (act["x"], act["y"]) == CLOSE_XY or act["x"] < 200
    assert st["boo_run"].get("_daily_limit") is True

    act2 = plan_boo_fixed_run(
        "fixed boo message_likes messages 5 likes 30",
        tree,
        ["Opened Boo", "tap X"],
        state=st,
        dry_run=False,
    )
    assert act2["action"] == "done"
    assert act2.get("stopped_reason") == "daily_limit"
    assert "daily limit reached" in (act2.get("reason") or "")
    assert act2["fastpath_step"] == "boo_daily_limit"
    assert act2["action"] != "fail"


def test_after_paid_popup_close_flag_ends_boo_without_retry():
    """paid_popup closes first and stamps flag; next Boo step ends as done."""
    tree = _paywall()
    st: dict = {}
    a = paid_popup_action(tree, planner="paid_popup_guard", state=st)
    assert a is not None and a["action"] == "tap"
    assert st["boo_run"].get("_daily_limit") is True

    # Paywall gone (deck after dismiss) — still end via flag, no open/retry fail
    deck = (FIX / "boo_live_deck_dm_icon.xml").read_text(encoding="utf-8")
    a2 = plan_boo_fixed_run(
        "fixed boo likes messages 0 likes 10",
        deck,
        ["Paid popup close"],
        state=st,
        dry_run=False,
    )
    assert a2["action"] == "done"
    assert a2.get("stopped_reason") == "daily_limit"
    assert "daily limit reached" in (a2.get("reason") or "")
    assert a2["planner"] == "boo_fixed_run"
    assert a2["action"] != "fail"
