"""2026-12-01 Best Apps: Hinge selfhosted/heart-loop + Hily wrong-FG open.

Hinge (task_4620eb22bf0f37f6): after card 1, card 2 heart misses + overlay
Back on ai.mobilerun.selfhosted kicked Hinge to the launcher; foreign_n
reset on every brief Hinge flash and burned the 600s wall. Discover X
skip never ran.

Hily (task_06c718018b6bd241): started while phone still on co.hinge.app;
Activity coords tapped on Hinge → fail. Must open Hily first.
"""

from __future__ import annotations

from pathlib import Path

from backend.hily_fixed_first_contact import (
    ACTIVITY_TAB_XY,
    HILY_PKG,
    MAX_HILY_OPEN_TRIES,
    plan_hily_fixed_first_contact,
)
from backend.hinge_fixed_first_contact import (
    MAX_FOREIGN_RECOVER_CYCLES,
    PHOTO_HEART_LADDER,
    SKIP_XY,
    plan_hinge_fixed_first_contact,
)
from backend.overlay_dismiss import (
    detect_foreign_overlay,
    dismiss_foreign_overlays_before_plan,
    is_foreign_overlay_package,
)

FIX = Path(__file__).resolve().parent / "fixtures" / "dm"

HINGE_INSTR = 'send 5 first contact messages on hinge "hello pretty lady"'
HILY_INSTR = 'send 2 first contact messages on Hily "hey how are you"'
TEXT = "hello pretty lady"
HILY_TEXT = "hey how are you"


def _empty() -> str:
    return (FIX / "hinge_empty_tree.xml").read_text(encoding="utf-8")


def _hinge_with_selfhosted_active() -> str:
    """Like sheet open under our helper window — must NOT Back-dismiss."""
    return (
        '<hierarchy packages="co.hinge.app,ai.mobilerun.selfhosted" '
        'windows="2" empty="false">'
        '<w id="active" t="active" p="ai.mobilerun.selfhosted" f="1">'
        '<n t="PhonePilot" xy="540,200"/>'
        "</w>"
        '<w t="Hinge" p="co.hinge.app" f="0">'
        '<n t="Add a comment" xy="540,1100"/>'
        '<n t="Send Like" c="1" xy="686,1277"/>'
        "</w>"
        "</hierarchy>"
    )


def _launcher_tree() -> str:
    return (
        '<hierarchy packages="com.sec.android.app.launcher">'
        '<w id="active" p="com.sec.android.app.launcher" f="1">'
        '<n t="Search" xy="540,400"/>'
        "</w></hierarchy>"
    )


def _hinge_deck() -> str:
    return (
        '<hierarchy packages="co.hinge.app">'
        '<w id="active" p="co.hinge.app" f="1">'
        '<n t="Alex, 28" xy="300,800"/>'
        '<n d="Discover" xy="110,2195"/>'
        "</w></hierarchy>"
    )


def _hinge_st(**extra):
    bulk = {
        "done": 1,
        "typed": False,
        "_opened_discover": True,
        "_deck_seen": True,
        "_discover_waited": True,
        "awaiting_sheet": False,
        "heart_tries": 0,
        "text": TEXT,
        "card_fail_streak": 0,
    }
    bulk.update(extra)
    return {"bulk_message_new": bulk}


def _hinge_plan(tree: str, st: dict, hist: list):
    return plan_hinge_fixed_first_contact(
        HINGE_INSTR,
        tree,
        hist,
        state=st,
        package="co.hinge.app",
        dry_run=False,
        message=TEXT,
        target=5,
    )


