"""Yubo deck CTA without name + exact Direct readback + no-Back-on-deck skip.

Evidence:
  task_c29346f10c8ca0c7 — digit-only card ``2`` failed yubo_on_deck → lost
  after 8 deck_tab taps while the Send-a-message pill was visible.
  task_20607453a4ac6bf5 — skip Back on deck exited to launcher; text_landed
  (12-char) claimed type on an empty box Mac watched.
"""

from __future__ import annotations

from pathlib import Path

from backend.dm_heuristics import yubo_deck_card_name, yubo_on_deck
from backend.yubo_card_first_contact import plan_yubo_card_first_contact

FIX = Path(__file__).parent / "fixtures" / "dm"
DIRECT = (FIX / "yubo_card_direct_r46.xml").read_text(encoding="utf-8")
DECK = (FIX / "yubo_card_deck_chloe_r46.xml").read_text(encoding="utf-8")
INSTR = "send 2 first contact messages on yubo"
LONG = "Good evening beautiful, soft vibe, how are you?"
SHORT = "Hey beautiful, warm smile, how are you?"


def _digit_deck_tree() -> str:
    """People card with digit-only name nodes + Send a message CTA."""
    return (
        '<hierarchy windows="1" nodes="6" partial="false" empty="false" '
        'mode="compact" packages="co.yellw.yellowapp">\n'
        '<n t="2" cls="TextView" xy="120,1600" b="42,1570,80,1630"/>\n'
        '<n t="24" cls="TextView" xy="160,1600" b="100,1570,200,1630"/>\n'
        '<n t="Send a message" cls="TextView" c="1" xy="400,2000" '
        'b="80,1970,800,2030"/>\n'
        "</hierarchy>\n"
    )


def test_yubo_on_deck_true_with_cta_even_without_name():
    tree = _digit_deck_tree()
    assert yubo_deck_card_name(tree) is None
    assert yubo_on_deck(tree, _log=False) is True


def test_yubo_on_deck_false_without_cta_or_name():
    tree = (
        '<hierarchy packages="co.yellw.yellowapp" mode="compact">'
        '<n t="Reactions" cls="TextView" xy="200,400" b="40,380,360,420"/>'
        "</hierarchy>"
    )
    assert yubo_on_deck(tree, _log=False) is False


def test_skip_on_deck_does_not_press_back():
    st: dict = {
        "opener_library": {
            "templates": [
                {"id": "e1", "text": LONG, "bucket": "evening", "enabled": True},
            ]
        },
        "yubo_card": {
            "text": LONG,
            "card": "Amelia",
            "typed_n": 2,
            "rotated_opener": True,
            "phase": "open",
            "sent": 0,
            "cards": 1,
        },
    }
    a = plan_yubo_card_first_contact(INSTR, DECK, [], state=st, message=LONG, target=2)
    # On deck without sheet → open_send first; force sheet path with Direct
    # empty box after typed_n budget + rotated.
    st["yubo_card"]["typed_n"] = 2
    st["yubo_card"]["rotated_opener"] = True
    st["yubo_card"]["phase"] = "open"
    st["yubo_card"]["text"] = LONG
    a = plan_yubo_card_first_contact(
        INSTR, DIRECT, [], state=st, message=LONG, target=2
    )
    if a["fastpath_step"] == "yubo_card_select_direct":
        a = plan_yubo_card_first_contact(
            INSTR, DIRECT, [], state=st, message=LONG, target=2
        )
    assert a["fastpath_step"] == "yubo_card_skip_current"
    # DIRECT is the send sheet → Back is OK here. Re-skip with deck tree.
    from backend.yubo_card_first_contact import _skip_current_card

    st2 = {
        "yubo_card": {"card": "Amelia", "sent": 0},
        "bulk_message_new": {},
    }
    a2 = _skip_current_card(st2["yubo_card"], st2, reason="test", ui_tree=DECK)
    assert a2["action"] == "wait"
    assert a2.get("button") is None
    assert "already on deck" in (a2.get("reason") or "")


def test_rotate_to_shortest_then_skip_clears_sticky():
    st: dict = {
        "opener_library": {
            "templates": [
                {"id": "e1", "text": LONG, "bucket": "evening", "enabled": True},
                {"id": "n1", "text": SHORT, "bucket": "any", "enabled": True},
            ]
        },
        "yubo_card": {
            "text": LONG,
            "template_id": "e1",
            "typed_n": 2,
            "rotated_opener": False,
            "phase": "open",
            "sent": 0,
            "cards": 1,
            "card": "Amelia",
        },
    }
    a = plan_yubo_card_first_contact(
        INSTR, DIRECT, [], state=st, message=LONG, target=2
    )
    if a["fastpath_step"] == "yubo_card_select_direct":
        a = plan_yubo_card_first_contact(
            INSTR, DIRECT, [], state=st, message=LONG, target=2
        )
    assert a["fastpath_step"] == "yubo_card_type_rotate"
    assert a["text"] == SHORT
    assert st["yubo_card"].get("rotated_opener") is True
    # Still empty after rotate budget → skip + clear sticky
    st["yubo_card"]["typed_n"] = 2
    a = plan_yubo_card_first_contact(
        INSTR, DIRECT, [], state=st, message=SHORT, target=2
    )
    assert a["fastpath_step"] == "yubo_card_skip_current"
    assert not st["yubo_card"].get("text")


def test_exact_box_required_before_send():
    """Partial EditText must not reach yubo_card_send."""
    from pathlib import Path as P

    typed = (
        P(__file__).parent / "fixtures" / "dm" / "yubo_card_typed_r46.xml"
    ).read_text(encoding="utf-8")
    partial = typed.replace("hey how are you", "hey how are")
    st: dict = {
        "opener_library": {
            "templates": [
                {
                    "id": "n01",
                    "text": "hey how are you",
                    "bucket": "any",
                    "enabled": True,
                }
            ]
        },
        "yubo_card": {
            "text": "hey how are you",
            "phase": "open",
            "sent": 0,
            "cards": 1,
            "typed_n": 0,
        },
    }
    a = plan_yubo_card_first_contact(
        INSTR, partial, [], state=st, message="hey how are you", target=2
    )
    assert a["fastpath_step"] == "yubo_card_type"
    assert a["fastpath_step"] != "yubo_card_send"
