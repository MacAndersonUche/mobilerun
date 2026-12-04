"""Hily first-contact: Likes sent → Message Before Match, cap 5, never Crush."""

from __future__ import annotations

from pathlib import Path

from backend.bulk_bench_heuristics import parse_bulk_goal, plan_bulk_bench
from backend.hily_fixed_first_contact import (
    ACTIVITY_TAB_XY,
    CRUSH_XY,
    DAILY_CAP,
    DISCOVER_TAB_XY,
    SEND_XY,
    _bottom_tab_xy,
    plan_hily_fixed_first_contact,
)

FIX = Path(__file__).resolve().parent / "fixtures" / "dm"


def test_parse_first_contact_hily_bank_and_cap():
    g = parse_bulk_goal("send 2 first contact messages on Hily")
    assert g is not None
    assert g["kind"] == "message_new"
    assert g["count"] == 2
    assert g["app"] == "hily"
    assert g["message"] == "hey how are you"
    assert DAILY_CAP == 5


def test_dry_mbm_sheet_never_types():
    tree = (FIX / "hily_mbm_shann.xml").read_text(encoding="utf-8")
    act = plan_bulk_bench(
        "send 2 first contact messages on Hily",
        tree,
        ["Opened Hily", "Open Hily Likes sent"],
        state={"bulk_message_new": {"done": 0, "text": "hey how are you"}},
        package="com.hily.app",
        dry_run=True,
    )
    assert act is not None
    assert act.get("action") == "done"
    assert act.get("dry_run_verified") is True
    assert act.get("would_send_text") == "hey how are you"
    assert "never typed" in (act.get("reason") or "").lower() or "never Crush" in (
        act.get("reason") or ""
    )


def test_live_mbm_types_then_sends_not_crush():
    tree = (FIX / "hily_mbm_shann.xml").read_text(encoding="utf-8")
    st = {"bulk_message_new": {"done": 0, "typed": False, "text": "hey how are you"}}
    act = plan_hily_fixed_first_contact(
        "send 2 first contact messages on Hily",
        tree,
        ["Opened Hily", "Open Hily Likes-sent chat_request"],
        state=st,
        package="com.hily.app",
        dry_run=False,
        message="hey how are you",
        target=2,
    )
    assert act is not None
    assert act.get("action") == "type"
    assert act.get("text") == "hey how are you"

    act2 = plan_hily_fixed_first_contact(
        "send 2 first contact messages on Hily",
        # The line is verified in the box: only then does Send happen.
        (FIX / "hily_mbm_typed.xml").read_text(encoding="utf-8"),
        ["Opened Hily", "Type MBM first-contact"],
        state=st,
        package="com.hily.app",
        dry_run=False,
        message="hey how are you",
        target=2,
    )
    assert act2 is not None
    assert act2.get("action") == "tap"
    assert (act2.get("x"), act2.get("y")) == SEND_XY
    assert (act2.get("x"), act2.get("y")) != CRUSH_XY
    # r45: counted once Hily confirms (sheet closed / box empty)
    assert st["bulk_message_new"]["done"] == 0
    assert st["bulk_message_new"]["awaiting_sent"] == "hey how are you"
    plan_hily_fixed_first_contact(
        "send 2 first contact messages on Hily",
        (FIX / "hily_likes_sent.xml").read_text(encoding="utf-8"),
        ["Hily Send first-contact 1/2"],
        state=st,
        package="com.hily.app",
        dry_run=False,
        message="hey how are you",
        target=2,
    )
    assert st["bulk_message_new"]["done"] == 1


def test_mbm_empty_box_retypes_never_sends():
    # PR #83 rule on Hily too: the type never landed, so Send must NOT be
    # tapped — retype, bounded, and nothing counts as sent.
    tree = (FIX / "hily_mbm_shann.xml").read_text(encoding="utf-8")
    st = {"bulk_message_new": {"done": 0, "typed": True, "text": "hey how are you"}}
    act = plan_hily_fixed_first_contact(
        "send 2 first contact messages on Hily",
        tree,
        ["Opened Hily", "Type MBM first-contact"],
        state=st,
        package="com.hily.app",
        dry_run=False,
        message="hey how are you",
        target=2,
    )
    assert act is not None
    assert act.get("action") == "type"
    assert act.get("text") == "hey how are you"
    assert st["bulk_message_new"]["done"] == 0
    assert not st["bulk_message_new"].get("awaiting_sent")


