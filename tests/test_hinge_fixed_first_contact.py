"""Hinge first-contact: fixed photo heart + comment + Send Like, never Rose."""

from __future__ import annotations

from pathlib import Path

from backend.bulk_bench_heuristics import parse_bulk_goal, plan_bulk_bench
from backend.hinge_fixed_first_contact import (
    COMMENT_XY,
    MESSAGE_BANK,
    PHOTO_HEART_LADDER,
    PHOTO_HEART_XY,
    ROSE_BOUNDS,
    SEND_LIKE_XY,
    in_rose_bounds,
    plan_hinge_fixed_first_contact,
)

FIX = Path(__file__).resolve().parent / "fixtures" / "dm"


def test_parse_first_contact_uses_message_bank():
    g = parse_bulk_goal("send 2 first contact messages on Hinge")
    assert g is not None
    assert g["kind"] == "message_new"
    assert g["count"] == 2
    assert g["app"] == "hinge"
    assert g["contact_scope"] == "new"
    assert g["first_contact"] is True
    assert g["message"] == MESSAGE_BANK[0]


def test_parse_first_contact_respects_quoted_bank_line():
    g = parse_bulk_goal(
        'send 2 first-contact messages "hi miss you look beautiful" on Hinge'
    )
    assert g is not None
    assert g["message"] == "hi miss you look beautiful"
    assert g["count"] == 2
    assert g["app"] == "hinge"


def test_live_empty_discover_taps_photo_heart_not_vision():
    tree = (FIX / "hinge_empty_tree.xml").read_text(encoding="utf-8")
    st = {
        "bulk_message_new": {
            "done": 0,
            "typed": False,
            "_opened_discover": True,
            "text": "hi miss you look beautiful",
        }
    }
    # First cycle after the Discover tab tap: wait once for the deck to
    # load (25 Nov 2026: the live run tapped the heart straight into a
    # still-loading screen).
    act = plan_bulk_bench(
        "send 2 first contact messages on Hinge",
        tree,
        ["Opened Hinge", "tap(110,2195) — Open Hinge Discover tab (nav xy)"],
        state=st,
        package="co.hinge.app",
        dry_run=False,
    )
    assert act is not None
    assert act.get("action") == "wait"
    assert act.get("fastpath_step") == "hinge_fixed_fc_discover_wait"
    # Deck loaded: the heart ladder starts at the mapped position.
    act = plan_bulk_bench(
        "send 2 first contact messages on Hinge",
        tree,
        ["Opened Hinge", "tap(110,2195) — Open Hinge Discover tab (nav xy)"],
        state=st,
        package="co.hinge.app",
        dry_run=False,
    )
    assert act is not None
    assert act.get("action") == "tap"
    assert (act.get("x"), act.get("y")) == PHOTO_HEART_XY
    assert not act.get("needs_vision")
    assert not act.get("_force_vision")
    assert "photo heart" in (act.get("reason") or "").lower()
    assert act.get("planner", "").endswith("_no_llm_handoff")


def test_photo_heart_ladder_tries_each_position_once_then_fails():
    # r53 (live 27 Nov 2026): on Discover the heart opens the inline comment
    # panel but Hinge's Compose tree stays blind, so the planner no longer
    # walks the heart ladder on a blind tree (that tapped the card behind
    # the open panel). One heart tap, wait, focus the box under the heart,
    # then stop honestly — never the same heart tap repeated.
    tree = (FIX / "hinge_empty_tree.xml").read_text(encoding="utf-8")
    st = {
        "bulk_message_new": {
            "done": 0,
            "typed": False,
            "_opened_discover": True,
            "text": "hi miss you look beautiful",
        }
    }
    hist = ["Opened Hinge", "tap(110,2195) — Open Hinge Discover tab (nav xy)"]
    acts = []
    for _ in range(7):
        act = plan_bulk_bench(
            "send 2 first contact messages on Hinge",
            tree,
            hist,
            state=st,
            package="co.hinge.app",
            dry_run=False,
        )
        assert act is not None
        acts.append(act)
        if act["action"] == "tap":
            hist.append(f"tap({act['x']},{act['y']}) — {act['reason']}")
    assert acts[0]["action"] == "wait"  # deck loading wait
    hearts = [a for a in acts if a.get("fastpath_step") == "hinge_fixed_fc_photo_heart"]
    assert len(hearts) == 1 and (hearts[0]["x"], hearts[0]["y"]) == PHOTO_HEART_XY
    focus = [a for a in acts if a.get("fastpath_step") == "hinge_fixed_fc_blind_focus"]
    assert focus and all(a["y"] == PHOTO_HEART_XY[1] + 200 for a in focus)
    assert acts[-1]["action"] == "fail"
    assert all(
        not in_rose_bounds(a.get("x"), a.get("y")) for a in acts if a["action"] == "tap"
    )


