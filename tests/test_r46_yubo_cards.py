"""r46 (CA-18): Yubo first contact from deck cards — Direct, never Blast,
count only on a sent signal, swipe right, never Conversations."""

from __future__ import annotations

from pathlib import Path

from backend import cloud_agent as ca
from backend.bulk_bench_heuristics import plan_bulk_bench
from backend.yubo_card_first_contact import (
    DECK_TAB_XY,
    ROCKET_XY,
    SEND_XY,
    YUBUCKS_XY,
    on_send_sheet,
    plan_yubo_card_first_contact,
    sent_seen,
)

FIX = Path(__file__).parent / "fixtures" / "dm"
_t = lambda n: (FIX / n).read_text(encoding="utf-8")  # noqa: E731
DECK = _t("yubo_card_deck_chloe_r46.xml")
DECK2 = _t("yubo_card_deck_amy_r46.xml")
BLAST = _t("yubo_blast_sheet_r45.xml")  # real 24 Nov dump, instruction text in box
DIRECT = _t("yubo_card_direct_r46.xml")  # bounds from the 22 Nov Direct dump
TYPED = _t("yubo_card_typed_r46.xml")
SENT = _t("yubo_card_sent_r46.xml")
CHATS = _t("yubo_chat_list.xml")
INSTR = "send 2 first contact messages on yubo"
PAID = {YUBUCKS_XY, ROCKET_XY, (855, 1202)}


def _p(tree, st, target=2, dry=False):
    # Saved-templates-only (#136+): seed library so messaging is not skipped.
    msg = "hey how are you"
    st.setdefault(
        "opener_library",
        {"templates": [{"id": "n01", "text": msg, "bucket": "any", "enabled": True}]},
    )
    yc = st.get("yubo_card")
    if isinstance(yc, dict):
        yc.setdefault("text", msg)
    return plan_yubo_card_first_contact(
        INSTR, tree, [], state=st, dry_run=dry, message=msg, target=target
    )


def _xy(a):
    return (a.get("x"), a.get("y"))


def test_detectors():
    assert on_send_sheet(BLAST) and on_send_sheet(DIRECT)
    assert not on_send_sheet(DECK) and not on_send_sheet(CHATS)
    assert sent_seen(SENT, "hey how are you")
    assert not sent_seen(DIRECT, "hey how are you")  # hint "Send a message" ≠ sent
    assert not sent_seen(TYPED, "hey how are you")  # text in the box doesn't count


def test_direct_then_types_without_focus_step():
    """Last-good path (task_dab6f415fef4c7b5 on 6f9092ab): Direct → Typed."""
    st: dict = {}
    _p(DECK, st)
    a = _p(DIRECT, st)
    if a["fastpath_step"] == "yubo_card_select_direct":
        a = _p(DIRECT, st)
    assert a["fastpath_step"] == "yubo_card_type"
    assert a["text"] == "hey how are you" and a.get("clear") is True
    assert a.get("x") is None and a.get("y") is None


def test_full_card_cycle_two_messages():
    st: dict = {}
    seq = [
        DECK,
        BLAST,
        DIRECT,
        TYPED,
        SENT,
        DIRECT,
        DECK,
        DECK2,
        BLAST,
        DIRECT,
        TYPED,
        SENT,
        DIRECT,
        DECK2,
        DECK,
    ]
    acts = [_p(t, st) for t in seq]
    steps = [a["fastpath_step"] for a in acts]
    assert steps[:6] == [
        "yubo_card_open_send",
        "yubo_card_select_direct",
        "yubo_card_type",
        "yubo_card_send",
        "yubo_card_close_sheet",
        "yubo_card_close_sheet",
    ]
    assert _xy(acts[0]) == (210, 2000)  # the pill, not the rocket
    assert acts[2]["text"] == "hey how are you" and acts[2]["clear"] is True
    assert _xy(acts[3]) == SEND_XY
    assert steps[6] == "yubo_card_fixed_like_swipe"
    assert acts[6]["x2"] > acts[6]["x1"]  # right swipe
    assert steps[7] == "yubo_card_open_send"  # next card appeared → repeat
    assert st["yubo_card"]["sent"] == 2
    assert "yubo_card_focus_composer" not in steps
    assert acts[-1]["action"] == "done" and "2/2" in acts[-1]["reason"]
    for a in acts:
        assert _xy(a) not in PAID
        assert a.get("llm_provider") is None and a.get("_no_llm_handoff")
        assert a["fastpath_step"] != "yubo_card_deck_tab"  # never left the cards


