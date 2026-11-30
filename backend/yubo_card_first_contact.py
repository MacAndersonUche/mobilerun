"""r46 (CA-18): Yubo first contact from the deck cards — never Conversations.

Mac (24 Nov): "from the cards click into each card into the send message
box and click direct message not the blast then type the message then click
the up arrow then wait for the chat sent to appear on the screen then swipe
that card to the right and do the same after the next card has appeared".

Per card:
  1. Tap the card's "Send a message" pill (never the rocket boost).
  2. The sheet opens on paid Blast — tap Direct; never type/send on Blast.
  3. Type a message-bank line (cleared box), tap the purple up arrow.
  4. Count it only after a sent signal shows on screen and the text box is
     empty (or the sheet has closed). No signal after a few waits → the card
     is NOT counted, and it is still swiped (never message one person twice).
  5. Swipe the card right, wait for the next card's name, repeat until N.

Coordinates (S21+ 1080x2400):
  "Send a message" pill (260, 2000) — 19 Nov map, text node used when present.
  Direct tile (855, 656); selected Direct text [729,515][875,572] — 22 Nov dump.
  Up arrow — resolve from a11y tree (rightmost clickable in the Direct
  EditText row); EditText-relative (mid-y, screen_w-80) if missing; fixed
  (986, 1335) only as last resort. HoneyBoard-up ~y1335; Portal IME (no
  OSK) sits the row at the bottom ~y2150–2200 (Mac 22:18 photo).
  Like swipe 250,1000 → 1050,1050 — 19 Nov map.
  Deck tab (140, 2194) — 19 Nov map.
  Sent = the sheet closes back to the deck after the up arrow (19 Nov map,
  24 Nov prod job), or the box empties, or a "sent" text shows.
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
        yubo_has_send_cta,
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
        yubo_has_send_cta,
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
# Last-resort only when the tree has no EditText. Prefer live arrow /
# EditText-relative via _send_right_of_composer (HoneyBoard ~1335 or
# Portal IME bottom). 00:41 task_dab6f415 taps were ~978–993,1327–1342.
SEND_XY = (986, 1335)
DECK_TAB_XY = (140, 2194)
YUBUCKS_XY = (840, 158)
ROCKET_XY = (1000, 2000)
_PAID_XY = (YUBUCKS_XY, ROCKET_XY)
MAX_SENT_WAITS = 3
MAX_DIRECT_TRIES = 3
MAX_RECOVER = 8
# Ells / task_4080446a03539735: pill tap no-op — skip after 2 tries, don't
# burn the same-step×3 guard.
MAX_OPEN_SEND_TRIES = 2
# Last-resort only (lost deck / same-step about to fail): force-stop + cold
# relaunch + Portal IME re-ensure. Never at job start or per swipe.
MAX_RESTARTS = 2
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
    """A sent signal on screen: 'sent' text, or the line shown outside the box."""
    want = (text or "").strip().lower()
    for n in _parse_compact_nodes(tree):
        if n.get("editable"):
            continue
        t = (n.get("text") or n.get("label") or "").strip()
        if not t or len(t) > 60:
            continue
        low = t.lower()
        if "send a message" in low or "unsent" in low:
            continue
        if _SENT_RE.search(low):
            return True
        if want and low == want:
            return True
    return False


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


def _tree_has_yubo_package(tree: str) -> bool:
    """True when the a11y dump's packages= list includes Yubo.

    Without this, launcher folders (e.g. Dunelm on the home grid) can look
    like a deck card name at x≈42 and open_send taps home forever
    (task_dc03465154a25acf steps 9–11).
    """
    pkgs = re.search(r'packages="([^"]*)"', tree or "")
    return bool(pkgs and PKG in pkgs.group(1))


def _norm_opener(text: str) -> str:
    """Whitespace + curly-quote normalisation for exact Direct-box compare."""
    s = (text or "").strip()
    s = (
        s.replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
    )
    s = re.sub(r"\s+", " ", s)
    return s.lower()


def _shortest_alternate_opener(yc: Dict[str, Any], st: Dict[str, Any]) -> Optional[str]:
    """Pick a different saved template — prefer shortest for the current slot.

    Saved library only. Never MESSAGE_BANK / file defaults. Updates sticky
    ``yc['text']`` / ``template_id`` on success.
    """
    try:
        from mobilerun.dating.openers import (
            bucket_for_local_time,
            clear_sticky_opener,
            library_from_saved,
        )
    except ImportError:  # pragma: no cover
        from dating.openers import (  # type: ignore
            bucket_for_local_time,
            clear_sticky_opener,
            library_from_saved,
        )

    lib = library_from_saved(
        st.get("opener_library") if isinstance(st.get("opener_library"), dict) else None
    )
    if not lib.active_templates():
        return None
    bucket = bucket_for_local_time()
    cur_id = str(yc.get("template_id") or "").strip()
    cur_text = _norm_opener(str(yc.get("text") or ""))

    def _ok(t: Any) -> bool:
        tid = str(getattr(t, "id", "") or "")
        tx = _norm_opener(str(getattr(t, "text", "") or ""))
        if not tx:
            return False
        if cur_id and tid == cur_id:
            return False
        if cur_text and tx == cur_text:
            return False
        return True

    active = [t for t in lib.active_templates() if _ok(t)]
    pool = [t for t in active if getattr(t, "bucket", "any") in (bucket, "any")]
    if not pool:
        pool = active
    if not pool:
        return None
    pool.sort(key=lambda t: (len(str(t.text or "").strip()), str(t.id or "")))
    best = pool[0]
    clear_sticky_opener(yc)
    yc["text"] = str(best.text or "").strip()
    yc["template_id"] = str(best.id or "")
    yc["bucket"] = str(best.bucket or "any")
    if isinstance(st, dict):
        st["last_opener_template_id"] = yc["template_id"]
        st["last_opener_bucket"] = yc.get("bucket")
    return yc["text"]


def _clear_card_sticky(yc: Dict[str, Any], st: Dict[str, Any], *, reason: str) -> str:
    """Mark a contact skip + clear sticky opener; return card name."""
    card = str(yc.get("card") or yc.get("swiped_card") or "").strip()
    note_contact_skip(yc, reason=reason, name=card)
    yc["unconfirmed"] = int(yc.get("unconfirmed") or 0) + 1
    yc["waits"] = 0
    yc["send_retry"] = 0
    yc["typed_n"] = 0
    yc["rotated_opener"] = False
    yc["open_send_tries"] = 0
    try:
        from mobilerun.dating.openers import clear_sticky_opener
    except ImportError:  # pragma: no cover
        from dating.openers import clear_sticky_opener  # type: ignore
    clear_sticky_opener(yc)
    bulk = st.setdefault("bulk_message_new", {})
    bulk["last_skip_reason"] = reason
    bulk["skipped_n"] = int(yc.get("skipped_n") or 0)
    return card


def _skip_current_card(
    yc: Dict[str, Any],
    st: Dict[str, Any],
    *,
    reason: str,
    ui_tree: str = "",
) -> Dict[str, Any]:
    """After normal retries fail, skip this card and keep messaging others.

    When already on the People deck (sheet closed), do NOT press Back —
    that exits Yubo to the launcher (task_20607453a4ac6bf5).
    """
    card = _clear_card_sticky(yc, st, reason=reason)
    yc["phase"] = "swipe"
    on_deck = (
        bool(ui_tree)
        and yubo_on_deck(ui_tree, _log=False)
        and (not on_send_sheet(ui_tree))
    )
    if on_deck:
        return _act(
            "wait",
            "yubo_card_skip_current",
            f"Skip {card or 'this card'} after messaging failure — "
            f"already on deck, swipe next",
            seconds=0.35,
            delay_s=0.35,
        )
    return _act(
        "press_button",
        "yubo_card_skip_current",
        f"Skip {card or 'this card'} after messaging failure — Back, then move on",
        button="back",
    )


def _skip_open_send_noop(
    yc: Dict[str, Any], st: Dict[str, Any], *, name: str
) -> Dict[str, Any]:
    """Pill taps did not open Direct — swipe past; skipped, not sent.

    Evidence: task_4080446a03539735 (Ells) open_send×3 same tree=2015.
    """
    yc["card"] = name
    card = _clear_card_sticky(
        yc,
        st,
        reason=f"Send a message box never opened for {name or 'card'} after "
        f"{MAX_OPEN_SEND_TRIES} taps — skipped",
    )
    yc["phase"] = "await_next"
    yc["swiped_card"] = name or card
    yc["swipes"] = 1
    x1, y1, x2, y2, dur = DM_APP_PROFILES["yubo"]["like_swipe"]
    return _act(
        "swipe",
        "yubo_card_skip_open_send",
        f"Skip {name or 'this card'} — Send box never opened after "
        f"{MAX_OPEN_SEND_TRIES} taps (not counted as sent)",
        x1=x1,
        y1=y1,
        x2=x2,
        y2=y2,
        duration_ms=dur,
        _ignore_same_decision=True,
    )


def yubo_restarts_remaining(yc: Dict[str, Any]) -> int:
    return max(0, MAX_RESTARTS - int(yc.get("restarts") or 0))


# S21+ 1080x2400 — swipe recent-task card up to dismiss (gesture fallback).
_RECENTS_DISMISS = (540, 1450, 540, 280, 280)


def begin_yubo_last_resort_restart(
    yc: Dict[str, Any],
    st: Dict[str, Any],
    *,
    reason: str,
) -> Optional[Dict[str, Any]]:
    """Start last-resort cold restart (≤2/job).

    Tries ``force_stop`` first; if the APK returns ok=false / unknown command,
    the ladder falls back to Home → Recents → swipe Yubo away → Home →
    launch_intent → settle → verify People deck → Portal IME re-ensure.
    """
    if yubo_restarts_remaining(yc) <= 0:
        return None
    yc["restarts"] = int(yc.get("restarts") or 0) + 1
    yc["restart_stage"] = "force_stop"
    yc["restart_reason"] = reason
    yc["force_stop_ok"] = None  # filled after execute_action
    yc["restart_verified"] = False
    yc["recover"] = 0
    yc["open_settle_done"] = False
    yc["open_send_tries"] = 0
    yc["phase"] = "open"
    yc["waits"] = 0
    yc["direct_tries"] = 0
    if isinstance(st, dict):
        st["ime_ensured"] = False
        st["yubo_ime_active"] = False
        st["same_decision_n"] = 0
        st["last_decision_key"] = None
        st["same_tap_streak"] = 0
        st["last_tap_key"] = None
    return _act(
        "force_stop",
        "yubo_card_force_stop",
        f"Last-resort Yubo restart {yc['restarts']}/{MAX_RESTARTS}: "
        f"try force-stop (else Recents close) ({reason})",
        package=PKG,
        app="Yubo",
        _ignore_same_decision=True,
        _yubo_force_stop_soft=True,  # never fail the job if command missing
    )


def _restart_relaunch_act(n: int, *, via: str) -> Dict[str, Any]:
    return _act(
        "open_app",
        "yubo_card_relaunch",
        f"Relaunch Yubo after {via} (restart {n}/{MAX_RESTARTS})",
        app="Yubo",
        package=PKG,
        open_mode="launch_intent",
        _ignore_same_decision=True,
    )


def _continue_restart_stage(
    yc: Dict[str, Any],
    st: Dict[str, Any],
    *,
    ui_tree: str = "",
) -> Optional[Dict[str, Any]]:
    """Advance restart ladder (force_stop or Recents gesture → relaunch → IME)."""
    stage = str(yc.get("restart_stage") or "")
    if not stage:
        return None
    reason = str(yc.get("restart_reason") or "recovery")
    n = int(yc.get("restarts") or 0)

    if stage == "force_stop":
        # force_stop ran last turn — branch on ok (None/False → gesture)
        if yc.get("force_stop_ok") is True:
            yc["restart_stage"] = "relaunch"
            yc["restart_via"] = "force_stop"
            return _restart_relaunch_act(n, via="force-stop")
        yc["restart_stage"] = "gesture_home"
        yc["restart_via"] = "gesture"
        return _act(
            "press_button",
            "yubo_card_restart_home",
            f"Force-stop unavailable — Home before Recents dismiss "
            f"(restart {n}/{MAX_RESTARTS})",
            button="home",
            _ignore_same_decision=True,
        )

    if stage == "gesture_home":
        yc["restart_stage"] = "gesture_recents"
        return _act(
            "press_button",
            "yubo_card_restart_recents",
            f"Open Recents to swipe Yubo away (restart {n}/{MAX_RESTARTS})",
            button="recents",
            _ignore_same_decision=True,
        )

    if stage == "gesture_recents":
        yc["restart_stage"] = "gesture_dismiss"
        x1, y1, x2, y2, dur = _RECENTS_DISMISS
        return _act(
            "swipe",
            "yubo_card_restart_dismiss",
            f"Swipe Yubo recent-task card away (restart {n}/{MAX_RESTARTS})",
            x1=x1,
            y1=y1,
            x2=x2,
            y2=y2,
            duration_ms=dur,
            _ignore_same_decision=True,
        )

    if stage == "gesture_dismiss":
        yc["restart_stage"] = "gesture_home2"
        return _act(
            "press_button",
            "yubo_card_restart_home2",
            f"Home after Recents dismiss (restart {n}/{MAX_RESTARTS})",
            button="home",
            _ignore_same_decision=True,
        )

    if stage == "gesture_home2":
        yc["restart_stage"] = "relaunch"
        return _restart_relaunch_act(n, via="Recents dismiss")

    if stage == "relaunch":
        yc["restart_stage"] = "settle"
        yc["open_settle_done"] = False
        return _act(
            "wait",
            "yubo_card_restart_settle",
            f"Settle after Yubo cold relaunch (restart {n}/{MAX_RESTARTS})",
            seconds=1.2,
            delay_s=1.2,
            _ignore_same_decision=True,
        )

    if stage == "settle":
        yc["restart_stage"] = "verify"
        # Fall through to verify with current tree this same plan tick
        stage = "verify"

    if stage == "verify":
        on_people = (
            yubo_on_deck(ui_tree, _log=False)
            and _tree_has_yubo_package(ui_tree)
            and yubo_has_send_cta(ui_tree)
        )
        if on_people:
            yc["restart_verified"] = True
            yc["restart_stage"] = "ensure_ime"
            return _act(
                "ensure_ime",
                "yubo_card_reensure_ime",
                f"Re-ensure Portal MacAuto IME after verified People deck "
                f"({n}/{MAX_RESTARTS}; {reason})",
                _yubo_portal_ime_full=True,
                _ignore_same_decision=True,
            )
        # One deck-tab recover, then re-verify
        if not yc.get("restart_deck_tab_done"):
            yc["restart_deck_tab_done"] = True
            yc["restart_stage"] = "verify"  # stay on verify after tap
            return _act(
                "tap",
                "yubo_card_restart_deck_tab",
                f"Open People deck after relaunch to verify cold start "
                f"(restart {n}/{MAX_RESTARTS})",
                x=DECK_TAB_XY[0],
                y=DECK_TAB_XY[1],
                _ignore_same_decision=True,
            )
        yc["restart_stage"] = ""
        return _act(
            "fail",
            "yubo_card_restart_unverified",
            f"Yubo restart {n}/{MAX_RESTARTS} did not reach People deck "
            f"(via={yc.get('restart_via') or '?'}; {reason})",
        )

    if stage == "ensure_ime":
        yc["restart_stage"] = ""
        yc["open_settle_done"] = True
        yc["restart_deck_tab_done"] = False
        if isinstance(st, dict):
            st["ime_ensured"] = True
            st["yubo_ime_active"] = True
        return None

    yc["restart_stage"] = ""
    return None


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

    # Mid-restart ladder after begin_yubo_last_resort_restart emitted force_stop
    cont = _continue_restart_stage(yc, st, ui_tree=ui_tree or "")
    if cont is not None:
        return cont

    # Paid upsells (Infinity / HyperSurge) — Back, never Continue/Unlock
    if _on_paywall(ui_tree) and not on_send_sheet(ui_tree):
        return _act(
            "press_button",
            "yubo_card_paywall_back",
            "Yubo paid upsell — Back, nothing bought",
            button="back",
        )

    sheet = on_send_sheet(ui_tree)
    if sheet:
        yc["open_send_tries"] = 0

    # ---- waiting for the sent signal ----
    if phase == "awaiting_sent":
        box_raw = composer_text(ui_tree) if sheet else ""
        box = _norm_opener(box_raw)
        want_n = _norm_opener(text)
        # r48 / #152: sheet closing back to the deck (or empty Direct box)
        # counts as sent — Yubo rarely shows a persistent toast on the card.
        closed_to_deck = not sheet and yubo_on_deck(ui_tree, _log=False)
        if (
            (sent_seen(ui_tree, text) and not box)
            or closed_to_deck
            or (sheet and not box and not blast_selected(ui_tree))
        ):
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
        elif sheet and box == want_n:
            tries = int(yc.get("send_retry") or 0)
            if tries < 1 and not blast_selected(ui_tree):
                yc["send_retry"] = tries + 1
                xy = _send_right_of_composer(ui_tree) or SEND_XY
                if xy not in _PAID_XY:
                    return _act(
                        "tap",
                        "yubo_card_send_retry",
                        f"'{text}' still in the box — tap the up arrow again",
                        x=int(xy[0]),
                        y=int(xy[1]),
                    )
            return _skip_current_card(
                yc,
                st,
                reason="Yubo Direct text stayed in the box after send — skipped this card",
                ui_tree=ui_tree,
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
            # no sent signal after waits — skip this card, keep going
            return _skip_current_card(
                yc,
                st,
                reason="Yubo Direct send was not confirmed — skipped this card",
                ui_tree=ui_tree,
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
        # Exact EditText readback required before send — never 12-char
        # text_landed / focus=compose alone (Mac watched empty box on Lou/Amelia).
        if _norm_opener(box) != _norm_opener(text):
            # 2 type attempts on sticky; then one shorter alternate (saved
            # templates only); then skip-once. Suffix finish happens in
            # cloud_agent._yubo_finish_partial_type (humanize only).
            if yc.get("typed_n", 0) >= 2:
                if not yc.get("rotated_opener"):
                    alt = _shortest_alternate_opener(yc, st)
                    if alt:
                        yc["rotated_opener"] = True
                        yc["typed_n"] = 1
                        return _act(
                            "type",
                            "yubo_card_type_rotate",
                            f"Partial type — try shorter opener '{alt}'",
                            text=alt,
                            clear=True,
                        )
                return _skip_current_card(
                    yc,
                    st,
                    reason=(
                        f"Yubo text never landed for {yc.get('card') or 'this card'} "
                        f"after retries — skipped"
                    ),
                    ui_tree=ui_tree,
                )
            yc["typed_n"] = int(yc.get("typed_n") or 0) + 1
            return _act(
                "type",
                "yubo_card_type",
                f"Type '{text}' in the Direct box",
                text=text,
                clear=True,
            )
        if blast_selected(ui_tree):  # belt and braces
            return _act(
                "fail", "yubo_card_refuse_blast", "Blast selected at send — refuse"
            )
        xy = _send_right_of_composer(ui_tree) or SEND_XY
        if xy in _PAID_XY:
            xy = SEND_XY
        yc["attempts"] = int(yc.get("attempts") or 0) + 1
        yc["phase"] = "awaiting_sent"
        yc["waits"] = 0
        yc["send_retry"] = 0
        yc["typed_n"] = 0
        return _act(
            "tap",
            "yubo_card_send",
            f"Tap the up arrow — Direct '{text}' to {yc.get('card') or 'this card'} "
            f"({sent + 1}/{cap})",
            x=int(xy[0]),
            y=int(xy[1]),
        )

    # ---- the deck ----
    # Require Yubo in packages= so home-screen icons (Dunelm, etc.) are not
    # treated as People cards when FG briefly leaves the app.
    # Belt-and-braces: never open_send without the Send-a-message CTA
    # (task_1da13e7453bcc4d4 Go Public chrome looked like a card).
    on_deck = (
        yubo_on_deck(ui_tree, _log=False)
        and _tree_has_yubo_package(ui_tree)
        and yubo_has_send_cta(ui_tree)
    )
    if on_deck:
        yc["recover"] = 0
        yc["open_settle_done"] = True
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
        prev = str(yc.get("card") or "")
        tries = int(yc.get("open_send_tries") or 0)
        # Same People card still showing after open_send → sheet never opened
        if prev and name == prev and tries > 0 and phase == "open":
            if tries >= MAX_OPEN_SEND_TRIES:
                return _skip_open_send_noop(yc, st, name=name)
            yc["open_send_tries"] = tries + 1
            xy = _pill(ui_tree)
            return _act(
                "tap",
                "yubo_card_open_send",
                f"Open {name or 'this card'}'s Send a message box "
                f"(retry {yc['open_send_tries']}/{MAX_OPEN_SEND_TRIES})",
                x=xy[0],
                y=xy[1],
            )
        # Fresh card
        yc["cards"] = cards + 1
        yc["card"] = name
        yc["typed_n"] = 0
        yc["rotated_opener"] = False
        yc["open_send_tries"] = 1
        xy = _pill(ui_tree)
        return _act(
            "tap",
            "yubo_card_open_send",
            f"Open {name or 'this card'}'s Send a message box",
            x=xy[0],
            y=xy[1],
        )

    # ---- elsewhere (Chat list, Go Public, conversation, another app) ----
    # Workflow FB→Yubo often lands on a non-deck shell (no CTA). Settle once
    # before burning recover taps on the deck tab.
    pkgs = re.search(r'packages="([^"]*)"', ui_tree or "")
    in_yubo = bool(pkgs and PKG in pkgs.group(1)) or _tree_has_yubo_package(ui_tree)
    if in_yubo and not yubo_has_send_cta(ui_tree) and not yc.get("open_settle_done"):
        yc["open_settle_done"] = True
        return _act(
            "wait",
            "yubo_card_open_settle",
            "Yubo opened — wait for the People deck Send a message pill",
            seconds=1.2,
            delay_s=1.2,
        )
    n = int(yc.get("recover") or 0) + 1
    yc["recover"] = n
    if n > MAX_RECOVER:
        restarted = begin_yubo_last_resort_restart(
            yc,
            st,
            reason=f"lost deck after {MAX_RECOVER} recover tries",
        )
        if restarted is not None:
            return restarted
        return _act(
            "fail",
            "yubo_card_lost",
            f"Could not get back to the Yubo deck after {MAX_RECOVER} tries "
            f"(and {MAX_RESTARTS} restarts)",
        )
    if (ui_tree or "").strip() and pkgs and PKG not in pkgs.group(1):
        yc["open_settle_done"] = False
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