def test_allowance_zero_stops_without_send():
    tree = (FIX / "hily_mbm_allowance_0.xml").read_text(encoding="utf-8")
    act = plan_hily_fixed_first_contact(
        "send 2 first contact messages on Hily",
        tree,
        ["Opened Hily"],
        state={
            "bulk_message_new": {
                "done": 0,
                "typed": False,
                "text": "hi miss you look beautiful",
            }
        },
        dry_run=False,
        message="hello pretty lady",
        target=2,
    )
    assert act is not None
    assert act.get("stopped_reason") == "allowance_exhausted"
    assert (act.get("x"), act.get("y")) != SEND_XY
    assert (act.get("x"), act.get("y")) != CRUSH_XY


def test_likes_sent_taps_chat_request_not_crush():
    tree = (FIX / "hily_likes_sent.xml").read_text(encoding="utf-8")
    act = plan_hily_fixed_first_contact(
        "send 2 first contact messages on Hily",
        tree,
        ["Opened Hily", "Open Hily Activity"],
        state={"bulk_message_new": {"done": 0, "text": "hi miss you look beautiful"}},
        dry_run=False,
        message="hello pretty lady",
        target=2,
    )
    assert act is not None
    assert act.get("action") == "tap"
    assert (act.get("x"), act.get("y")) == (445, 925)
    assert (act.get("x"), act.get("y")) != CRUSH_XY
    assert "chat_request" in (act.get("reason") or "")


def test_not_for_you_dialog_taps_skip_profile():
    # X on a Likes-you card opens "Not for you?" — confirm with
    # "Skip profile" (video flow, description-only: no frame captured it).
    tree = (
        '<hierarchy packages="com.hily.app"><w p="com.hily.app" f="1">'
        '<n t="Not for you?" xy="540,900" b="80,800,1000,1000"/>'
        '<n t="Skip profile" c="1" xy="540,1200" b="300,1140,780,1260"/>'
        '<n t="Keep" c="1" xy="540,1400" b="300,1340,780,1460"/>'
        "</w></hierarchy>"
    )
    act = plan_hily_fixed_first_contact(
        "send 2 first contact messages on Hily",
        tree,
        ["Opened Hily"],
        state={"bulk_message_new": {"done": 0, "text": "hey how are you"}},
        dry_run=False,
        message="hey how are you",
        target=2,
    )
    assert act is not None
    assert act.get("action") == "tap"
    assert (act.get("x"), act.get("y")) == (540, 1200)
    assert "skip profile" in (act.get("reason") or "").lower()


def test_finder_opens_activity_not_crush():
    tree = '<hierarchy><w p="com.hily.app" f="1"><n t="Jorgia, 28" i="userNameAgeField"/><n i="ActionButton_CRUSH" c="1" xy="540,1959"/><n i="ActionButton_LIKE" c="1" xy="750,1959"/><n d="Finder" xy="142,2190"/></w></hierarchy>'
    act = plan_hily_fixed_first_contact(
        "send 2 first contact messages on Hily",
        tree,
        ["Opened Hily"],
        state={"bulk_message_new": {"done": 0, "text": "hey how are you"}},
        dry_run=False,
        message="hey how are you",
        target=2,
    )
    assert act is not None
    assert act.get("action") == "tap"
    assert (act.get("x"), act.get("y")) == ACTIVITY_TAB_XY
    assert (act.get("x"), act.get("y")) != CRUSH_XY