def test_never_types_or_sends_on_blast():
    st: dict = {}
    _p(DECK, st)
    for _ in range(3):
        a = _p(BLAST, st)
        assert a["fastpath_step"] == "yubo_card_select_direct"
        assert a["action"] == "tap" and _xy(a) != SEND_XY
    a = _p(BLAST, st)
    assert a["action"] == "fail" and "Blast" in a["reason"]


def test_sheet_closing_to_deck_alone_does_not_count_as_sent():
    """Missed send + deck must not count (task_c6bfe86c Hannah false sent)."""
    st: dict = {}
    for t in (DECK, DIRECT, TYPED):
        _p(t, st, target=1)
    # Sheet closed / deck only — wait, then skip unconfirmed (sent stays 0).
    waits = [_p(DECK, st, target=1) for _ in range(3)]
    assert all(w["fastpath_step"] == "yubo_card_wait_sent" for w in waits)
    a = _p(DECK, st, target=1)
    assert a["fastpath_step"] == "yubo_card_skip_current"
    assert st["yubo_card"]["sent"] == 0
    assert st["yubo_card"]["unconfirmed"] == 1


def test_message_sent_toast_counts_and_never_more_than_n_sends():
    """Count only when Message sent / full line is on screen after send."""
    st: dict = {}
    for t in (DECK, DIRECT, TYPED):
        _p(t, st, target=1)
    a = _p(SENT, st, target=1)
    assert a["fastpath_step"] == "yubo_card_close_sheet" or st["yubo_card"]["sent"] == 1
    assert st["yubo_card"]["sent"] == 1
    # After confirm, swipe path then done at cap.
    if a["fastpath_step"] == "yubo_card_close_sheet":
        a = _p(DECK, st, target=1)
    assert a["fastpath_step"] == "yubo_card_fixed_like_swipe"
    a = _p(DECK2, st, target=1)
    assert a["action"] == "done" and "1/1" in a["reason"]


def test_unknown_screen_after_send_waits_then_not_counted():
    blank = '<hierarchy packages="co.yellw.yellowapp"><w p="co.yellw.yellowapp"><n t="?" xy="1,1"/></w></hierarchy>'
    st: dict = {}
    for t in (DECK, DIRECT, TYPED):
        _p(t, st, target=1)
    waits = [_p(blank, st, target=1) for _ in range(3)]
    assert all(w["action"] == "wait" and w["_no_llm_handoff"] for w in waits)
    a = _p(blank, st, target=1)
    assert a["fastpath_step"] == "yubo_card_skip_current"
    assert st["yubo_card"]["sent"] == 0 and st["yubo_card"]["unconfirmed"] == 1
    assert st["yubo_card"]["skipped_n"] == 1
    a = _p(DECK, st, target=1)
    assert a["fastpath_step"] == "yubo_card_fixed_like_swipe"  # still swiped once


def test_text_still_in_box_retries_once_then_skips():
    st: dict = {}
    for t in (DECK, DIRECT, TYPED):
        _p(t, st)
    a = _p(TYPED, st)
    assert a["fastpath_step"] == "yubo_card_send_retry"
    a = _p(TYPED, st)
    assert a["fastpath_step"] == "yubo_card_ime_send"
    a = _p(TYPED, st)
    assert a["fastpath_step"] == "yubo_card_skip_current"
    assert a["action"] == "press_button" and a.get("button") == "back"
    assert st["yubo_card"]["sent"] == 0
    assert st["yubo_card"]["skipped_n"] == 1


