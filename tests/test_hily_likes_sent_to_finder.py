"""Hily: messages first; after limit/count → leave Likes sent for Finder hearts."""

from __future__ import annotations

from pathlib import Path

from backend.hily_fixed_first_contact import plan_hily_fixed_first_contact
from backend.hily_fixed_run import (
    FINDER_TAB_XY,
    finder_tab_xy,
    hily_on_likes_sent_screen,
    plan_hily_fixed_run,
)

FIX = Path(__file__).resolve().parent / "fixtures" / "dm"
LIKES_SENT = (FIX / "hily_likes_sent.xml").read_text(encoding="utf-8")
LIKES_SENT_NAV = (FIX / "hily_likes_sent_with_nav.xml").read_text(encoding="utf-8")
FINDER = (FIX / "hily_finder.xml").read_text(encoding="utf-8")
MBM = (FIX / "hily_mbm_shann.xml").read_text(encoding="utf-8")
UNLOCK = (FIX / "hily_unlock_features_paywall.xml").read_text(encoding="utf-8")


def test_likes_sent_screen_detected():
    assert hily_on_likes_sent_screen(LIKES_SENT)
    assert hily_on_likes_sent_screen(LIKES_SENT_NAV)
    assert not hily_on_likes_sent_screen(FINDER)
    assert not hily_on_likes_sent_screen(MBM)


def test_finder_tab_prefers_a11y_then_map():
    x, y, src = finder_tab_xy(LIKES_SENT_NAV)
    assert src == "a11y"
    assert (x, y) == (142, 2190)
    x2, y2, src2 = finder_tab_xy(LIKES_SENT)  # no Finder node
    assert src2 == "xy"
    assert (x2, y2) == FINDER_TAB_XY


def test_messages_owed_stays_on_messaging_path_not_finder_likes():
    """On Likes sent with messages still owed → open envelope, never Finder heart."""
    st: dict = {
        "hily_run": {
            "likes": 0,
            "sent": 0,
            "phase": "message",
            "fc": {
                "bulk_message_new": {
                    "done": 0,
                    "typed": False,
                    "_ls_tapped": True,
                    "text": "hi miss you look beautiful",
                }
            },
        }
    }
    act = plan_hily_fixed_run(
        "fixed hily message 5 likes 30",
        LIKES_SENT,
        ["Opened Hily"],
        state=st,
        dry_run=False,
        message="hey how are you",
    )
    assert st["hily_run"]["phase"] == "message"
    assert act["action"] == "tap"
    assert act["fastpath_step"] == "hily_fixed_fc_open_request"
    assert "Finder" not in (act.get("reason") or "")
    assert act.get("fastpath_step") != "hily_run_likes_sent_to_finder"


def test_premature_likes_phase_reverts_while_messages_owed():
    st: dict = {
        "hily_run": {
            "likes": 0,
            "sent": 1,
            "phase": "likes",  # wrongly set
            "fc": {
                "bulk_message_new": {
                    "done": 1,
                    "typed": False,
                    "_ls_tapped": True,
                    "text": "hi miss you look beautiful",
                }
            },
        }
    }
    act = plan_hily_fixed_run(
        "fixed hily message 5 likes 30",
        LIKES_SENT,
        ["Opened Hily"],
        state=st,
        dry_run=False,
        message="hi miss you look beautiful",
    )
    assert st["hily_run"]["phase"] == "message"
    assert act["fastpath_step"] == "hily_fixed_fc_open_request"


def test_after_message_limit_leaves_likes_sent_for_finder_never_back():
    st: dict = {
        "hily_run": {
            "likes": 0,
            "sent": 3,
            "phase": "message",
            "fc": {
                "bulk_message_new": {
                    "done": 3,
                    "typed": True,
                    "awaiting_sent": "hi miss you look beautiful",
                    "send_retry": 1,
                    "_limit_x_tapped": True,
                }
            },
        }
    }
    # Limit done → likes phase; still on Unlock tree first
    act = plan_hily_fixed_run(
        "fixed hily message 5 likes 30",
        UNLOCK,
        ["Opened Hily", "tap X"],
        state=st,
        dry_run=False,
        message="hi miss you look beautiful",
    )
    assert st["hily_run"]["phase"] == "likes"
    assert st["hily_run"].get("messages_complete") is True

    # Now on Likes sent: must tap Finder, never Back
    acts = []
    for _ in range(5):
        a = plan_hily_fixed_run(
            "fixed hily message 5 likes 30",
            LIKES_SENT_NAV,
            ["Opened Hily", "message limit"],
            state=st,
            dry_run=False,
            message="hi miss you look beautiful",
        )
        acts.append(a)
        assert a.get("button") != "back"
        assert a.get("fastpath_step") != "hily_run_finder_back"
        if a["fastpath_step"] == "hily_run_likes_sent_to_finder":
            assert a["action"] == "tap"
            assert a["x"] == 142 and a["y"] == 2190
            break
    assert any(a["fastpath_step"] == "hily_run_likes_sent_to_finder" for a in acts)


def test_likes_sent_finder_nav_bounded_no_back_loop():
    st: dict = {
        "hily_run": {
            "likes": 0,
            "sent": 5,
            "phase": "likes",
            "messages_complete": True,
            "msg_end": "sent 5/5",
        }
    }
    acts = []
    for _ in range(6):
        a = plan_hily_fixed_run(
            "fixed hily message 5 likes 30",
            LIKES_SENT,
            ["Opened Hily"],
            state=st,
            dry_run=False,
        )
        acts.append(a)
        assert a.get("button") != "back"
        if a.get("action") == "fail":
            break
    assert all(a.get("button") != "back" for a in acts)
    assert any(a["fastpath_step"] == "hily_run_likes_sent_to_finder" for a in acts)
    assert acts[-1]["fastpath_step"] == "hily_run_likes_sent_stuck"
    assert acts[-1]["action"] == "fail"


def test_on_finder_after_leave_likes_sent_taps_heart():
    st: dict = {
        "hily_run": {
            "likes": 0,
            "sent": 5,
            "phase": "likes",
            "messages_complete": True,
            "msg_end": "message limit reached, switched to likes",
            "_ls_finder_n": 1,
        }
    }
    act = plan_hily_fixed_run(
        "fixed hily message 5 likes 30",
        FINDER,
        ["Opened Hily", "Leave Likes sent"],
        state=st,
        dry_run=False,
    )
    assert act["fastpath_step"] == "hily_run_fixed_like_swipe"
    assert act["action"] == "tap"
