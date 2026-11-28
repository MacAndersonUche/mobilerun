"""Hinge Discover is the leftmost bottom-nav tab — never Matches.

Regression for 28 Nov 2026 task_dde81c0444a0fb3d: Discover was tapped on
PhonePilot before Hinge opened; Hinge landed on Matches; the photo-heart
ladder opened existing chats. Fix: require a post-open leftmost-H tap,
scale nav to screen size, allow empty-tree Discover in the tap firewall.
"""

from __future__ import annotations

from pathlib import Path

from backend.dm_heuristics import (
    hinge_discover_tab_xy,
    hinge_open_discover_tab,
)
from backend.hinge_fixed_first_contact import (
    DISCOVER_TAB_XY,
    plan_hinge_fixed_first_contact,
)
from backend.stuck_recovery import (
    _prefer_nav_for_instruction,
    find_bottom_nav_target,
    next_stuck_action,
)
from backend.tap_firewall import guard_tap_action

FIX = Path(__file__).resolve().parent / "fixtures" / "dm"


def test_discover_tab_map_is_leftmost_on_s21():
    """Verified S21+ map stays primary — leftmost of 5 tabs, never Matches."""
    x, y, src = hinge_discover_tab_xy("", screen_w=1080, screen_h=2400)
    assert (x, y) == DISCOVER_TAB_XY == (110, 2195)
    assert src == "xy"
    # Matches is ~70% width (754); Discover must stay in the left 28%.
    assert x < int(1080 * 0.28)
    assert x != 754


def test_discover_tab_scales_to_screen_size():
    x, y, src = hinge_discover_tab_xy("", screen_w=1440, screen_h=3200)
    assert src == "scaled"
    assert x == int(1440 * 0.09)
    assert y == int(3200 * 0.915)
    assert x < int(1440 * 0.28)


def test_discover_tab_prefers_a11y_leftmost_label():
    tree = """
    <hierarchy><w p="co.hinge.app" a="1" f="1">
      <n t="Matches" xy="754,2195" b="650,2120,860,2270" c="1"/>
      <n t="Discover" xy="97,2195" b="20,2120,180,2270" c="1"/>
      <n t="Standouts" xy="323,2195" b="220,2120,420,2270" c="1"/>
    </w></hierarchy>
    """
    x, y, src = hinge_discover_tab_xy(tree, screen_w=1080, screen_h=2400)
    assert src == "a11y"
    assert (x, y) == (97, 2195)
    assert x < 300


def test_hinge_open_discover_never_matches_coords():
    act = hinge_open_discover_tab(planner="test")
    assert act["action"] == "tap"
    assert act["label"] == "Discover"
    assert act["fastpath_step"] == "hinge_open_discover"
    assert (act["x"], act["y"]) == (110, 2195)
    assert act["x"] < 300


def test_pre_open_discover_tap_does_not_skip_post_open_nav():
    """task_dde81c: Discover on PhonePilot must not count after Opened Hinge."""
    tree = (FIX / "hinge_empty_tree.xml").read_text(encoding="utf-8")
    st = {"bulk_message_new": {"done": 0, "typed": False, "_opened_discover": True}}
    hist = [
        "tap(105,2196) — Open Hinge Discover tab (nav xy)",
        "Opened Hinge[co.hinge.app]",
    ]
    act = plan_hinge_fixed_first_contact(
        "send 5 first contact messages on hinge",
        tree,
        hist,
        state=st,
        package="co.hinge.app",
        dry_run=False,
        message="hey how are you",
        target=2,
    )
    assert act is not None
    assert act["action"] == "tap"
    assert act["fastpath_step"] == "hinge_open_discover"
    assert act["x"] < 300
    assert "discover" in (act.get("reason") or "").lower()


def test_post_open_discover_then_heart_on_empty_deck():
    tree = (FIX / "hinge_empty_tree.xml").read_text(encoding="utf-8")
    st = {"bulk_message_new": {"done": 0, "typed": False, "_opened_discover": True}}
    hist = [
        "Opened Hinge[co.hinge.app]",
        "tap(110,2195) — Open Hinge Discover tab (nav xy)",
    ]
    # First cycle: deck wait
    act = plan_hinge_fixed_first_contact(
        "send 2 first contact messages on hinge",
        tree,
        hist,
        state=st,
        package="co.hinge.app",
        dry_run=False,
        target=2,
    )
    assert act["action"] == "wait"
    act = plan_hinge_fixed_first_contact(
        "send 2 first contact messages on hinge",
        tree,
        hist,
        state=st,
        package="co.hinge.app",
        dry_run=False,
        target=2,
    )
    assert act["action"] == "tap"
    assert act["fastpath_step"] == "hinge_fixed_fc_photo_heart"


