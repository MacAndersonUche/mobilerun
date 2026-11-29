"""Restore 00:41 type→send: after typing, MUST emit yubo_card_send tap.

Evidence from task_dab6f415fef4c7b5 (deployed sha 6f9092ab): send taps at
(978,1338) (986,1342) (992,1334) (985,1327) (980,1341) (990,1332)
(992,1342) (993,1328). SEND_XY=(986,1335) is the calibrated arrow.

task_7a2b23743a24e1f2 (post-#149): half-typed then wait_typed — no send.
"""

from __future__ import annotations

from pathlib import Path

from backend.tap_firewall import guard_tap_action
from backend.yubo_card_first_contact import SEND_XY, plan_yubo_card_first_contact

FIX = Path(__file__).parent / "fixtures" / "dm"
DECK = (FIX / "yubo_card_deck_chloe_r46.xml").read_text(encoding="utf-8")
DIRECT = (FIX / "yubo_card_direct_r46.xml").read_text(encoding="utf-8")
TYPED = (FIX / "yubo_card_typed_r46.xml").read_text(encoding="utf-8")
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


def test_after_typing_issues_send_tap_at_0041_arrow_band():
    st: dict = {}
    assert _p(DECK, st)["fastpath_step"] == "yubo_card_open_send"
    a = _p(DIRECT, st)
    if a["fastpath_step"] == "yubo_card_select_direct":
        a = _p(DIRECT, st)
    assert a["fastpath_step"] == "yubo_card_type"
    assert "humanize" not in a  # 00:41 default humanize path
    send = _p(TYPED, st)
    assert send["fastpath_step"] == "yubo_card_send", send
    assert send["action"] == "tap"
    x, y = int(send["x"]), int(send["y"])
    # 00:41 band from task_dab6f415fef4c7b5
    assert 970 <= x <= 1000, (x, y)
    assert 1320 <= y <= 1350, (x, y)
    assert (x, y) == SEND_XY or abs(y - SEND_XY[1]) <= 20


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
