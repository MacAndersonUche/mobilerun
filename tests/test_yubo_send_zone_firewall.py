"""Yubo Direct up-arrow must send even when Blast labels cover SEND_XY.

task_69d341339ee4e013 (post-#148): typed OK, missing n=4, wait_sent×3 —
firewall refused paid label 'Blast' on the Direct sheet at (986,1335),
then upsell BACK closed the sheet. 00:41 baseline task_dab6f415fef4c7b5
tapped ~978–993,1327–1342.
"""

from __future__ import annotations

from pathlib import Path

from backend.tap_firewall import guard_tap_action
from backend.yubo_card_first_contact import SEND_XY, plan_yubo_card_first_contact
from backend.yubo_fixed_first_contact import _send_right_of_composer

FIX = Path(__file__).parent / "fixtures" / "dm"
TYPED = (FIX / "yubo_card_typed_r46.xml").read_text(encoding="utf-8")

# Live-like Direct sheet: composer present, unlabeled send View omitted
# (Portal IME / partial dump). SEND_XY must still be allowed.
_SPARSE_DIRECT = """\
<hierarchy windows="1" nodes="6" partial="false" empty="false" mode="compact" packages="co.yellw.yellowapp">
<w id="active" t="active" p="co.yellw.yellowapp" f="1">
 <n t="Blast" cls="TextView" xy="170,570" b="124,548,217,593"/>
 <n t="Direct" cls="TextView" xy="802,543" b="729,515,875,572"/>
 <n t="hey how are you" cls="EditText" c="1" e="1" f="1" xy="466,1334" b="42,1271,891,1397"/>
 <n t="q" cls="Button" c="1" xy="100,2000" b="50,1900,150,2100"/>
</w>
</hierarchy>
"""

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


def _send_act(x: int, y: int, step: str = "yubo_card_send") -> dict:
    return {
        "action": "tap",
        "x": x,
        "y": y,
        "fastpath_step": step,
        "reason": "Tap the up arrow — Direct 'hey how are you' to Card (1/5)",
        "planner": "yubo_card_fixed_first_contact_no_llm_handoff",
    }


def test_sparse_direct_send_xy_allowed_not_soft_recover():
    out = guard_tap_action(_send_act(*SEND_XY), _SPARSE_DIRECT, dry_run=False)
    assert out.get("action") == "tap", out
    assert out.get("_tap_firewall") == "yubo_send_zone"
    assert out.get("_soft_recover") is not True


def test_blast_label_over_send_still_allows_yubo_send():
    """Sheet-mode Blast must not block the 00:41 up-arrow tap."""
    out = guard_tap_action(_send_act(*SEND_XY), _BLAST_OVER_SEND, dry_run=False)
    assert out.get("action") == "tap", out
    assert out.get("_tap_firewall") == "yubo_send_zone"
    assert "Blast" not in (out.get("reason") or "")


def test_sparse_direct_send_retry_allowed():
    out = guard_tap_action(
        _send_act(990, 1338, step="yubo_card_send_retry"),
        _SPARSE_DIRECT,
        dry_run=False,
    )
    assert out.get("action") == "tap", out
    assert out.get("_tap_firewall") == "yubo_send_zone"


def test_portal_ime_bottom_send_zone_allowed():
    """Portal IME (no OSK): composer/arrow at bottom ~y2150–2200 must send."""
    out = guard_tap_action(_send_act(1000, 2175), _SPARSE_DIRECT, dry_run=False)
    assert out.get("action") == "tap", out
    assert out.get("_tap_firewall") == "yubo_send_zone"
    assert out.get("_soft_recover") is not True


def test_mid_sheet_blast_coords_not_in_send_zone():
    """Blast / Super Blast tiles (~y570) must never ride the send-zone bypass."""
    out = guard_tap_action(_send_act(540, 570), _SPARSE_DIRECT, dry_run=False)
    assert out.get("_tap_firewall") != "yubo_send_zone"
    # Mid-y between bands (neither keyboard-up nor Portal bottom) also refused.
    out2 = guard_tap_action(_send_act(990, 1700), _SPARSE_DIRECT, dry_run=False)
    assert out2.get("_tap_firewall") != "yubo_send_zone"


def test_typed_fixture_send_still_ok():
    out = guard_tap_action(_send_act(*SEND_XY), TYPED, dry_run=False)
    assert out.get("action") == "tap"
    assert out.get("_tap_firewall") in ("ok", "yubo_send_zone")


def test_send_finder_picks_rightmost_in_composer_row():
    xy = _send_right_of_composer(TYPED)
    assert xy == SEND_XY, xy


def test_send_finder_portal_ime_bottom_arrow():
    portal = (
        Path(__file__).parent / "fixtures" / "dm" / "yubo_card_typed_portal_ime.xml"
    ).read_text(encoding="utf-8")
    xy = _send_right_of_composer(portal)
    assert xy == (1000, 2175), xy


def test_unrelated_tap_not_allowed_via_yubo_zone():
    out = guard_tap_action(
        {
            "action": "tap",
            "x": 986,
            "y": 1335,
            "fastpath_step": "yubo_card_open_send",
            "reason": "Open Send a message",
        },
        _SPARSE_DIRECT,
        dry_run=False,
    )
    assert out.get("action") == "fail"
    assert out.get("_tap_firewall") != "yubo_send_zone"


def test_send_retry_then_skip_without_ime_fallback():
    """00:41 path: one up-arrow retry, then skip-once (no IME send)."""
    st: dict = {
        "yubo_card": {
            "sent": 0,
            "cards": 1,
            "phase": "awaiting_sent",
            "send_retry": 1,
            "text": "hey how are you",
            "card": "Amy",
        }
    }
    a = plan_yubo_card_first_contact(
        "send 5 first contact messages on yubo",
        TYPED,
        [],
        state=st,
        message="hey how are you",
        target=5,
    )
    assert a["fastpath_step"] == "yubo_card_skip_current"