def test_executor_tapped_discover_history_reaches_photo_heart():
    """Live history is 'Tapped \"Discover\" — …', not 'tap(x,y) — …'.

    #127 only matched tap( form → Discover loop, never photo heart.
    """
    tree = (FIX / "hinge_empty_tree.xml").read_text(encoding="utf-8")
    st = {"bulk_message_new": {"done": 0, "typed": False, "_discover_waited": True}}
    hist = [
        "Opened Hinge[co.hinge.app]",
        'Tapped "Discover" — Open Hinge Discover tab (nav xy) '
        "(hinge_fixed_first_contact_no_llm_handoff)",
    ]
    act = plan_hinge_fixed_first_contact(
        "send 5 first contact messages on hinge",
        tree,
        hist,
        state=st,
        package="co.hinge.app",
        dry_run=False,
        message="hey how are you",
        target=2,
    )
    assert act is not None
    assert act["action"] == "tap"
    assert act["fastpath_step"] == "hinge_fixed_fc_photo_heart"
    assert act["x"] == 937
    assert act["y"] in (1356, 1528, 1180, 1010, 1680, 1790)
    assert "photo heart" in (act.get("reason") or "").lower()
    # Must NOT keep re-issuing Discover
    assert act["fastpath_step"] != "hinge_open_discover"


def test_mid_ladder_heart_not_stolen_by_discover_retry():
    """Baseline (~02:00 28 Nov): heart_tries > 0 continues the ladder.

    Even if Discover history matching were wrong, mid-ladder must not reset
    to Discover and wipe heart_tries.
    """
    tree = (FIX / "hinge_empty_tree.xml").read_text(encoding="utf-8")
    st = {
        "bulk_message_new": {
            "done": 0,
            "typed": False,
            "_opened_discover": True,
            "_discover_waited": True,
            "heart_tries": 2,
            "_heart_y": 1528,
            "awaiting_sheet": False,
        }
    }
    hist = [
        "Opened Hinge[co.hinge.app]",
        'Tapped "Discover" — Open Hinge Discover tab (nav xy)',
        "tap(937,1356) — Hinge Discover photo heart (937, 1356) to open like sheet",
        "tap(937,1528) — Hinge Discover photo heart (937, 1528) to open like sheet",
    ]
    act = plan_hinge_fixed_first_contact(
        "send 5 first contact messages on hinge",
        tree,
        hist,
        state=st,
        package="co.hinge.app",
        dry_run=False,
        message="hey how are you",
        target=2,
    )
    assert act["fastpath_step"] == "hinge_fixed_fc_photo_heart"
    assert act["y"] == 1180  # third rung
    assert st["bulk_message_new"]["heart_tries"] == 3


def test_reopen_requires_fresh_discover_before_heart():
    tree = (FIX / "hinge_empty_tree.xml").read_text(encoding="utf-8")
    st = {
        "bulk_message_new": {
            "done": 0,
            "typed": False,
            "_opened_discover": True,
            "heart_tries": 3,
        }
    }
    hist = [
        "Opened Hinge[co.hinge.app]",
        "tap(110,2195) — Open Hinge Discover tab (nav xy)",
        "Hinge Discover photo heart (937, 1356)",
        "Opened Hinge[co.hinge.app]",  # reopen after Back exited the app
    ]
    act = plan_hinge_fixed_first_contact(
        "send 5 first contact messages on hinge",
        tree,
        hist,
        state=st,
        package="co.hinge.app",
        dry_run=False,
        target=2,
    )
    assert act["fastpath_step"] == "hinge_open_discover"
    assert st["bulk_message_new"]["heart_tries"] == 0
    assert act["x"] < 300


def test_matches_screen_taps_leftmost_discover():
    tree = (FIX / "hinge_matches_your_turn.xml").read_text(encoding="utf-8")
    st = {"bulk_message_new": {"done": 0, "_opened_discover": True}}
    hist = [
        "Opened Hinge",
        "tap(110,2195) — Open Hinge Discover tab (nav xy)",
    ]
    act = plan_hinge_fixed_first_contact(
        "send 5 first contact messages on hinge",
        tree,
        hist,
        state=st,
        dry_run=False,
        target=5,
    )
    assert act["action"] == "tap"
    assert act["fastpath_step"] == "hinge_open_discover"
    assert act["x"] < 300
    assert "Matches" in (act.get("reason") or "")