def test_heart_ladder_resets_when_sheet_opens():
    # One heart tap, then the sheet appears: the planner types the comment
    # (never fails) and the ladder resets for the next profile.
    tree = (FIX / "hinge_empty_tree.xml").read_text(encoding="utf-8")
    st = {
        "bulk_message_new": {
            "done": 0,
            "typed": False,
            "_opened_discover": True,
            "text": "hi miss you look beautiful",
        }
    }
    hist = ["Opened Hinge", "tap(110,2195) — Open Hinge Discover tab (nav xy)"]
    plan_bulk_bench(
        "send 2 first contact messages on Hinge",
        tree,
        hist,
        state=st,
        package="co.hinge.app",
        dry_run=False,
    )  # wait
    act = plan_bulk_bench(
        "send 2 first contact messages on Hinge",
        tree,
        hist,
        state=st,
        package="co.hinge.app",
        dry_run=False,
    )  # heart try 1
    assert (act.get("x"), act.get("y")) == PHOTO_HEART_XY
    assert st["bulk_message_new"]["heart_tries"] == 1
    sheet = (FIX / "hinge_like_sheet.xml").read_text(encoding="utf-8")
    act2 = plan_hinge_fixed_first_contact(
        "send 2 first contact messages on Hinge",
        sheet,
        hist + ["Hinge Discover photo heart"],
        state=st,
        package="co.hinge.app",
        dry_run=False,
        message="hi miss you look beautiful",
        target=2,
    )
    assert act2 is not None
    assert act2.get("action") == "type"
    assert st["bulk_message_new"]["heart_tries"] == 0


def test_likes_you_discover_tab_fails_after_three_misses():
    tree = (
        'n text="Likes You" n text="Boost" n text="Upgrade to HingeX" '
        'package="co.hinge.app"'
    )
    st = {"bulk_message_new": {"done": 0, "text": "hi miss you look beautiful"}}
    acts = [
        plan_hinge_fixed_first_contact(
            "send 2 first contact messages on Hinge",
            tree,
            ["Opened Hinge"],
            state=st,
            dry_run=False,
            message="hey how are you",
            target=2,
        )
        for _ in range(4)
    ]
    assert all(a is not None for a in acts)
    assert [a["action"] for a in acts[:3]] == ["tap", "tap", "tap"]
    assert all((a["x"], a["y"]) == (110, 2195) for a in acts[:3])
    assert acts[3]["action"] == "fail"
    assert "Likes You" in (acts[3].get("reason") or "")
    assert st["bulk_message_new"]["done"] == 0


def test_dry_empty_discover_does_not_tap_or_type():
    tree = (FIX / "hinge_empty_tree.xml").read_text(encoding="utf-8")
    act = plan_bulk_bench(
        "send 2 first contact messages on Hinge",
        tree,
        ["Opened Hinge"],
        state={
            "bulk_message_new": {"done": 0, "text": MESSAGE_BANK[0]},
        },
        package="co.hinge.app",
        dry_run=True,
    )
    assert act is not None
    assert act.get("action") == "done"
    assert act.get("dry_run") is True
    assert act.get("dry_run_verified") is True
    assert act.get("would_send_text") == MESSAGE_BANK[0]
    assert "never Rose" in (act.get("reason") or "") or "never typed" in (
        act.get("reason") or ""
    )


