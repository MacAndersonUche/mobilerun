"""Hinge first-contact: type-timeout / verify recovery + consecutive-fail cap.

Regression for 30 Nov 2026 task_b6c2c484973ebdbb: a TimeoutError mid
``_type_on_keyboard`` left ``_bc=typed`` with no Typed history row, and
``hinge_fixed_fc_bc_type_fail`` aborted the whole job after 3/5 confirmed
sends. Recovery must retry key-by-key typing, then skip the card (never
count it, never Rose), and only fail after a streak of card failures.
"""

from __future__ import annotations

from pathlib import Path

from backend.hinge_fixed_first_contact import (
    MAX_BC_TYPE_TRIES,
    MAX_CARD_FAIL_STREAK,
    PHOTO_HEART_LADDER,
    SKIP_XY,
    plan_hinge_fixed_first_contact,
)

FIX = Path(__file__).resolve().parent / "fixtures" / "dm"
R53 = Path(__file__).resolve().parent / "fixtures" / "r53"

INSTR = 'send 5 first contact messages on hinge "hello pretty lady"'
TEXT = "hello pretty lady"


def _kb_tree() -> str:
    return (R53 / "hinge_inline_panel_keyboard_blind.xml").read_text(encoding="utf-8")


def _empty() -> str:
    return (FIX / "hinge_empty_tree.xml").read_text(encoding="utf-8")


def _st(**extra):
    bulk = {
        "done": 3,
        "typed": False,
        "_opened_discover": True,
        "_deck_seen": True,
        "_discover_waited": True,
        "awaiting_sheet": True,
        "heart_tries": 1,
        "_heart_y": 1356,
        "text": TEXT,
        "card_fail_streak": 0,
    }
    bulk.update(extra)
    return {"bulk_message_new": bulk}


def _plan(tree: str, st: dict, hist: list, **kw):
    return plan_hinge_fixed_first_contact(
        INSTR,
        tree,
        hist,
        state=st,
        package="co.hinge.app",
        dry_run=False,
        message=TEXT,
        target=5,
        **kw,
    )


def test_bc_type_timeout_retries_then_skips_card():
    """No Typed history after type_keys → retry once, then Back-skip."""
    tree = _kb_tree()
    st = _st(_bc="typed", typed=True, _bc_type_tries=1)
    hist = [
        "Opened Hinge",
        "tap(110,2195) — Open Hinge Discover tab (nav xy)",
        "tap(937,1356) — Hinge Discover photo heart",
        # Executor timed out mid-type — no Typed "…" row.
        "exec_handoff: Command tap timed out after 12s",
    ]
    act = _plan(tree, st, hist)
    assert act["action"] == "type_keys"
    assert act["text"] == TEXT
    assert act.get("humanize") is False
    assert act.get("clear_keys", 0) > 0
    assert act["fastpath_step"] == "hinge_fixed_fc_bc_type"
    assert "retry" in (act.get("reason") or "").lower()
    assert st["bulk_message_new"]["_bc_type_tries"] == 2
    assert st["bulk_message_new"]["done"] == 3  # never counted

    # Second miss with tries exhausted → Back out, arm Discover X.
    st2 = _st(_bc="typed", typed=True, _bc_type_tries=MAX_BC_TYPE_TRIES)
    act2 = _plan(tree, st2, hist)
    assert act2["action"] == "press_button"
    assert act2["button"] == "back"
    assert act2["fastpath_step"] == "hinge_fixed_fc_bc_type_fail"
    bulk = st2["bulk_message_new"]
    assert bulk["done"] == 3
    assert bulk["card_fail_streak"] == 1
    assert bulk.get("_pending_skip") is True
    assert bulk.get("_bc") == ""
    # Dismiss via Back only — never a Send Like / Send a Rose tap.
    assert act2.get("x") is None and act2.get("y") is None
    assert "never Send Like" in (act2.get("reason") or "")


