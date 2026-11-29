"""r46 (CA-18): Yubo first contact from the deck cards — never Conversations.

Mac (24 Nov): "from the cards click into each card into the send message
box and click direct message not the blast then type the message then click
the up arrow then wait for the chat sent to appear on the screen then swipe
that card to the right and do the same after the next card has appeared".

Per card:
  1. Tap the card's "Send a message" pill (never the rocket boost).
  2. The sheet opens on paid Blast — tap Direct; never type/send on Blast.
  3. Type a message-bank line (cleared box), tap the purple up arrow.
  4. Count it only after a real sent confirmation: "Message sent" (or the
     full line visible outside the box). Sheet-closed / empty-box alone must
     NOT count (task_c6bfe86c: missed send + deck looked like success).
  5. Swipe the card right only after confirm or a genuine skip; never swipe
     after a half-typed line as if it sent.
  6. Type like the 00:41 good run (default humanize chunked IME). If the
     box is still a prefix of the line, wait once then clear+retype once;
     only then skip. Do NOT pass humanize=False — one-shot paste leaves
     Yubo Direct empty (task_61621f57046c6fcd text_missing).

Coordinates (S21+ 1080x2400):
  "Send a message" pill (260, 2000) — 19 Nov map, text node used when present.
  Direct tile (855, 656); selected Direct text [729,515][875,572] — 22 Nov dump.
  Up arrow (986, 1335) — right of the composer, 22 Nov + 24 Nov dumps.
  Like swipe 250,1000 → 1050,1050 — 19 Nov map.
  Deck tab (140, 2194) — 19 Nov map.
  Sent = "Message sent" / full outgoing line — never sheet-close alone.
No LLM; Yubucks (840,158), rocket (1000,2000), Blast, Super Blast,
Infinity/HyperSurge are never tapped.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

try:
    from dm_heuristics import (
        DM_APP_PROFILES,
        _fp,
        _parse_compact_nodes,
        yubo_deck_card_name,
        yubo_direct_sheet_action,
        yubo_on_deck,
    )
    from messaging_skip_fallback import note_contact_skip
    from yubo_fixed_first_contact import (
        _on_paywall,
        _send_right_of_composer,
        allowed_message,
        blast_selected,
        composer_text,
    )
except ImportError:  # pragma: no cover
    from backend.dm_heuristics import (  # type: ignore
        DM_APP_PROFILES,
        _fp,
        _parse_compact_nodes,
        yubo_deck_card_name,
        yubo_direct_sheet_action,
        yubo_on_deck,
    )
    from backend.messaging_skip_fallback import note_contact_skip  # type: ignore
    from backend.yubo_fixed_first_contact import (  # type: ignore
        _on_paywall,
        _send_right_of_composer,
        allowed_message,
        blast_selected,
        composer_text,
    )

PLANNER = "yubo_card_fixed_first_contact_no_llm_handoff"
PKG = "co.yellw.yellowapp"
SEND_PILL_XY = (260, 2000)
DIRECT_XY = (855, 656)
SEND_XY = (986, 1335)
DECK_TAB_XY = (140, 2194)
YUBUCKS_XY = (840, 158)
ROCKET_XY = (1000, 2000)
_PAID_XY = (YUBUCKS_XY, ROCKET_XY)
MAX_SENT_WAITS = 3
MAX_DIRECT_TRIES = 3
MAX_RECOVER = 8
_SENT_RE = re.compile(r"\b(?:message|chat|reaction)?\s*sent\b", re.I)


def _act(kind: str, step: str, reason: str, **kw: Any) -> Dict[str, Any]:
    a = {
        "action": kind,
        "reason": f"{reason} ({PLANNER})",
        "planner": PLANNER,
        "llm_provider": None,
        "_no_llm_handoff": True,
    }
    a.update(kw)
    return _fp(a, step)


def on_send_sheet(tree: str) -> bool:
    """The card's 'Send a message' sheet (Blast / Super Blast / Direct tiles)."""
    labels = {
        (n.get("text") or n.get("label") or "").strip().lower()
        for n in _parse_compact_nodes(tree)
    }
    return "direct" in labels and ("blast" in labels or "super blast" in labels)


def sent_seen(tree: str, text: str) -> bool:
    """True only for a real chat confirmation — not sheet-close / empty box.

    Accepts a 'Message sent' toast, or the full opener visible outside the
    editable composer. Partial prefixes and deck-only trees do not count.
    """
    want = (text or "").strip().lower()
    for n in _parse_compact_nodes(tree):
        if n.get("editable"):
            continue
        t = (n.get("text") or n.get("label") or "").strip()
        if not t or len(t) > 120:
            continue
        low = t.lower()
        if "send a message" in low or "unsent" in low:
            continue
        if _SENT_RE.search(low):
            return True
        if want and (low == want or want in low):
            return True
    return False


