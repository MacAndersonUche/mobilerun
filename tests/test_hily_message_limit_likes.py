"""Hily message-limit paywall → likes-only fallback (never fail / never pay)."""

from __future__ import annotations

from pathlib import Path

from backend.hily_fixed_first_contact import (
    _is_message_limit_paywall,
    _is_paywall,
    plan_hily_fixed_first_contact,
)
from backend.hily_fixed_run import plan_hily_fixed_run
from backend.paid_popup import is_paid_popup, paid_close_target

FIX = Path(__file__).parent / "fixtures" / "dm"
UNLOCK = (FIX / "hily_unlock_features_paywall.xml").read_text(encoding="utf-8")
FINDER = (FIX / "hily_finder.xml").read_text(encoding="utf-8")
MBM_TYPED = (FIX / "hily_mbm_typed.xml").read_text(encoding="utf-8")


def test_unlock_features_detected_as_paywall_and_paid_popup():
    assert _is_message_limit_paywall(UNLOCK)
    assert _is_paywall(UNLOCK)
    assert is_paid_popup(UNLOCK)
    close = paid_close_target(UNLOCK)
    assert close is not None
    assert close[0] <= 200 and close[1] <= 280
    # Never a paid Major Crush / bundle option
    assert close[0] != 540 or close[1] < 1200


def test_first_contact_closes_unlock_paywall_with_x_not_fail():
    st = {
        "bulk_message_new": {
            "done": 1,
            "typed": True,
            "awaiting_sent": "hey how are you",
        }
    }
    a = plan_hily_fixed_first_contact(
        "send 5 first contact messages on hily",
        UNLOCK,
        ["Hily Send first-contact"],
        state=st,
        target=5,
    )
    assert a["action"] == "tap"
    assert a["stopped_reason"] == "message_limit"
    assert a["fastpath_step"] == "hily_fixed_fc_limit_close"
    assert (a["x"], a["y"]) == (74, 160)
    assert "never pay" in (a.get("reason") or "").lower()


def test_unsent_after_retry_clears_and_signals_limit_not_fail():
    st = {
        "bulk_message_new": {
            "done": 0,
            "typed": True,
            "awaiting_sent": "good evening, how was your day?",
            "send_retry": 1,
        }
    }
    a = plan_hily_fixed_first_contact(
        "send 5 first contact messages on hily",
        MBM_TYPED.replace("hey how are you", "good evening, how was your day?"),
        ["Hily Send again"],
        state=st,
        message="good evening, how was your day?",
        target=5,
    )
    assert a["action"] != "fail"
    assert a["stopped_reason"] == "message_limit"
    assert a["fastpath_step"] == "hily_fixed_fc_limit_clear"
    assert a.get("clear") is True


def test_hily_run_switches_to_likes_after_limit_close():
    st = {
        "hily_run": {
            "likes": 0,
            "sent": 1,
            "phase": "message",
            "fc": {
                "bulk_message_new": {
                    "done": 1,
                    "typed": True,
                    "awaiting_sent": "hey how are you",
                }
            },
        }
    }
    # First step: close the Unlock features X
    a1 = plan_hily_fixed_run("fixed hily message 5 likes 20", UNLOCK, [], state=st)
    assert a1["action"] == "tap"
    assert a1["fastpath_step"] in (
        "hily_fixed_fc_limit_close",
        "hily_run_limit_close",
    )
    assert (a1["x"], a1["y"]) == (74, 160)
    # Next step: switch to likes with remaining run count (20 - 1 = 19)
    a2 = plan_hily_fixed_run("fixed hily message 5 likes 20", FINDER, [], state=st)
    assert st["hily_run"]["phase"] == "likes"
    assert st["hily_run"]["limit_likes"] == 19
    assert "message limit reached, switched to likes" in (
        st["hily_run"].get("msg_end") or ""
    )
    assert a2["action"] != "fail"
    assert a2["fastpath_step"] == "hily_run_fixed_like_swipe"
    # Drive one heart confirm then done path still reports the note
    st["hily_run"]["awaiting_like"] = True
    st["hily_run"]["likes"] = 18
    a3 = plan_hily_fixed_run("fixed hily message 5 likes 20", FINDER, [], state=st)
    assert a3["action"] == "done"
    assert "message limit reached, switched to likes" in (a3.get("reason") or "")


def test_mbm_composer_not_false_positive_message_limit():
    """MBM sheet mentions Major Crush but has a text box — not the paywall."""
    assert not _is_message_limit_paywall(MBM_TYPED)
    assert not is_paid_popup(MBM_TYPED)