def test_bc_type_verify_fail_retries_then_skips():
    """Vision gate NO on comment text → retry type, then skip."""
    tree = _kb_tree()
    st = _st(
        _bc="send_tapped",
        typed=True,
        _bc_type_tries=1,
        _vision_last={"tag": "hinge_comment_typed", "ok": False, "raw": "NO"},
    )
    hist = [f'Typed "{TEXT}"', "vision_check[hinge_comment_typed]=NO"]
    act = _plan(tree, st, hist)
    assert act["action"] == "type_keys"
    assert act["fastpath_step"] == "hinge_fixed_fc_bc_type"
    assert st["bulk_message_new"]["_bc"] == "typed"

    st2 = _st(
        _bc="send_tapped",
        typed=True,
        _bc_type_tries=MAX_BC_TYPE_TRIES,
        _vision_last={"tag": "hinge_comment_typed", "ok": False, "raw": "NO"},
    )
    act2 = _plan(tree, st2, hist)
    assert act2["action"] == "press_button"
    assert act2["button"] == "back"
    assert act2["fastpath_step"] == "hinge_fixed_fc_bc_verify_fail"
    assert st2["bulk_message_new"]["done"] == 3
    assert st2["bulk_message_new"]["card_fail_streak"] == 1


def test_pending_skip_after_back_taps_discover_x_not_rewind():
    st = _st(
        awaiting_sheet=False,
        _pending_skip=True,
        last_skip_reason="comment did not land",
        card_fail_streak=1,
        _bc="",
    )
    act = _plan(_empty(), st, ["Opened Hinge", "Back out of like sheet"])
    assert act["action"] == "tap"
    assert (act["x"], act["y"]) == SKIP_XY
    assert act["y"] != 1830  # never Rewind
    assert act["fastpath_step"] == "hinge_fixed_fc_skip_after_back"
    # Follow-up X must not bump the streak again.
    assert st["bulk_message_new"]["card_fail_streak"] == 1
    assert st["bulk_message_new"].get("_pending_skip") is None


def test_card_fail_streak_caps_and_stops_job():
    tree = _kb_tree()
    st = _st(
        _bc="typed",
        typed=True,
        _bc_type_tries=MAX_BC_TYPE_TRIES,
        card_fail_streak=MAX_CARD_FAIL_STREAK - 1,
    )
    hist = ["exec_handoff: Command tap timed out after 12s"]
    act = _plan(tree, st, hist)
    assert act["action"] == "fail"
    assert act["fastpath_step"] == "hinge_fixed_fc_card_fail_streak"
    assert "in a row" in (act.get("reason") or "").lower()
    assert st["bulk_message_new"]["done"] == 3
    assert st["bulk_message_new"]["card_fail_streak"] == MAX_CARD_FAIL_STREAK


def test_confirmed_send_resets_card_fail_streak():
    tree = _kb_tree()
    st = _st(
        _bc="probe",
        typed=True,
        card_fail_streak=2,
        _vision_last={"tag": "hinge_rose_probe", "ok": False, "raw": "NO"},
    )
    hist = [f'Typed "{TEXT}"', "Tapped Send Like"]
    act = _plan(tree, st, hist)
    assert act["fastpath_step"] == "hinge_fixed_fc_bc_sent"
    assert st["bulk_message_new"]["done"] == 4
    assert st["bulk_message_new"]["card_fail_streak"] == 0


def test_heart_ladder_exhaust_skips_card_not_abort():
    st = _st(
        awaiting_sheet=False,
        heart_tries=len(PHOTO_HEART_LADDER),
        card_fail_streak=0,
        _bc="",
        typed=False,
    )
    # Include photo-heart history after open so the reopen guard does not
    # clear a exhausted ladder as "stale from a previous open".
    hist = [
        "Opened Hinge",
        "tap(110,2195) — Open Hinge Discover tab (nav xy)",
        "tap(937,1356) — Hinge Discover photo heart (937, 1356) to open like sheet — try 1/6",
        "tap(937,1528) — Hinge Discover photo heart (937, 1528) to open like sheet — try 2/6",
    ]
    act = _plan(_empty(), st, hist)
    assert act["action"] == "tap"
    assert (act["x"], act["y"]) == SKIP_XY
    assert act["y"] != 1830  # never Rewind
    assert act["fastpath_step"] == "hinge_fixed_fc_heart_fail"
    assert st["bulk_message_new"]["done"] == 3
    assert st["bulk_message_new"]["card_fail_streak"] == 1
    assert st["bulk_message_new"]["heart_tries"] == 0


def test_successful_typed_still_sends_like():
    """Landed Typed history still proceeds to gated Send Like."""
    tree = _kb_tree()
    st = _st(_bc="typed", typed=True, _bc_type_tries=1)
    hist = [f'Typed "{TEXT}"']
    act = _plan(tree, st, hist)
    assert act["action"] == "tap"
    assert act["fastpath_step"] == "hinge_fixed_fc_bc_send"
    assert (act["x"], act["y"]) == (686, 1277)
    assert act.get("_vision_gate") is True
    assert st["bulk_message_new"]["done"] == 3