def test_second_thread_back_taps_discover_not_exiting_app():
    tree = (FIX / "hinge_thread_composer.xml").read_text(encoding="utf-8")
    st = {
        "bulk_message_new": {
            "done": 0,
            "_opened_discover": True,
            "_thread_back_n": 1,
            "_recover_n": 1,
        }
    }
    hist = [
        "Opened Hinge",
        "tap(110,2195) — Open Hinge Discover tab (nav xy)",
        "Went back (GLOBAL_ACTION_BACK)",
    ]
    act = plan_hinge_fixed_first_contact(
        "send 5 first contact messages on hinge",
        tree,
        hist,
        state=st,
        dry_run=False,
        target=5,
    )
    assert act["action"] == "tap"
    assert act["fastpath_step"] == "hinge_open_discover"
    assert "never Back out of Hinge" in (act.get("reason") or "")


def test_tap_firewall_allows_discover_nav_on_empty_tree():
    empty = (FIX / "hinge_empty_tree.xml").read_text(encoding="utf-8")
    act = hinge_open_discover_tab(planner="test")
    out = guard_tap_action(act, empty, dry_run=False)
    assert out.get("action") == "tap"
    assert out.get("_tap_firewall") == "discover_nav_empty_allow"
    assert (out["x"], out["y"]) == (110, 2195)


def test_tap_firewall_allows_photo_heart_on_empty_tree():
    empty = (FIX / "hinge_empty_tree.xml").read_text(encoding="utf-8")
    out = guard_tap_action(
        {
            "action": "tap",
            "x": 937,
            "y": 1356,
            "reason": (
                "Hinge Discover photo heart (937, 1356) to open like sheet "
                "— try 1/6 (hinge_fixed_first_contact_no_llm_handoff)"
            ),
            "fastpath_step": "hinge_fixed_fc_photo_heart",
            "planner": "hinge_fixed_first_contact_no_llm_handoff",
        },
        empty,
        dry_run=False,
    )
    assert out.get("action") == "tap"
    assert out.get("_tap_firewall") == "hinge_photo_heart_empty_allow"
    assert (out["x"], out["y"]) == (937, 1356)


def test_tap_firewall_still_blocks_paid_on_empty_tree():
    empty = (FIX / "hinge_empty_tree.xml").read_text(encoding="utf-8")
    out = guard_tap_action(
        {
            "action": "tap",
            "x": 200,
            "y": 1200,
            "reason": "Send a Rose",
            "label": "Rose",
            "fastpath_step": "hinge_open_discover",
        },
        empty,
        dry_run=False,
    )
    assert out.get("action") == "fail"


def test_stuck_recovery_first_contact_prefers_discover_not_matches():
    prefs = _prefer_nav_for_instruction("send 5 first contact messages on hinge")
    assert prefs[0] == "discover"
    assert "matches" not in prefs


def test_stuck_recovery_unlabeled_discover_band_is_leftmost():
    state: dict = {}
    act = next_stuck_action(
        state,
        instruction="send 5 first contact messages on hinge",
        ui_tree="<hierarchy></hierarchy>",
        package="co.hinge.app",
        prefer_pkg="co.hinge.app",
        screen_w=1080,
        screen_h=2400,
    )
    # Advance until bottom_nav (may hit dismiss/back/scroll first)
    for _ in range(8):
        if act.get("_stuck") == "bottom_nav":
            break
        act = next_stuck_action(
            state,
            instruction="send 5 first contact messages on hinge",
            ui_tree="<hierarchy></hierarchy>",
            package="co.hinge.app",
            prefer_pkg="co.hinge.app",
            screen_w=1080,
            screen_h=2400,
        )
    assert act.get("_stuck") == "bottom_nav"
    assert act["x"] == int(1080 * 0.09)
    assert act["y"] == int(2400 * 0.915)
    assert act["x"] < 300


def test_find_bottom_nav_leftmost_when_prefer_discover():
    tree = """
    <hierarchy>
      <n t="" xy="754,2200" b="650,2120,860,2270" c="1"/>
      <n t="" xy="110,2200" b="40,2120,180,2270" c="1"/>
      <n t="" xy="540,2200" b="450,2120,630,2270" c="1"/>
    </hierarchy>
    """
    hit = find_bottom_nav_target(
        tree, prefer_labels=["discover"], screen_h=2400, screen_w=1080
    )
    assert hit is not None
    assert hit[0] == 110
