"""Yubo first-contact: New friends Say-hello thread; never Blast/Yubucks/Infinity."""

from __future__ import annotations

from pathlib import Path

from backend.bulk_bench_heuristics import parse_bulk_goal, plan_bulk_bench
from backend.yubo_fixed_first_contact import (
    SEND_XY,
    YUBUCKS_XY,
    plan_yubo_fixed_first_contact,
)

FIX = Path(__file__).resolve().parent / "fixtures" / "dm"


def test_parse_first_contact_yubo():
    g = parse_bulk_goal("send 2 first contact messages on Yubo")
    assert g is not None
    assert g["kind"] == "message_new"
    assert g["count"] == 2
    assert g["app"] == "yubo"
    assert g["message"] == "hey how are you"


def test_dry_say_hello_never_types():
    tree = (FIX / "yubo_say_hello.xml").read_text(encoding="utf-8")
    act = plan_bulk_bench(
        "send 2 first contact messages on Yubo",
        tree,
        ["Opened Yubo", "Open Yubo New friends contact"],
        state={
            "yubo_card": {
                "sent": 0,
                "cards": 0,
                "phase": "open",
                "text": "hey how are you",
            }
        },
        package="co.yellw.yellowapp",
        dry_run=True,
    )
    assert act is not None
    assert act.get("action") == "done"
    assert act.get("dry_run_verified") is True
    assert act.get("would_send_text") == "hey how are you"


def test_live_types_then_sends_not_yubucks():
    tree = (FIX / "yubo_say_hello.xml").read_text(encoding="utf-8")
    st = {"bulk_message_new": {"done": 0, "typed": False, "text": "hey how are you"}}
    act = plan_yubo_fixed_first_contact(
        "send 2 first contact messages on Yubo",
        tree,
        ["Opened Yubo"],
        state=st,
        dry_run=False,
        message="hey how are you",
        target=2,
    )
    assert act is not None
    # Always focus once even when the fixture EditText is focused.
    assert act.get("fastpath_step") == "yubo_fixed_fc_focus"
    act = plan_yubo_fixed_first_contact(
        "send 2 first contact messages on Yubo",
        tree,
        ["Focus the Yubo message box"],
        state=st,
        dry_run=False,
        message="hey how are you",
        target=2,
    )
    assert act.get("action") == "type"
    assert act.get("text") == "hey how are you"
    assert act.get("x") == 666 and act.get("y") == 1335


def test_unfocused_composer_focuses_before_type():
    """Always focus before type — tree focused flag is ignored."""
    tree = (FIX / "yubo_say_hello.xml").read_text(encoding="utf-8")
    unfocused = tree.replace('e="1" f="1"', 'e="1"', 1)
    if unfocused == tree:
        unfocused = tree.replace(' f="1"', "", 1)
    st = {"bulk_message_new": {"done": 0, "typed": False, "text": "hey how are you"}}
    act = plan_yubo_fixed_first_contact(
        "send 2 first contact messages on Yubo",
        unfocused,
        ["Opened Yubo"],
        state=st,
        dry_run=False,
        message="hey how are you",
        target=2,
    )
    assert act is not None
    assert act.get("fastpath_step") == "yubo_fixed_fc_focus"
    assert act.get("action") == "tap" and act.get("x") == 666
    act2 = plan_yubo_fixed_first_contact(
        "send 2 first contact messages on Yubo",
        tree,
        ["Focus the Yubo message box"],
        state=st,
        dry_run=False,
        message="hey how are you",
        target=2,
    )
    assert act2 is not None
    assert act2.get("action") == "type"
    assert act2.get("text") == "hey how are you"
    assert act2.get("x") == 666 and act2.get("y") == 1335


def test_live_types_then_sends_continues():
    tree = (FIX / "yubo_say_hello.xml").read_text(encoding="utf-8")
    st = {"bulk_message_new": {"done": 0, "typed": True, "text": "hey how are you"}}
    act2 = plan_yubo_fixed_first_contact(
        "send 2 first contact messages on Yubo",
        (FIX / "yubo_say_hello_typed.xml").read_text(encoding="utf-8"),
        ["Type Yubo first-contact"],
        state=st,
        dry_run=False,
        message="hey how are you",
        target=2,
    )
    assert act2 is not None
    assert act2.get("action") == "tap"
    assert act2.get("x") == SEND_XY[0]
    assert abs(int(act2.get("y")) - SEND_XY[1]) <= 2
    assert (act2.get("x"), act2.get("y")) != YUBUCKS_XY
    assert st["bulk_message_new"]["done"] == 0
    assert st["bulk_message_new"]["awaiting_sent"] == "hey how are you"
    plan_yubo_fixed_first_contact(
        "send 2 first contact messages on Yubo",
        tree,
        ["Yubo Send first-contact 1/2"],
        state=st,
        dry_run=False,
        message="hey how are you",
        target=2,
    )
    assert st["bulk_message_new"]["done"] == 1