def test_like_sheet_types_then_send_like_not_rose():
    tree = (FIX / "hinge_like_sheet.xml").read_text(encoding="utf-8")
    st = {
        "bulk_message_new": {
            "done": 0,
            "typed": False,
            "text": "hi miss you look beautiful",
        }
    }
    act = plan_hinge_fixed_first_contact(
        "send 2 first contact messages on Hinge",
        tree,
        ["Opened Hinge", "Hinge Discover photo heart", "Focus Add a comment field"],
        state=st,
        package="co.hinge.app",
        dry_run=False,
        message="hi miss you look beautiful",
        target=2,
    )
    assert act is not None
    assert act.get("action") == "type"
    assert act.get("text") == "hi miss you look beautiful"
    # Discover typing is a paste (one commit), never chunked human-paced.
    assert act.get("humanize") is False

    # The same empty box again: the type never landed, so Send Like must
    # NOT be tapped and nothing must count as sent — retype, bounded.
    act_empty = plan_hinge_fixed_first_contact(
        "send 2 first contact messages on Hinge",
        tree,
        ["Opened Hinge", "Type like-sheet comment"],
        state=st,
        package="co.hinge.app",
        dry_run=False,
        message="hi miss you look beautiful",
        target=2,
    )
    assert act_empty is not None
    assert act_empty.get("action") == "type"
    assert st["bulk_message_new"]["done"] == 0

    # Only once the line is verified in the box does Send Like happen.
    typed_tree = (FIX / "hinge_like_sheet_typed.xml").read_text(encoding="utf-8")
    act2 = plan_hinge_fixed_first_contact(
        "send 2 first contact messages on Hinge",
        typed_tree,
        ["Opened Hinge", "Type like-sheet comment"],
        state=st,
        package="co.hinge.app",
        dry_run=False,
        message="hi miss you look beautiful",
        target=2,
    )
    assert act2 is not None
    assert act2.get("action") == "tap"
    assert not in_rose_bounds(int(act2["x"]), int(act2["y"]))
    assert int(act2["x"]) == SEND_LIKE_XY[0] or "Send Like" in (
        act2.get("reason") or ""
    )
    assert "Rose" in (act2.get("reason") or "")  # "never Rose"
    x0, y0, x1, y1 = ROSE_BOUNDS
    assert not (x0 <= int(act2["x"]) <= x1 and y0 <= int(act2["y"]) <= y1)
    assert st["bulk_message_new"]["done"] == 1


def test_likes_you_goes_to_discover_not_boost():
    tree = (
        'n text="Likes You" n text="Boost" n text="Upgrade to HingeX" '
        'package="co.hinge.app"'
    )
    act = plan_hinge_fixed_first_contact(
        "send 2 first contact messages on Hinge",
        tree,
        ["Opened Hinge"],
        state={"bulk_message_new": {"done": 0, "text": "hi miss you look beautiful"}},
        dry_run=False,
        message="hey how are you",
        target=2,
    )
    assert act is not None
    assert act.get("action") == "tap"
    assert (act.get("x"), act.get("y")) == (110, 2195)
    reason = (act.get("reason") or "").lower()
    assert "discover" in reason
    assert "boost" in reason or "hingex" in reason


def test_send_like_coords_are_not_rose():
    assert not in_rose_bounds(*SEND_LIKE_XY)
    assert in_rose_bounds(231, 1269)
    assert PHOTO_HEART_XY[0] == 937


def _rose_tree(typed: bool = True, anyway: bool = True) -> str:
    tree = (FIX / "hinge_rose_popup.xml").read_text(encoding="utf-8")
    if not typed:
        tree = tree.replace('t="hi miss you look beautiful" e="1"', 't="" e="1"')
    if not anyway:
        tree = "\n".join(
            line for line in tree.splitlines() if "Send Like anyway" not in line
        )
    return tree


def test_rose_popup_after_send_taps_anyway_without_recount():
    # Video: Send Like already went through, the Rose sheet pops up after.
    # "Send Like anyway" confirms it as a free like — never "Send a Rose",
    # and the send is NOT counted a second time.
    tree = _rose_tree(typed=True)
    st = {
        "bulk_message_new": {
            "done": 1,
            "typed": False,
            "just_sent": True,
            "text": "hi miss you look beautiful",
        }
    }
    act = plan_hinge_fixed_first_contact(
        "send 2 first contact messages on Hinge",
        tree,
        ["Opened Hinge", "Type like-sheet comment", "Send Like"],
        state=st,
        package="co.hinge.app",
        dry_run=False,
        message="hi miss you look beautiful",
        target=2,
    )
    assert act is not None
    assert act.get("action") == "tap"
    assert (act.get("x"), act.get("y")) == (540, 1060)
    assert "anyway" in (act.get("reason") or "").lower()
    assert "rose" in (act.get("reason") or "").lower()
    assert st["bulk_message_new"]["done"] == 1