def test_type_never_lands_after_retries_skips_card():
    st: dict = {}
    _p(DECK, st)
    a = _p(DIRECT, st)
    if a["fastpath_step"] == "yubo_card_select_direct":
        a = _p(DIRECT, st)
    assert a["fastpath_step"] == "yubo_card_type"
    # 00:41 baseline: omit humanize so cloud defaults to True (chunked IME).
    assert "humanize" not in a
    assert st["yubo_card"]["typed_n"] == 1
    a = _p(DIRECT, st)
    assert a["fastpath_step"] == "yubo_card_type"
    assert st["yubo_card"]["typed_n"] == 2
    a = _p(DIRECT, st)
    assert a["fastpath_step"] == "yubo_card_skip_current"
    assert st["yubo_card"]["skipped_n"] == 1
    assert st["yubo_card"]["sent"] == 0


def test_partial_composer_waits_then_retypes_before_skip():
    """Half-typed opener: wait once, clear+retype once, only then skip."""
    from backend.yubo_card_first_contact import plan_yubo_card_first_contact

    # Build a Direct sheet tree whose EditText holds a proper prefix.
    partial = TYPED.replace("hey how are you", "hey how are")
    st: dict = {}
    _p(DECK, st)
    a = _p(DIRECT, st)
    if a["fastpath_step"] == "yubo_card_select_direct":
        a = _p(DIRECT, st)
    assert a["fastpath_step"] == "yubo_card_type"
    # After first type attempt, planner sees partial prefix → wait.
    a = plan_yubo_card_first_contact(
        INSTR,
        partial,
        [],
        state=st,
        message="hey how are you",
        target=2,
    )
    assert a["fastpath_step"] == "yubo_card_wait_typed"
    assert st["yubo_card"]["typed_waited"] is True
    # Still partial → clear+retype (typed_n advances).
    a = plan_yubo_card_first_contact(
        INSTR,
        partial,
        [],
        state=st,
        message="hey how are you",
        target=2,
    )
    assert a["fastpath_step"] == "yubo_card_type"
    assert a.get("clear") is True
    assert "humanize" not in a  # default humanize like task_dab6f415
    # Still partial after retype budget → skip, not send, not counted.
    a = plan_yubo_card_first_contact(
        INSTR,
        partial,
        [],
        state=st,
        message="hey how are you",
        target=2,
    )
    assert a["fastpath_step"] == "yubo_card_skip_current"
    assert st["yubo_card"]["sent"] == 0


def test_chats_screen_goes_to_deck_tab_not_conversations():
    a = _p(CHATS, {})
    assert a["fastpath_step"] == "yubo_card_deck_tab" and _xy(a) == DECK_TAB_XY


def test_dry_run_taps_nothing():
    a = _p(DECK, {}, dry=True)
    assert a["action"] == "done" and a["dry_run_verified"]


def test_routed_from_bulk_and_cloud_agent_without_llm():
    lib = {
        "templates": [
            {"id": "n01", "text": "hey how are you", "bucket": "any", "enabled": True}
        ]
    }
    st: dict = {"opener_library": lib}
    a = plan_bulk_bench(INSTR, DECK, [], state=st, package="co.yellw.yellowapp")
    assert a["fastpath_step"] == "yubo_card_open_send"
    st2: dict = {"opener_library": lib}
    b = ca.plan_next_action(
        INSTR, DECK, [], package="co.yellw.yellowapp", agent_state=st2
    )
    assert b["fastpath_step"] == "yubo_card_open_send"
    assert ca._is_fixed_swipe_action(b) and ca._fixed_swipe_run(INSTR, st2)