def test_live_empty_box_retypes_never_sends():
    # PR #83 rule on Yubo too: the type never landed, so Send must NOT be
    # tapped — retype, bounded, and nothing counts as sent.
    tree = (FIX / "yubo_say_hello.xml").read_text(encoding="utf-8")
    st = {
        "bulk_message_new": {
            "done": 0,
            "typed": True,
            "composer_focused": True,
            "text": "hey how are you",
        }
    }
    act = plan_yubo_fixed_first_contact(
        "send 2 first contact messages on Yubo",
        tree,
        ["Type Yubo first-contact"],
        state=st,
        dry_run=False,
        message="hey how are you",
        target=2,
    )
    assert act is not None
    assert act.get("action") == "type"
    assert act.get("text") == "hey how are you"
    assert st["bulk_message_new"]["done"] == 0
    assert not st["bulk_message_new"].get("awaiting_sent")


def test_still_in_box_after_retry_skips_current_contact():
    tree = (FIX / "yubo_say_hello_typed.xml").read_text(encoding="utf-8")
    st = {
        "bulk_message_new": {
            "done": 0,
            "typed": True,
            "awaiting_sent": "hey how are you",
            "send_retry": 1,
            "text": "hey how are you",
        }
    }
    act = plan_yubo_fixed_first_contact(
        "send 2 first contact messages on Yubo",
        tree,
        ["Yubo Send first-contact 1/2", "Yubo Send again"],
        state=st,
        dry_run=False,
        message="hey how are you",
        target=2,
    )
    assert act is not None
    assert act.get("fastpath_step") == "yubo_fixed_fc_skip_current"
    assert act.get("action") == "press_button"
    assert act.get("button") == "back"
    assert st["bulk_message_new"]["skipped_n"] == 1


def test_new_friends_taps_person_not_reactions_or_infinity():
    tree = (FIX / "yubo_new_friends.xml").read_text(encoding="utf-8")
    act = plan_yubo_fixed_first_contact(
        "send 2 first contact messages on Yubo",
        tree,
        ["Opened Yubo", "Open Yubo Chat tab"],
        state={"bulk_message_new": {"done": 0, "text": "hi miss you look beautiful"}},
        dry_run=False,
        message="hello pretty lady",
        target=2,
    )
    assert act is not None
    assert act.get("action") == "tap"
    assert (act.get("x"), act.get("y")) == (458, 420)
    reason = (act.get("reason") or "").lower()
    assert "new friends" in reason


def test_direct_sheet_selects_direct_not_blast():
    tree = (FIX / "yubo_direct_sheet.xml").read_text(encoding="utf-8")
    act = plan_yubo_fixed_first_contact(
        "send 2 first contact messages on Yubo",
        tree,
        ["Opened Yubo", "Tap Send a message"],
        state={
            "bulk_message_new": {
                "done": 0,
                "typed": False,
                "text": "hi miss you look beautiful",
            }
        },
        dry_run=False,
        message="hi miss you look beautiful",
        target=2,
    )
    assert act is not None
    assert act.get("action") == "tap"
    # Unselected Direct in the fixture is (855, 656)
    assert (act.get("x"), act.get("y")) == (855, 656)
    assert "direct" in (act.get("reason") or "").lower()
    assert (
        "blast" in (act.get("reason") or "").lower()
        or "never" in (act.get("reason") or "").lower()
    )


def test_infinity_backs_out():
    tree = (FIX / "yubo_popup_infinity.xml").read_text(encoding="utf-8")
    act = plan_yubo_fixed_first_contact(
        "send 2 first contact messages on Yubo",
        tree,
        ["Opened Yubo"],
        state={"bulk_message_new": {"done": 0, "text": "hey how are you"}},
        dry_run=False,
        message="hey how are you",
        target=2,
    )
    assert act is not None
    assert act.get("action") == "press_button"
    assert act.get("button") == "back"
    assert act.get("stopped_reason") == "paywall"