def test_rose_popup_with_verified_comment_sends_via_anyway():
    # The comment is verified in the box: the anyway tap IS the send.
    tree = _rose_tree(typed=True)
    st = {
        "bulk_message_new": {
            "done": 0,
            "typed": True,
            "text": "hi miss you look beautiful",
        }
    }
    act = plan_hinge_fixed_first_contact(
        "send 2 first contact messages on Hinge",
        tree,
        ["Opened Hinge", "Type like-sheet comment"],
        state=st,
        package="co.hinge.app",
        dry_run=False,
        message="hi miss you look beautiful",
        target=2,
    )
    assert act is not None
    assert act.get("action") == "tap"
    assert (act.get("x"), act.get("y")) == (540, 1060)
    assert (act.get("x"), act.get("y")) != SEND_LIKE_XY
    assert st["bulk_message_new"]["done"] == 1
    assert st["bulk_message_new"]["just_sent"] is True


def test_rose_popup_before_typing_backs_out_not_bare_like():
    # Popup before the comment was typed: Back to the sheet and type
    # first — never send a bare like, never tap Rose.
    tree = _rose_tree(typed=False)
    st = {
        "bulk_message_new": {
            "done": 0,
            "typed": False,
            "text": "hi miss you look beautiful",
        }
    }
    act = plan_hinge_fixed_first_contact(
        "send 2 first contact messages on Hinge",
        tree,
        ["Opened Hinge", "Hinge Discover photo heart"],
        state=st,
        package="co.hinge.app",
        dry_run=False,
        message="hi miss you look beautiful",
        target=2,
    )
    assert act is not None
    assert act.get("action") == "press_button"
    assert act.get("button") == "back"
    assert act.get("x") is None
    assert st["bulk_message_new"]["done"] == 0


def test_rose_popup_without_anyway_node_backs_out_never_map():
    # No tree node for "Send Like anyway": Back out. The map Send Like
    # coords sit between the Rose button and the anyway link on this
    # sheet, so guessing them could tap Rose.
    tree = _rose_tree(typed=True, anyway=False)
    st = {
        "bulk_message_new": {
            "done": 0,
            "typed": True,
            "text": "hi miss you look beautiful",
        }
    }
    act = plan_hinge_fixed_first_contact(
        "send 2 first contact messages on Hinge",
        tree,
        ["Opened Hinge", "Type like-sheet comment"],
        state=st,
        package="co.hinge.app",
        dry_run=False,
        message="hi miss you look beautiful",
        target=2,
    )
    assert act is not None
    assert act.get("action") == "press_button"
    assert act.get("button") == "back"
    assert act.get("x") is None
    assert st["bulk_message_new"]["done"] == 0


def _blind_sheet_state(**extra):
    bulk = {
        "done": 0,
        "typed": False,
        "_opened_discover": True,
        "_deck_seen": True,
        "awaiting_sheet": True,
        "heart_tries": 1,
        # Stick the under-test line — live runs pick from the opener library.
        "text": "hi miss you look beautiful",
    }
    bulk.update(extra)
    return {"bulk_message_new": bulk}


