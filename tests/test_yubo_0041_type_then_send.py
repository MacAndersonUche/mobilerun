"""After typing on Direct sheet, MUST emit yubo_card_send tap.

Layouts:
  - HoneyBoard OSK up (00:41 task_dab6f415): arrow ~978–993,1327–1342
  - Portal IME / no OSK (Mac 22:18 photo): composer at bottom ~y2150–2200

Fixed SEND_XY=(986,1335) is last-resort only — live tree / EditText-relative
wins. Never tap Blast / Super Blast (mid-screen).
"""

from __future__ import annotations

from pathlib import Path

from backend.tap_firewall import guard_tap_action
from backend.yubo_card_first_contact import SEND_XY, plan_yubo_card_first_contact
from backend.yubo_fixed_first_contact import _send_right_of_composer

FIX = Path(__file__).parent / "fixtures" / "dm"
DECK = (FIX / "yubo_card_deck_chloe_r46.xml").read_text(encoding="utf-8")
DIRECT = (FIX / "yubo_card_direct_r46.xml").read_text(encoding="utf-8")
TYPED = (FIX / "yubo_card_typed_r46.xml").read_text(encoding="utf-8")
TYPED_PORTAL = (FIX / "yubo_card_typed_portal_ime.xml").read_text(encoding="utf-8")
TYPED_PORTAL_SPARSE = (FIX / "yubo_card_typed_portal_ime_sparse.xml").read_text(
    encoding="utf-8"
)
INSTR = "send 5 first contact messages on yubo"
MSG = "hey how are you"

# Blast TextView bounds wrongly cover the send arrow (live false-positive).
_BLAST_OVER_SEND = """\
<hierarchy windows="1" nodes="8" partial="false" empty="false" mode="compact" packages="co.yellw.yellowapp">
<w id="active" t="active" p="co.yellw.yellowapp" f="1">
 <n t="Blast" cls="TextView" xy="540,1000" b="42,500,1038,1800"/>
 <n t="Direct" cls="TextView" xy="802,543" b="729,515,875,572"/>
 <n t="hey how are you" cls="EditText" c="1" e="1" f="1" xy="466,1334" b="42,1271,891,1397"/>
 <n cls="View" c="1" xy="986,1335" b="923,1272,1049,1398"/>
</w>
</hierarchy>
"""


def _p(tree, st, target=5):
    st.setdefault(
        "opener_library",
        {"templates": [{"id": "n01", "text": MSG, "bucket": "any", "enabled": True}]},
    )
    yc = st.get("yubo_card")
    if isinstance(yc, dict):
        yc.setdefault("text", MSG)
    return plan_yubo_card_first_contact(
        INSTR, tree, [], state=st, message=MSG, target=target
    )


def _drive_to_typed(typed_tree: str) -> dict:
    st: dict = {}
    assert _p(DECK, st)["fastpath_step"] == "yubo_card_open_send"
    a = _p(DIRECT, st)
    if a["fastpath_step"] == "yubo_card_select_direct":
        a = _p(DIRECT, st)
    assert a["fastpath_step"] == "yubo_card_type"
    send = _p(typed_tree, st)
    assert send["fastpath_step"] == "yubo_card_send", send
    assert send["action"] == "tap"
    return send


def test_after_typing_issues_send_tap_keyboard_up_layout():
    """HoneyBoard OSK visible — composer/arrow around y~1335."""
    send = _drive_to_typed(TYPED)
    x, y = int(send["x"]), int(send["y"])
    assert 970 <= x <= 1010, (x, y)
    assert 1320 <= y <= 1350, (x, y)
    assert _send_right_of_composer(TYPED) == (x, y)


def test_after_typing_issues_send_tap_portal_ime_bottom_layout():
    """Portal IME, no OSK — composer/arrow at bottom above nav."""
    send = _drive_to_typed(TYPED_PORTAL)
    x, y = int(send["x"]), int(send["y"])
    assert 970 <= x <= 1050, (x, y)
    assert 2100 <= y <= 2250, (x, y)
    # Must NOT use the HoneyBoard-era fixed XY (empty mid-sheet space).
    assert abs(y - SEND_XY[1]) > 400, (x, y, SEND_XY)
    assert _send_right_of_composer(TYPED_PORTAL) == (x, y)


def test_portal_ime_sparse_uses_edittext_relative_not_fixed_xy():
    xy = _send_right_of_composer(TYPED_PORTAL_SPARSE)
    assert xy is not None
    x, y = int(xy[0]), int(xy[1])
    assert x == 1000  # screen_w 1080 − 80
    assert 2110 <= y <= 2240
    assert abs(y - SEND_XY[1]) > 400


def test_never_resolves_to_blast_or_super_blast():
    for tree in (TYPED, TYPED_PORTAL, TYPED_PORTAL_SPARSE):
        xy = _send_right_of_composer(tree)
        assert xy is not None
        # Mid-screen Blast / Super Blast centres (~170/540, ~570)
        assert not (abs(xy[0] - 170) < 80 and abs(xy[1] - 570) < 80), xy
        assert not (abs(xy[0] - 540) < 80 and abs(xy[1] - 570) < 80), xy
        assert xy[1] >= 1200, xy


def test_firewall_allows_send_even_when_blast_covers_arrow():
    act = {
        "action": "tap",
        "x": SEND_XY[0],
        "y": SEND_XY[1],
        "fastpath_step": "yubo_card_send",
        "reason": "Tap the up arrow — Direct",
    }
    out = guard_tap_action(act, _BLAST_OVER_SEND, dry_run=False)
    assert out.get("action") == "tap", out
    assert out.get("_tap_firewall") == "yubo_send_zone"


def test_firewall_allows_portal_ime_bottom_send():
    act = {
        "action": "tap",
        "x": 1000,
        "y": 2175,
        "fastpath_step": "yubo_card_send",
        "reason": "Tap the up arrow — Direct",
    }
    out = guard_tap_action(act, TYPED_PORTAL, dry_run=False)
    assert out.get("action") == "tap", out
    assert out.get("_tap_firewall") == "yubo_send_zone"