def test_activity_tab_fails_after_three_misses():
    # 25 Nov 2026: a tab tap that never lands repeated every cycle until
    # the executor's same-decision guard stopped the run. Now bounded —
    # 3 taps, then an honest fail.
    tree = '<hierarchy><w p="com.hily.app" f="1"><n t="Jorgia, 28" i="userNameAgeField"/><n i="ActionButton_CRUSH" c="1" xy="540,1959"/><n i="ActionButton_LIKE" c="1" xy="750,1959"/><n d="Finder" xy="142,2190"/></w></hierarchy>'
    st = {"bulk_message_new": {"done": 0, "text": "hey how are you"}}
    acts = [
        plan_hily_fixed_first_contact(
            "send 2 first contact messages on Hily",
            tree,
            ["Opened Hily"],
            state=st,
            dry_run=False,
            message="hey how are you",
            target=2,
        )
        for _ in range(4)
    ]
    assert [a["action"] for a in acts[:3]] == ["tap", "tap", "tap"]
    assert all((a["x"], a["y"]) == ACTIVITY_TAB_XY for a in acts[:3])
    assert acts[3]["action"] == "fail"
    assert "Activity tab did not open" in (acts[3].get("reason") or "")
    assert st["bulk_message_new"]["done"] == 0


def test_likes_sent_tab_fails_after_three_misses():
    tree = (
        '<hierarchy packages="com.hily.app"><w p="com.hily.app">'
        '<n t="Activity" xy="540,100"/><n t="Visitors" xy="540,300"/>'
        "</w></hierarchy>"
    )
    st = {"bulk_message_new": {"done": 0, "text": "hey how are you"}}
    acts = [
        plan_hily_fixed_first_contact(
            "send 2 first contact messages on Hily",
            tree,
            ["Opened Hily", "Open Hily Activity"],
            state=st,
            dry_run=False,
            message="hey how are you",
            target=2,
        )
        for _ in range(4)
    ]
    assert [a["action"] for a in acts[:3]] == ["tap", "tap", "tap"]
    assert all((a["x"], a["y"]) == (900, 265) for a in acts[:3])
    assert acts[3]["action"] == "fail"
    assert "Likes sent tab did not open" in (acts[3].get("reason") or "")
    assert st["bulk_message_new"]["done"] == 0


def test_bottom_tab_xy_old_nav_order():
    """Pre–4 Dec 2026: Activity ≈739, Discover ≈540."""
    tree = (FIX / "hily_nav_old_order.xml").read_text(encoding="utf-8")
    ax, ay = _bottom_tab_xy(tree, "bottomNavTab_4", "Activity", ACTIVITY_TAB_XY)
    dx, dy = _bottom_tab_xy(tree, "bottomNavTab_7", "Discover", DISCOVER_TAB_XY)
    assert abs(ax - 739) <= 2
    assert abs(dx - 540) <= 2
    assert 2100 <= ay <= 2260 and 2100 <= dy <= 2260

    act = plan_hily_fixed_first_contact(
        "send 2 first contact messages on Hily",
        tree,
        ["Opened Hily"],
        state={"bulk_message_new": {"done": 0, "text": "hey how are you"}},
        dry_run=False,
        message="hey how are you",
        target=2,
        package="com.hily.app",
    )
    assert act is not None
    assert act.get("action") == "tap"
    assert abs(int(act["x"]) - 739) <= 2
    assert act.get("fastpath_step") == "hily_fixed_fc_activity"


def test_bottom_tab_xy_new_nav_order_dec4():
    """4 Dec 2026 reorder: Activity ≈341, Discover ≈739 (ids unchanged)."""
    tree = (FIX / "hily_nav_new_order.xml").read_text(encoding="utf-8")
    ax, ay = _bottom_tab_xy(tree, "bottomNavTab_4", "Activity", ACTIVITY_TAB_XY)
    dx, dy = _bottom_tab_xy(tree, "bottomNavTab_7", "Discover", DISCOVER_TAB_XY)
    assert abs(ax - 341) <= 2
    assert abs(dx - 739) <= 2
    assert 2100 <= ay <= 2260 and 2100 <= dy <= 2260
    # Hardcoded 740 would hit Discover on the new layout — must not.
    assert abs(ax - 740) > 50

    act = plan_hily_fixed_first_contact(
        "send 2 first contact messages on Hily",
        tree,
        ["Opened Hily"],
        state={"bulk_message_new": {"done": 0, "text": "hey how are you"}},
        dry_run=False,
        message="hey how are you",
        target=2,
        package="com.hily.app",
    )
    assert act is not None
    assert act.get("action") == "tap"
    assert abs(int(act["x"]) - 341) <= 2
    assert act.get("fastpath_step") == "hily_fixed_fc_activity"