def _composer_ready(box: str, text: str) -> bool:
    """Full opener in the Direct box (exact match)."""
    return (box or "").strip().lower() == (text or "").strip().lower()


def _composer_partial_prefix(box: str, text: str) -> bool:
    """Box holds a proper prefix of the opener — typing still landing / cut off."""
    b = (box or "").strip().lower()
    t = (text or "").strip().lower()
    if not b or not t or b == t:
        return False
    return t.startswith(b) and len(b) >= 8


def _safe_send_xy(tree: str) -> Tuple[int, int]:
    """Up-arrow beside the composer; never a keyboard key near the bottom."""
    xy = _send_right_of_composer(tree) or SEND_XY
    if xy in _PAID_XY:
        return SEND_XY
    # task_c6bfe86c: finder returned ~(990,2202) on the keyboard — miss.
    if int(xy[1]) > 1800 or int(xy[1]) < 900:
        return SEND_XY
    return (int(xy[0]), int(xy[1]))


def _pill(tree: str) -> Tuple[int, int]:
    for n in _parse_compact_nodes(tree):
        if n.get("editable"):
            continue
        t = (n.get("text") or n.get("label") or "").strip().lower()
        if (
            t == "send a message"
            and int(n.get("y") or 0) > 1500
            and int(n.get("x") or 0) < 800
        ):
            return (int(n["x"]), int(n["y"]))
    return SEND_PILL_XY


def _like_swipe(card: str, n: int) -> Dict[str, Any]:
    x1, y1, x2, y2, dur = DM_APP_PROFILES["yubo"]["like_swipe"]
    return _act(
        "swipe",
        "yubo_card_fixed_like_swipe",
        f"Swipe {card or 'this card'} right after the message (card {n})",
        x1=x1,
        y1=y1,
        x2=x2,
        y2=y2,
        duration_ms=dur,
    )


