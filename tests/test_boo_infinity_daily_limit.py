"""Boo Infinity daily-limit paywall → tap X → done (not failed).

Mid-swipe Infinity / Boost upsells are dismissed without setting _daily_limit
unless the screen has real out-of-likes wording or the same profile hits a
paywall on 2+ consecutive Like attempts.
"""

from __future__ import annotations

from pathlib import Path

from backend.boo_fixed_run import (
    CLOSE_XY,
    is_boo_infinity_paywall,
    plan_boo_fixed_run,
)
from backend.paid_popup import (
    is_boo_daily_limit_text,
    is_boo_infinity_sheet,
    is_paid_popup,
    paid_close_target,
    paid_popup_action,
)

FIX = Path(__file__).resolve().parent / "fixtures" / "dm"


def _paywall() -> str:
    return (FIX / "boo_infinity_paywall.xml").read_text(encoding="utf-8")


def _launch_promo() -> str:
    return (FIX / "boo_infinity_launch_promo.xml").read_text(encoding="utf-8")


def _midswipe_upsell() -> str:
    return (FIX / "boo_infinity_midswipe_upsell.xml").read_text(encoding="utf-8")


def test_boo_infinity_detected_as_paywall_and_paid_popup():
    tree = _paywall()
    assert is_boo_infinity_paywall(tree)
    assert is_paid_popup(tree)
    assert is_boo_daily_limit_text(tree)


def test_launch_infinity_promo_dismissed_without_daily_limit():
    """Launch Boo Infinity marketing upsell: close and continue, no daily limit."""
    tree = _launch_promo()
    assert is_boo_infinity_sheet(tree)
    assert not is_boo_infinity_paywall(tree)
    assert is_paid_popup(tree)
    assert not is_boo_daily_limit_text(tree)

    st: dict = {"boo_run": {"likes": 0, "phase": "message"}}
    act = paid_popup_action(tree, planner="paid_popup_guard", state=st)
    assert act is not None and act["action"] == "tap"
    assert act["x"] < 200 and act["y"] < 400
    assert st["boo_run"].get("_daily_limit") is not True

    deck = (FIX / "boo_live_deck_dm_icon.xml").read_text(encoding="utf-8")
    act2 = plan_boo_fixed_run(
        "fixed boo message_likes messages 1 likes 20",
        deck,
        ["Paid popup close"],
        state=st,
        dry_run=False,
    )
    assert act2 is not None
    assert act2.get("stopped_reason") != "daily_limit"
    assert act2.get("fastpath_step") != "boo_daily_limit"
    assert "daily limit" not in (act2.get("reason") or "").lower()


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
    """Explicit out-of-likes wording marks daily limit (even mid-swipe)."""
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


def test_midswipe_infinity_upsell_after_like_continues():
    """Single mid-swipe Infinity/Boost upsell after Like: dismiss, keep liking."""
    tree = _midswipe_upsell()
    assert is_boo_infinity_sheet(tree)
    assert is_paid_popup(tree)
    assert not is_boo_daily_limit_text(tree)

    st: dict = {
        "boo_run": {
            "likes": 3,
            "awaiting": True,
            "phase": "likes",
            "sig": "Ada|28",
        }
    }
    act = paid_popup_action(tree, planner="paid_popup_guard", state=st)
    assert act is not None
    assert act["action"] in ("tap", "press_button")
    assert st["boo_run"].get("_daily_limit") is not True
    assert st["boo_run"].get("awaiting") is False
    assert int(st["boo_run"].get("_paywall_like_streak") or 0) == 1

    deck = (FIX / "boo_live_deck_dm_icon.xml").read_text(encoding="utf-8")
    act2 = plan_boo_fixed_run(
        "fixed boo message_likes messages 0 likes 10",
        deck,
        ["Paid popup — Back"],
        state=st,
        dry_run=False,
    )
    assert act2 is not None
    assert act2.get("stopped_reason") != "daily_limit"
    assert act2.get("fastpath_step") == "boo_like_swipe"
    assert st["boo_run"].get("_daily_limit") is not True