def test_selfhosted_not_foreign_overlay_while_hinge_present():
    """Production: overlay_dismiss saw ai.mobilerun.selfhosted and Back×2."""
    assert not is_foreign_overlay_package("ai.mobilerun.selfhosted", "co.hinge.app")
    tree = _hinge_with_selfhosted_active()
    assert detect_foreign_overlay(tree, "co.hinge.app") is None
    assert (
        detect_foreign_overlay(
            tree,
            "co.hinge.app",
            reported_package="ai.mobilerun.selfhosted",
        )
        is None
    )
    calls: list = []

    def execute_action(_device, act):
        calls.append(act)
        return act.get("reason") or "ok"

    dismiss_foreign_overlays_before_plan(
        device_id="d",
        call_device=None,
        execute_action=execute_action,
        fetch_tree=lambda: {
            "tree": tree,
            "package": "ai.mobilerun.selfhosted",
            "empty": False,
        },
        ui_tree=tree,
        tree_info={
            "tree": tree,
            "package": "ai.mobilerun.selfhosted",
            "empty": False,
        },
        target_package="co.hinge.app",
        history=["Opened Hinge", "photo heart try 1/6"],
        state={},
    )
    assert calls == [], "must never Back-dismiss our own helper over Hinge"


def test_selfhosted_alone_still_not_back_dismissed():
    tree = (
        '<hierarchy packages="ai.mobilerun.selfhosted">'
        '<w id="active" p="ai.mobilerun.selfhosted" f="1">'
        '<n t="helper" xy="100,100"/>'
        "</w></hierarchy>"
    )
    assert detect_foreign_overlay(tree, "co.hinge.app") is None


def test_spay_still_foreign_over_hinge():
    """Regression: real overlays must still dismiss."""
    tree = (
        '<hierarchy packages="co.hinge.app,com.samsung.android.spay">'
        '<w id="active" p="com.samsung.android.spay" f="1">'
        '<n t="Samsung Pay" xy="540,1200"/>'
        "</w>"
        '<w p="co.hinge.app" f="0"><n t="Discover" xy="110,2195"/></w>'
        "</hierarchy>"
    )
    overlay = detect_foreign_overlay(tree, "co.hinge.app")
    assert overlay and "spay" in overlay.lower()


def test_exhausted_heart_ladder_skips_after_reopen_without_new_hearts():
    """PR #160 skip must survive warm reopen that used to wipe heart_tries."""
    st = _hinge_st(
        heart_tries=len(PHOTO_HEART_LADDER),
        _preserve_heart_tries=True,
        awaiting_sheet=False,
    )
    # Latest history entry is a recovery reopen — no photo heart after it.
    hist = [
        "Opened Hinge",
        "tap(110,2195) — Open Hinge Discover tab (nav xy)",
        "tap(937,1356) — Hinge Discover photo heart (937, 1356) to open like sheet — try 1/6",
        "tap(937,1790) — Hinge Discover photo heart (937, 1790) to open like sheet — try 6/6",
        "Screen still reads com.sec.android.app.launcher, not Hinge — reopen Hinge",
        "Opened Hinge",
    ]
    act = _hinge_plan(_empty(), st, hist)
    assert act["action"] == "tap"
    assert (act["x"], act["y"]) == SKIP_XY
    assert act["y"] != 1830
    assert act["fastpath_step"] == "hinge_fixed_fc_heart_fail"
    assert st["bulk_message_new"]["done"] == 1
    assert st["bulk_message_new"]["card_fail_streak"] == 1
    assert int(st["bulk_message_new"].get("skipped_n") or 0) >= 1


def test_foreign_recover_cycle_fails_instead_of_burning_wall():
    """Sticky cycle counter must not reset on brief Hinge trees."""
    st = _hinge_st(_foreign_cycle_n=MAX_FOREIGN_RECOVER_CYCLES)
    hist = ["Opened Hinge", "reopen Hinge"]
    act = _hinge_plan(_launcher_tree(), st, hist)
    assert act["action"] == "fail"
    assert act["fastpath_step"] == "hinge_fixed_fc_foreign_fail"
    assert "recovery loop" in (act.get("reason") or "").lower()
    assert st["bulk_message_new"]["done"] == 1