def _stop_if_sends_missed(yc: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Legacy helper kept for tests; skip-once replaces run-ending stops."""
    return None


def _skip_current_card(
    yc: Dict[str, Any], st: Dict[str, Any], *, reason: str
) -> Dict[str, Any]:
    """After normal retries fail, skip this card and keep messaging others."""
    card = str(yc.get("card") or yc.get("swiped_card") or "").strip()
    note_contact_skip(yc, reason=reason, name=card)
    yc["unconfirmed"] = int(yc.get("unconfirmed") or 0) + 1
    yc["phase"] = "swipe"
    yc["waits"] = 0
    yc["send_retry"] = 0
    yc["ime_send_tried"] = False
    yc["typed_n"] = 0
    yc["typed_waited"] = False
    bulk = st.setdefault("bulk_message_new", {})
    bulk["last_skip_reason"] = reason
    bulk["skipped_n"] = int(yc.get("skipped_n") or 0)
    return _act(
        "press_button",
        "yubo_card_skip_current",
        f"Skip {card or 'this card'} after messaging failure — Back, then move on",
        button="back",
    )


def plan_yubo_card_first_contact(
    instruction: str,
    ui_tree: str,
    history: Optional[List[str]] = None,
    *,
    state: Optional[Dict[str, Any]] = None,
    package: str = "",
    dry_run: bool = False,
    message: str = "",
    target: int = 2,
) -> Optional[Dict[str, Any]]:
    st = state if isinstance(state, dict) else {}
    yc = st.setdefault("yubo_card", {"sent": 0, "cards": 0, "phase": "open"})
    st["yubo_card"] = yc
    cap = max(1, int(target or 1))
    sent = int(yc.get("sent") or 0)
    phase = str(yc.get("phase") or "open")
    text = allowed_message(message, state=st, store=yc)
    # keep bulk counters in step for the bench/progress readers
    st.setdefault("bulk_message_new", {})["done"] = sent

    if sent >= cap and phase == "open":
        return _act(
            "done",
            "yubo_card_done",
            f"Yubo first contact finished {sent}/{cap} from deck cards"
            + (
                f" ({yc.get('unconfirmed')} unconfirmed)"
                if yc.get("unconfirmed")
                else ""
            ),
        )

    if dry_run:
        return _act(
            "done",
            "yubo_card_dry",
            f"[DRY RUN] Yubo: per card would open Send a message → Direct "
            f"(never Blast) → type '{text}' → up arrow → wait for sent → "
            f"swipe right, {cap} cards — nothing tapped",
            dry_run=True,
            dry_run_verified=True,
            would_send_text=text,
        )

    # Paid upsells (Infinity / HyperSurge) — Back, never Continue/Unlock
    if _on_paywall(ui_tree) and not on_send_sheet(ui_tree):
        return _act(
            "press_button",
            "yubo_card_paywall_back",
            "Yubo paid upsell — Back, nothing bought",
            button="back",
        )

    sheet = on_send_sheet(ui_tree)

    # ---- waiting for the sent signal ----
    if phase == "awaiting_sent":
        box = composer_text(ui_tree).lower() if sheet else ""
        # Count ONLY on a real confirmation (toast / full outgoing line).
        # Sheet closed to deck or empty box alone was a false "sent" when the
        # up-arrow miss + loop-guard left the deck (task_c6bfe86c Hannah).
        if sent_seen(ui_tree, text):
            yc["sent"] = sent = sent + 1
            st["bulk_message_new"]["done"] = sent
            yc["phase"] = "swipe"
            yc["waits"] = 0
            try:
                from mobilerun.dating.openers import clear_sticky_opener
            except ImportError:  # pragma: no cover
                from dating.openers import clear_sticky_opener  # type: ignore
            clear_sticky_opener(yc)
            phase = "swipe"
        elif sheet and _composer_ready(box, text):
            tries = int(yc.get("send_retry") or 0)
            if tries < 1 and not blast_selected(ui_tree):
                yc["send_retry"] = tries + 1
                xy = _safe_send_xy(ui_tree)
                return _act(
                    "tap",
                    "yubo_card_send_retry",
                    f"'{text}' still in the box — tap the up arrow again",
                    x=int(xy[0]),
                    y=int(xy[1]),
                )
            # Tap still left text in the box — IME send/Enter once before skip.
            if not yc.get("ime_send_tried") and not blast_selected(ui_tree):
                yc["ime_send_tried"] = True
                return _act(
                    "ime_action",
                    "yubo_card_ime_send",
                    f"IME send — Direct '{text}' still in the box after up-arrow",
                    ime_action="send",
                )
            try:
                from mobilerun.dating.openers import clear_sticky_opener
            except ImportError:  # pragma: no cover
                from dating.openers import clear_sticky_opener  # type: ignore
            clear_sticky_opener(yc)
            return _skip_current_card(
                yc,
                st,
                reason="Yubo Direct text stayed in the box after send — skipped this card",
            )
        else:
            w = int(yc.get("waits") or 0) + 1
            yc["waits"] = w
            if w <= MAX_SENT_WAITS:
                return _act(
                    "wait",
                    "yubo_card_wait_sent",
                    f"Waiting for the sent message to show ({w}/{MAX_SENT_WAITS})",
                    seconds=1.5,
                    delay_s=1.5,
                )
            # No confirmation — do NOT count as sent.
            try:
                from mobilerun.dating.openers import clear_sticky_opener
            except ImportError:  # pragma: no cover
                from dating.openers import clear_sticky_opener  # type: ignore
            clear_sticky_opener(yc)
            return _skip_current_card(
                yc,
                st,
                reason="Yubo Direct send was not confirmed — skipped this card",
            )

    # ---- the send sheet ----
    if sheet:
        if phase == "swipe":
            # Message done for this card: close the sheet back to the card
            return _act(
                "press_button",
                "yubo_card_close_sheet",
                "Close the send sheet back to the card",
                button="back",
            )
        if blast_selected(ui_tree) or yubo_direct_sheet_action(
            ui_tree, planner=PLANNER
        ):
            n = int(yc.get("direct_tries") or 0) + 1
            yc["direct_tries"] = n
            if n > MAX_DIRECT_TRIES:
                return _act(
                    "fail",
                    "yubo_card_blast_stop",
                    f"Sheet stays on paid Blast after {MAX_DIRECT_TRIES} Direct "
                    f"taps — stop, nothing sent",
                )
            sel = yubo_direct_sheet_action(ui_tree, planner=PLANNER)
            xy = (
                (sel["x"], sel["y"])
                if sel and sel.get("action") == "tap"
                else DIRECT_XY
            )
            return _act(
                "tap",
                "yubo_card_select_direct",
                "Select Direct (Blast is paid, never send on it)",
                x=int(xy[0]),
                y=int(xy[1]),
            )
        yc["direct_tries"] = 0
        box = composer_text(ui_tree)
        if not _composer_ready(box, text):
            # Partial land (chunked IME / lag): wait once for the rest to appear
            # before retyping or skipping (task_c6bfe86c Beth/Katie).
            if _composer_partial_prefix(box, text) and not yc.get("typed_waited"):
                yc["typed_waited"] = True
                return _act(
                    "wait",
                    "yubo_card_wait_typed",
                    f"Waiting for full Direct text to land "
                    f"({len(box)}/{len(text)} chars)",
                    seconds=1.2,
                    delay_s=1.2,
                )
            # Clear+retype with the same 00:41 humanize path (default True).
            # humanize=False one-shot commit leaves the Direct box empty on
            # Mac's phone (task_61621f57046c6fcd). Only skip after retry fails.
            if int(yc.get("typed_n") or 0) < 2:
                yc["typed_n"] = int(yc.get("typed_n") or 0) + 1
                return _act(
                    "type",
                    "yubo_card_type",
                    f"Type '{text}' in the Direct box",
                    text=text,
                    clear=True,
                )
            return _skip_current_card(
                yc,
                st,
                reason=(
                    f"Yubo text never landed for {yc.get('card') or 'this card'} "
                    f"after wait+retype — skipped"
                ),
            )
        if blast_selected(ui_tree):  # belt and braces
            return _act(
                "fail", "yubo_card_refuse_blast", "Blast selected at send — refuse"
            )
        xy = _safe_send_xy(ui_tree)
        yc["attempts"] = int(yc.get("attempts") or 0) + 1
        yc["phase"] = "awaiting_sent"
        yc["waits"] = 0
        yc["send_retry"] = 0
        yc["ime_send_tried"] = False
        yc["typed_n"] = 0
        yc["typed_waited"] = False
        return _act(
            "tap",
            "yubo_card_send",
            f"Tap the up arrow — Direct '{text}' to {yc.get('card') or 'this card'} "
            f"({sent + 1}/{cap})",
            x=int(xy[0]),
            y=int(xy[1]),
        )

    # ---- the deck ----
    if yubo_on_deck(ui_tree, _log=False):
        yc["recover"] = 0
        name = yubo_deck_card_name(ui_tree) or ""
        if phase in ("swipe", "awaiting_sent"):
            yc["phase"] = "await_next"
            yc["swiped_card"] = name
            yc["swipes"] = 1
            return _like_swipe(name, int(yc.get("cards") or 0))
        if phase == "await_next":
            if name and name == yc.get("swiped_card"):
                n = int(yc.get("swipes") or 1)
                if n == 1:
                    yc["swipes"] = 2
                    return _act(
                        "wait",
                        "yubo_card_wait_next",
                        f"Waiting for the next card after {name}",
                        seconds=1.0,
                        delay_s=1.0,
                    )
                if n == 2:
                    yc["swipes"] = 3
                    return _like_swipe(name, int(yc.get("cards") or 0))
                return _act(
                    "fail",
                    "yubo_card_stuck",
                    f"Card {name} did not move after 2 swipes — stop",
                )
            yc["phase"] = phase = "open"
            if sent >= cap:
                return plan_yubo_card_first_contact(
                    instruction,
                    ui_tree,
                    history,
                    state=st,
                    package=package,
                    dry_run=dry_run,
                    message=message,
                    target=target,
                )
        # open this card's send box — never more than N up-arrow taps in total
        cards = int(yc.get("cards") or 0)
        attempts = int(yc.get("attempts") or 0)
        if attempts >= cap or cards >= cap + 5:
            return _act(
                "done",
                "yubo_card_no_more",
                f"Yubo: {sent}/{cap} confirmed after {attempts} sends — stop "
                f"({yc.get('unconfirmed') or 0} without a sent signal; never "
                f"more than {cap} sends)",
                stopped_reason="unconfirmed_sends",
            )
        yc["cards"] = cards + 1
        yc["card"] = name
        yc["typed_n"] = 0
        yc["typed_waited"] = False
        xy = _pill(ui_tree)
        return _act(
            "tap",
            "yubo_card_open_send",
            f"Open {name or 'this card'}'s Send a message box",
            x=xy[0],
            y=xy[1],
        )

    # ---- elsewhere (Chat list, a conversation, another app) → deck tab ----
    n = int(yc.get("recover") or 0) + 1
    yc["recover"] = n
    if n > MAX_RECOVER:
        return _act(
            "fail",
            "yubo_card_lost",
            f"Could not get back to the Yubo deck after {MAX_RECOVER} tries",
        )
    pkgs = re.search(r'packages="([^"]*)"', ui_tree or "")
    if (ui_tree or "").strip() and pkgs and PKG not in pkgs.group(1):
        return _act(
            "open_app", "yubo_card_open_app", "Open Yubo", app="Yubo", package=PKG
        )
    if phase == "awaiting_sent":
        return _act(
            "wait",
            "yubo_card_wait_sent",
            f"Waiting for the sent message to show (screen {n})",
            seconds=1.0,
            delay_s=1.0,
        )
    return _act(
        "tap",
        "yubo_card_deck_tab",
        f"Open the Yubo deck tab (never Conversations) — try {n}",
        x=DECK_TAB_XY[0],
        y=DECK_TAB_XY[1],
    )