def test_blind_sheet_after_heart_tap_never_retaps_heart():
    # 25 Nov 2026 (Mac, live): the comment box opened, nothing was typed,
    # the box closed. Cause: the sheet opened but the tree stayed blind,
    # so the planner fell through to the heart ladder and re-tapped the
    # heart on the open sheet — which closes it. Now: wait once, focus
    # the composer at its map position (bounded), then fail honestly.
    # Never another heart tap while the sheet may be open.
    tree = (FIX / "hinge_empty_tree.xml").read_text(encoding="utf-8")
    st = _blind_sheet_state()
    hist = [
        "Opened Hinge",
        "tap(110,2195) — Open Hinge Discover tab (nav xy)",
        "Hinge Discover photo heart",
    ]
    acts = [
        plan_hinge_fixed_first_contact(
            "send 2 first contact messages on Hinge",
            tree,
            hist,
            state=st,
            package="co.hinge.app",
            dry_run=False,
            message="hi miss you look beautiful",
            target=2,
        )
        for _ in range(4)
    ]
    assert acts[0]["action"] == "wait"
    assert acts[0].get("fastpath_step") == "hinge_fixed_fc_blind_sheet_wait"
    assert acts[1]["action"] == "tap"
    assert (acts[1]["x"], acts[1]["y"]) == COMMENT_XY
    assert acts[2]["action"] == "tap"
    assert (acts[2]["x"], acts[2]["y"]) == COMMENT_XY
    assert acts[3]["action"] == "fail"
    assert "never appeared" in (acts[3].get("reason") or "")
    for a in acts:
        assert (a.get("x"), a.get("y")) not in [
            (937, y) for y in PHOTO_HEART_LADDER
        ], "heart re-tapped while the sheet may be open"
    assert st["bulk_message_new"]["done"] == 0  # nothing counted as sent


def test_blind_sheet_then_box_appears_types_verified():
    # Same start as above, but after the blind focus tap the tree shows
    # the sheet: the normal verified type/send path takes over.
    empty = (FIX / "hinge_empty_tree.xml").read_text(encoding="utf-8")
    sheet = (FIX / "hinge_like_sheet.xml").read_text(encoding="utf-8")
    st = _blind_sheet_state()
    hist = [
        "Opened Hinge",
        "tap(110,2195) — Open Hinge Discover tab (nav xy)",
        "Hinge Discover photo heart",
    ]
    act = plan_hinge_fixed_first_contact(
        "send 2 first contact messages on Hinge",
        empty,
        hist,
        state=st,
        package="co.hinge.app",
        dry_run=False,
        message="hi miss you look beautiful",
        target=2,
    )
    assert act["action"] == "wait"
    act = plan_hinge_fixed_first_contact(
        "send 2 first contact messages on Hinge",
        empty,
        hist,
        state=st,
        package="co.hinge.app",
        dry_run=False,
        message="hi miss you look beautiful",
        target=2,
    )
    assert act["action"] == "tap"
    assert (act["x"], act["y"]) == COMMENT_XY
    act = plan_hinge_fixed_first_contact(
        "send 2 first contact messages on Hinge",
        sheet,
        hist,
        state=st,
        package="co.hinge.app",
        dry_run=False,
        message="hi miss you look beautiful",
        target=2,
    )
    assert act is not None
    assert act.get("action") == "type"
    assert act.get("text") == "hi miss you look beautiful"
    assert act.get("humanize") is False  # paste, one commit
    assert st["bulk_message_new"]["done"] == 0


_SPARSE_SHEET_TREE = """<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>
<!-- Like sheet, sparse tree: only the comment EditText shows (no Send Like node) -->
<hierarchy>
  <w p="co.hinge.app" a="1">
    <n e="1" f="1" xy="540,1102" b="[95,1015][985,1190]" h="Add a comment" />
  </w>
</hierarchy>
"""

_SPARSE_SHEET_TYPED_TREE = _SPARSE_SHEET_TREE.replace(
    'h="Add a comment" />', 't="hi miss you look beautiful" h="Add a comment" />'
)


def test_sparse_sheet_editable_only_still_types():
    # Only the comment EditText is in the tree (no "Send Like" node):
    # the sheet is still detected via the editable while a heart tap is
    # outstanding, so the planner types instead of re-tapping the heart.
    st = _blind_sheet_state()
    act = plan_hinge_fixed_first_contact(
        "send 2 first contact messages on Hinge",
        _SPARSE_SHEET_TREE,
        ["Opened Hinge", "Hinge Discover photo heart"],
        state=st,
        package="co.hinge.app",
        dry_run=False,
        message="hi miss you look beautiful",
        target=2,
    )
    assert act is not None
    assert act.get("action") == "type"
    assert act.get("text") == "hi miss you look beautiful"
    assert act.get("humanize") is False
    assert st["bulk_message_new"]["done"] == 0