def test_launch_promo_after_like_also_continues_once():
    """Launch-style Infinity sheet right after Like is NOT an instant daily limit."""
    tree = _launch_promo()
    st: dict = {
        "boo_run": {
            "likes": 3,
            "awaiting": True,
            "phase": "likes",
            "sig": "Bea|24",
        }
    }
    act = paid_popup_action(tree, planner="paid_popup_guard", state=st)
    assert act is not None and act["action"] == "tap"
    assert st["boo_run"].get("_daily_limit") is not True
    assert st["boo_run"].get("awaiting") is False


def test_repeated_same_profile_paywall_after_like_marks_daily_limit():
    """Like → upsell → Like again on same profile → upsell again → daily limit."""
    tree = _midswipe_upsell()
    st: dict = {
        "boo_run": {
            "likes": 3,
            "awaiting": True,
            "phase": "likes",
            "sig": "Cara|26",
        }
    }
    a1 = paid_popup_action(tree, planner="paid_popup_guard", state=st)
    assert a1 is not None
    assert st["boo_run"].get("_daily_limit") is not True
    assert int(st["boo_run"].get("_paywall_like_streak") or 0) == 1

    # Dismissed; planner would re-tap Like on the same card.
    st["boo_run"]["awaiting"] = True
    st["paid_popup_n"] = 0  # fresh popup appearance
    a2 = paid_popup_action(tree, planner="paid_popup_guard", state=st)
    assert a2 is not None
    assert st["boo_run"].get("_daily_limit") is True
    assert st["boo_run"].get("awaiting") is False
    assert int(st["boo_run"].get("_paywall_like_streak") or 0) >= 2

    deck = (FIX / "boo_live_deck_dm_icon.xml").read_text(encoding="utf-8")
    done = plan_boo_fixed_run(
        "fixed boo message_likes messages 0 likes 10",
        deck,
        ["Paid popup close"],
        state=st,
        dry_run=False,
    )
    assert done["action"] == "done"
    assert done.get("stopped_reason") == "daily_limit"
    assert "daily limit reached" in (done.get("reason") or "")


def test_upgrade_now_deck_card_pass_and_continue_likes():
    """In-deck Upgrade Now promo: Pass/X only, never Upgrade Now / daily limit."""
    from backend.boo_fixed_run import is_boo_upgrade_now_card
    from backend.paid_popup import is_paid_popup as _is_paid

    tree = (FIX / "boo_upgrade_now_deck_card.xml").read_text(encoding="utf-8")
    deck = (FIX / "boo_live_deck_dm_icon.xml").read_text(encoding="utf-8")
    assert is_boo_upgrade_now_card(tree)
    assert not is_boo_infinity_paywall(tree)
    assert not _is_paid(tree)

    st: dict = {}
    act = plan_boo_fixed_run(
        "fixed boo likes messages 0 likes 2",
        tree,
        ["Opened Boo"],
        state=st,
        dry_run=False,
    )
    assert act is not None
    assert act["action"] == "tap"
    assert act["fastpath_step"] == "boo_upgrade_pass"
    assert act["x"] == 328 and act["y"] == 2025  # Pass, not Upgrade Now (540,1600)
    assert st["boo_run"].get("_daily_limit") is not True
    reason = (act.get("reason") or "").lower()
    assert "upgrade now" in reason and "never" in reason
    assert "daily limit" not in reason

    # After Pass, a real profile: continue liking (no daily-limit abort).
    act2 = plan_boo_fixed_run(
        "fixed boo likes messages 0 likes 2",
        deck,
        ["Opened Boo", "pass upgrade"],
        state=st,
        dry_run=False,
    )
    assert act2 is not None
    assert act2.get("stopped_reason") != "daily_limit"
    assert act2.get("fastpath_step") == "boo_like_swipe"
    assert st["boo_run"].get("_daily_limit") is not True


def test_boo_like_swipe_exempt_from_same_tap_loop_guard():
    """Fixed Boo Like xy may repeat across profiles — do not trip loop guard."""
    from backend import cloud_agent as ca

    act = {
        "action": "tap",
        "x": 752,
        "y": 2025,
        "planner": "boo_fixed_run",
        "fastpath_step": "boo_like_swipe",
        "_free_like": True,
        "reason": "Boo free like 4/10",
    }
    assert ca._is_fixed_swipe_action(act)
    # Mirror the cloud_agent same-tap exemption used before fail-fast.
    step = str(act.get("fastpath_step") or "")
    exempt = step.endswith("_like_swipe") or bool(act.get("_free_like"))
    assert exempt