def test_foreign_reopen_preserves_mid_ladder_and_counts_cycle():
    st = _hinge_st(heart_tries=3, _foreign_n=2)
    hist = [
        "Opened Hinge",
        "tap(110,2195) — Open Hinge Discover tab",
        "tap(937,1356) — photo heart try 1/6",
    ]
    act = _hinge_plan(_launcher_tree(), st, hist)
    assert act["action"] == "open_app"
    assert act["package"] == "co.hinge.app"
    assert act["fastpath_step"] == "hinge_fixed_fc_foreign_open"
    bulk = st["bulk_message_new"]
    assert bulk["_foreign_cycle_n"] == 1
    assert bulk.get("_preserve_heart_tries") is True
    assert bulk["heart_tries"] == 3  # not wiped on the reopen plan

    # Land back on Hinge briefly — within-bout streak clears, cycle sticks.
    act2 = _hinge_plan(_hinge_deck(), st, hist + ["Opened Hinge"])
    assert act2["action"] == "tap"  # next heart rung, not Discover X rewind
    assert bulk.get("_foreign_cycle_n") == 1
    assert bulk.get("_foreign_n") is None
    # Mid-ladder preserved across reopen → next try is rung 4 (1-indexed try 4).
    assert "try 4/" in (act2.get("reason") or "")


def test_hily_opens_when_hinge_still_foreground():
    """Best Apps handoff: phone still on Hinge — open Hily, never Activity."""
    tree = (
        '<hierarchy packages="co.hinge.app">'
        '<w id="active" p="co.hinge.app" f="1">'
        '<n t="Discover" xy="110,2195"/>'
        '<n t="Alex, 28" xy="300,800"/>'
        "</w></hierarchy>"
    )
    st = {"bulk_message_new": {"done": 0, "text": HILY_TEXT}}
    act = plan_hily_fixed_first_contact(
        HILY_INSTR,
        tree,
        [],  # no "Opened Hily" — matches production history
        state=st,
        package="co.hinge.app",
        dry_run=False,
        message=HILY_TEXT,
        target=2,
    )
    assert act is not None
    assert act["action"] == "open_app"
    assert act["app"] == "Hily"
    assert act["package"] == HILY_PKG
    assert act["fastpath_step"] == "hily_fixed_fc_open"
    assert (act.get("x"), act.get("y")) != ACTIVITY_TAB_XY
    assert "not Hily" in (act.get("reason") or "")
    assert st["bulk_message_new"]["_hily_open_n"] == 1


def test_hily_open_fails_after_bounded_tries():
    tree = (
        '<hierarchy packages="co.hinge.app">'
        '<w id="active" p="co.hinge.app" f="1">'
        '<n t="Discover" xy="110,2195"/>'
        "</w></hierarchy>"
    )
    st = {"bulk_message_new": {"done": 0, "text": HILY_TEXT}}
    acts = []
    for _ in range(MAX_HILY_OPEN_TRIES + 1):
        acts.append(
            plan_hily_fixed_first_contact(
                HILY_INSTR,
                tree,
                [],
                state=st,
                package="co.hinge.app",
                dry_run=False,
                message=HILY_TEXT,
                target=2,
            )
        )
    assert all(a["action"] == "open_app" for a in acts[:MAX_HILY_OPEN_TRIES])
    assert acts[-1]["action"] == "fail"
    assert acts[-1]["fastpath_step"] == "hily_fixed_fc_open_fail"
    assert st["bulk_message_new"]["done"] == 0


def test_hily_on_own_package_still_taps_activity():
    """Fallback must not regress the working Finder → Activity path."""
    tree = (FIX / "hily_finder.xml").read_text(encoding="utf-8")
    st = {"bulk_message_new": {"done": 0, "text": HILY_TEXT}}
    act = plan_hily_fixed_first_contact(
        HILY_INSTR,
        tree,
        ["Opened Hily"],
        state=st,
        package="com.hily.app",
        dry_run=False,
        message=HILY_TEXT,
        target=2,
    )
    assert act is not None
    assert act["action"] == "tap"
    assert (act["x"], act["y"]) == ACTIVITY_TAB_XY
    assert act["fastpath_step"] == "hily_fixed_fc_activity"
    assert st["bulk_message_new"].get("_hily_open_n") is None
