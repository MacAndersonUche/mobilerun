"""Go Public chrome must not open_send; require Send-a-message CTA on deck.

Evidence: task_1da13e7453bcc4d4 (workflow FB→Yubo) treated ``Go Public`` as a
People card name and looped ``open go public's send a message box`` at
tap(260,2000) until same-step×3 fail — no Send-a-message pill in tree.
"""

from __future__ import annotations

from pathlib import Path

from backend.dm_heuristics import (
    _is_yubo_chrome_label,
    yubo_deck_card_name,
    yubo_has_send_cta,
    yubo_on_deck,
)
from backend.yubo_card_first_contact import DECK_TAB_XY, plan_yubo_card_first_contact

FIX = Path(__file__).parent / "fixtures" / "dm"
DECK = (FIX / "yubo_card_deck_chloe_r46.xml").read_text(encoding="utf-8")
INSTR = "send 2 first contact messages on yubo"
MSG = "hey how are you"


def _go_public_tree() -> str:
    """Profile/visibility chrome after workflow open — no Send-a-message CTA.

    ``Go Public`` sits at the left mid-card slot that ``yubo_deck_card_name``
    used to treat as a person (task_1da13e7453bcc4d4).
    """
    return (
        '<hierarchy windows="1" nodes="8" partial="false" empty="false" '
        'mode="compact" packages="co.yellw.yellowapp">\n'
        '<w id="active" t="active" p="co.yellw.yellowapp" f="1">\n'
        '<n t="Go Public" cls="TextView" xy="200,500" b="42,470,360,540"/>\n'
        '<n t="Edit profile" cls="TextView" xy="200,700" b="42,670,360,740"/>\n'
        '<n t="Private" cls="TextView" xy="200,900" b="42,870,360,940"/>\n'
        '<n t="Verify me" cls="TextView" xy="540,1100" b="400,1070,680,1140"/>\n'
        "</w>\n"
        "</hierarchy>\n"
    )


def _name_without_cta() -> str:
    """Real-looking card name but no Send-a-message pill — not the deck."""
    return (
        '<hierarchy packages="co.yellw.yellowapp" mode="compact">'
        '<n t="Sam" cls="TextView" xy="200,500" b="42,470,360,540"/>'
        "</hierarchy>"
    )


def _lib_state() -> dict:
    return {
        "opener_library": {
            "templates": [{"id": "n01", "text": MSG, "bucket": "any", "enabled": True}]
        }
    }


def test_go_public_is_chrome_not_card_name():
    assert _is_yubo_chrome_label("Go Public")
    assert _is_yubo_chrome_label("Edit profile")
    assert _is_yubo_chrome_label("Private")
    assert _is_yubo_chrome_label("Verify me")
    tree = _go_public_tree()
    assert yubo_deck_card_name(tree) is None
    assert yubo_has_send_cta(tree) is False
    assert yubo_on_deck(tree, _log=False) is False


def test_name_alone_without_cta_is_not_deck():
    tree = _name_without_cta()
    assert yubo_deck_card_name(tree) == "Sam"
    assert yubo_has_send_cta(tree) is False
    assert yubo_on_deck(tree, _log=False) is False


def test_go_public_tree_settles_then_deck_tab_never_open_send():
    """task_1da13e7453bcc4d4 regression: never open_send on Go Public chrome."""
    st = _lib_state()
    tree = _go_public_tree()
    a = plan_yubo_card_first_contact(INSTR, tree, [], state=st, message=MSG, target=2)
    assert a["fastpath_step"] == "yubo_card_open_settle"
    assert a["action"] == "wait"
    assert "go public" not in (a.get("reason") or "").lower()
    a = plan_yubo_card_first_contact(INSTR, tree, [], state=st, message=MSG, target=2)
    assert a["fastpath_step"] == "yubo_card_deck_tab"
    assert (a.get("x"), a.get("y")) == DECK_TAB_XY
    # Still no CTA → never open_send even after more recovers
    for _ in range(3):
        a = plan_yubo_card_first_contact(
            INSTR, tree, [], state=st, message=MSG, target=2
        )
        assert a["fastpath_step"] != "yubo_card_open_send"
        assert "go public" not in (a.get("reason") or "").lower()


def test_deck_with_cta_still_open_send():
    st = _lib_state()
    a = plan_yubo_card_first_contact(INSTR, DECK, [], state=st, message=MSG, target=2)
    assert a["fastpath_step"] == "yubo_card_open_send"
    assert "Chloe" in (a.get("reason") or "")
