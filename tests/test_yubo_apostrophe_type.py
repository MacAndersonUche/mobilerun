"""Portal IME must fully type openers with apostrophes (treating-you template).

Evidence task_5b248fbf5f72ac06 (post-#150, started 22:41Z): cards 1–7 sent;
from card 8 sticky opener t_mx0yi1fa ("…evening's treating you well") typed
twice then skip-once forever. Mac: humanize mangled around ' ("how's"→"hoes",
earlier "…evenings treat"). Not mid-run IME restore — focus=compose continued.
"""

from __future__ import annotations

from pathlib import Path

from backend.yubo_card_first_contact import (
    _box_is_text_prefix,
    _box_matches_text,
    _normalize_type_text,
    _type_action,
    plan_yubo_card_first_contact,
)

FIX = Path(__file__).parent / "fixtures" / "dm"
DECK = (FIX / "yubo_card_deck_chloe_r46.xml").read_text(encoding="utf-8")
DIRECT = (FIX / "yubo_card_direct_r46.xml").read_text(encoding="utf-8")
TYPED = (FIX / "yubo_card_typed_r46.xml").read_text(encoding="utf-8")
INSTR = "send 5 first contact messages on yubo"

# Production sticky opener that burned cards 8+ on task_5b248fbf5f72ac06.
TREATING = "Good evening beautiful, hope your evening's treating you well"
TREATING_CURLY = "Good evening beautiful, hope your evening\u2019s treating you well"


def _p(tree, st, message=TREATING, target=5):
    st.setdefault(
        "opener_library",
        {
            "templates": [
                {
                    "id": "t_mx0yi1fa",
                    "text": message,
                    "bucket": "evening",
                    "enabled": True,
                }
            ]
        },
    )
    yc = st.get("yubo_card")
    if isinstance(yc, dict):
        yc.setdefault("text", message)
    return plan_yubo_card_first_contact(
        INSTR, tree, [], state=st, message=message, target=target
    )


def test_normalize_curly_apostrophe_keeps_meaning():
    assert _normalize_type_text(TREATING_CURLY) == TREATING
    assert "'" in _normalize_type_text(TREATING)
    assert "\u2019" not in _normalize_type_text(TREATING_CURLY)


def test_box_match_accepts_curly_or_straight():
    assert _box_matches_text(TREATING, TREATING_CURLY)
    assert _box_matches_text(TREATING_CURLY, TREATING)
    assert not _box_matches_text("Good evening beautiful, hope your evening", TREATING)


def test_prefix_before_apostrophe_waits_not_clear():
    """Partial stop before ' — wait, do not wipe mid-land."""
    prefix = "Good evening beautiful, hope your evening"
    assert _box_is_text_prefix(prefix, TREATING)
    st: dict = {}
    assert _p(DECK, st)["fastpath_step"] == "yubo_card_open_send"
    a = _p(DIRECT, st)
    if a["fastpath_step"] == "yubo_card_select_direct":
        a = _p(DIRECT, st)
    assert a["fastpath_step"] == "yubo_card_type"
    # Inject prefix as if humanize stopped before apostrophe.
    partial = TYPED.replace("hey how are you", prefix)
    st["yubo_card"]["text"] = TREATING
    st["yubo_card"]["typed_n"] = 1
    a = plan_yubo_card_first_contact(
        INSTR, partial, [], state=st, message=TREATING, target=5
    )
    assert a["fastpath_step"] == "yubo_card_wait_type_land", a
    assert a["action"] == "wait"
    assert st["yubo_card"]["typed_n"] == 1  # wait does not burn type budget


def test_treating_template_types_with_focus_and_paste():
    st: dict = {}
    _p(DECK, st)
    a = _p(DIRECT, st)
    if a["fastpath_step"] == "yubo_card_select_direct":
        a = _p(DIRECT, st)
    assert a["fastpath_step"] == "yubo_card_type"
    assert a.get("humanize") is False
    assert a.get("clear") is True
    assert a.get("text") == TREATING
    # Pre-type focus on Direct EditText (triggers executor composer tap).
    assert a.get("x") is not None and a.get("y") is not None
    assert 40 <= int(a["x"]) <= 900
    assert 1200 <= int(a["y"]) <= 2300


def test_type_action_normalizes_curly_and_always_pastes():
    act = _type_action(TREATING_CURLY, DIRECT, typed_n=1)
    assert act["text"] == TREATING
    assert act["humanize"] is False
    assert act.get("x") and act.get("y")


def test_full_treating_text_in_box_sends():
    st: dict = {}
    _p(DECK, st)
    a = _p(DIRECT, st)
    if a["fastpath_step"] == "yubo_card_select_direct":
        a = _p(DIRECT, st)
    assert a["fastpath_step"] == "yubo_card_type"
    landed = TYPED.replace("hey how are you", TREATING)
    send = _p(landed, st)
    assert send["fastpath_step"] == "yubo_card_send", send
    assert send["action"] == "tap"