def test_sparse_sheet_verified_text_sends_like_via_map():
    # The line is verified in the box but the tree has no Send Like node:
    # Send Like goes out at the verified map coords — never Rose.
    st = _blind_sheet_state(typed=True)
    act = plan_hinge_fixed_first_contact(
        "send 2 first contact messages on Hinge",
        _SPARSE_SHEET_TYPED_TREE,
        ["Opened Hinge", "Type like-sheet comment"],
        state=st,
        package="co.hinge.app",
        dry_run=False,
        message="hi miss you look beautiful",
        target=2,
    )
    assert act is not None
    assert act.get("action") == "tap"
    assert (act.get("x"), act.get("y")) == SEND_LIKE_XY
    assert not in_rose_bounds(int(act["x"]), int(act["y"]))
    assert st["bulk_message_new"]["done"] == 1


def test_next_card_wait_after_send_before_next_heart():
    # After Send Like the sheet closes: the next heart tap must wait for
    # the next card when the tree is still blind, not fire into an empty
    # screen and burn a ladder rung on a card that is not there yet.
    typed = (FIX / "hinge_like_sheet_typed.xml").read_text(encoding="utf-8")
    empty = (FIX / "hinge_empty_tree.xml").read_text(encoding="utf-8")
    st = _blind_sheet_state()
    hist = ["Opened Hinge", "Hinge Discover photo heart", "Type like-sheet comment"]
    act = plan_hinge_fixed_first_contact(
        "send 2 first contact messages on Hinge",
        typed,
        hist,
        state=st,
        package="co.hinge.app",
        dry_run=False,
        message="hi miss you look beautiful",
        target=2,
    )
    assert act is not None
    assert act.get("action") == "tap"
    assert (act.get("x"), act.get("y")) == SEND_LIKE_XY
    assert st["bulk_message_new"]["done"] == 1
    assert st["bulk_message_new"]["just_sent"] is True
    # Sheet closed, tree blind: wait for the next card, not a heart tap.
    act = plan_hinge_fixed_first_contact(
        "send 2 first contact messages on Hinge",
        empty,
        hist,
        state=st,
        package="co.hinge.app",
        dry_run=False,
        message="hi miss you look beautiful",
        target=2,
    )
    assert act is not None
    assert act.get("action") == "wait"
    assert act.get("fastpath_step") == "hinge_fixed_fc_discover_wait"
    assert st["bulk_message_new"]["done"] == 1  # nothing double-counted
    # After the wait the ladder resumes at rung 1 on the new card.
    act = plan_hinge_fixed_first_contact(
        "send 2 first contact messages on Hinge",
        empty,
        hist,
        state=st,
        package="co.hinge.app",
        dry_run=False,
        message="hi miss you look beautiful",
        target=2,
    )
    assert act is not None
    assert act.get("action") == "tap"
    assert (act.get("x"), act.get("y")) == PHOTO_HEART_XY


def test_heart_ladder_rungs_have_distinct_decision_keys():
    # The 08:50 live run died on "same step x3 (tap:937,1356|...)". The
    # blind-tree path must never emit the same heart tap twice.
    tree = (FIX / "hinge_empty_tree.xml").read_text(encoding="utf-8")
    st = {
        "bulk_message_new": {
            "done": 0,
            "typed": False,
            "_opened_discover": True,
            "text": "hi miss you look beautiful",
        }
    }
    hist = ["Opened Hinge", "tap(110,2195) — Open Hinge Discover tab (nav xy)"]
    acts = []
    for _ in range(7):
        act = plan_bulk_bench(
            "send 2 first contact messages on Hinge",
            tree,
            hist,
            state=st,
            package="co.hinge.app",
            dry_run=False,
        )
        assert act is not None
        acts.append(act)
        if act["action"] == "tap":
            hist.append(f"tap({act['x']},{act['y']}) — {act['reason']}")
    hearts = [
        a
        for a in acts
        if a.get("action") == "tap" and "photo heart" in (a.get("reason") or "").lower()
    ]
    assert len(hearts) == 1
    keys = [(a.get("action"), a.get("x"), a.get("y"), a.get("reason")) for a in acts]
    assert all(
        keys[i] != keys[i + 1]
        or keys[i][0] != "tap"
        or "focus" in str(keys[i][3]).lower()
        for i in range(len(keys) - 1)
    )
