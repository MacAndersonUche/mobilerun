"""r50: one paid-popup detector + closer for every fixed planner.

Mac (24 Nov 11:01): "ability to skip or close any paid pop ups" — all apps.

A screen is a paid popup when it has NO text box (compose / comment sheets
and the Yubo Direct/Blast sheet are left to their planners) and either
  * a price / billing line (£9.99, $4.99, € 2,99, per week, /month,
    "Recurring billing", "Cancel anytime", "free trial", "auto-renew"), or
  * a paid word (premium, gold, platinum, plus, boost, super like, coins,
    credits, VIP, spotlight, rose, blast, upgrade, subscribe, trial, unlock,
    infinity…) AND a paid button (Continue, Subscribe, Upgrade, Buy…, Get…,
    Try…, Unlock…, Send a Super Like) on a small screen (≤ 6 buttons —
    full app pages with a premium banner have many more).
Close: "Send like anyway" (free) > Not now / No thanks / Maybe later /
Close / X / Skip / Cancel / Dismiss > Back. Never Continue, Buy, Upgrade,
Subscribe, Try, Get, Unlock, Allow.

Real popup trees covered by tests: Badoo Buy Credits, BLK Get Boost, BLK
Super Like, Taimi GOLD, Yubo Infinity, Hily paywall, Boo Infinity. Others
are guesses.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Optional, Tuple

try:
    from dm_heuristics import _fp, _parse_compact_nodes
except ImportError:  # pragma: no cover
    from backend.dm_heuristics import _fp, _parse_compact_nodes  # type: ignore

_PRICE_RE = re.compile(
    r"[£$€]\s?\d|\d[\d.,]*\s?[£€]|\bper (?:week|month|year)\b|/\s?(?:week|wk|month|mo|year)\b"
    r"|recurring billing|cancel anytime|free trial|auto-?renew|billed (?:weekly|monthly)",
    re.I,
)
_PAID_WORDS = re.compile(
    r"premium|\bgold\b|platinum|\bplus\b|boost|super ?like|super ?love|superswipe|super swipe|coins?\b"
    r"|credits?\b|\bvip\b|spotlight|\broses?\b|\bblast\b|upgrade|subscri|\btrial\b|unlock"
    r"|infinity|yubucks|hingex|\bcrush\b|major crush|unlock features|big bundle"
    r"|unlimited loves|boo infinity|best match faster|shared? interests?",
    re.I,
)
_PAID_CTA = re.compile(
    r"^(?:continue|subscribe|upgrade|buy\b.*|get\b.*|try\b.*|unlock\b.*|start (?:free )?trial"
    r"|send (?:a )?super ?like|send (?:a )?super ?love|purchase|pay\b.*|see plans|view plans"
    r"|major crush(?:es)?|\d+\s+major crush(?:es)?|top\s+\d+\s+features.*bundle)$",
    re.I,
)
_CLOSE_ORDER = (
    ("send like anyway",),
    (
        "not now",
        "no thanks",
        "no, thanks",
        "no thanks!",
        "maybe later",
        "later",
        "remind me later",
        "not interested",
        "keep swiping",
        "skip",
    ),
    ("close", "x", "✕", "×", "cancel", "dismiss", "got it", "got it!"),
)
_NEVER = re.compile(
    r"continue|\bbuy\b|upgrade|subscribe|\btry\b|\bget\b|unlock|allow|purchase"
    r"|super ?like\b(?! instead)|super ?love|boost|\bpay\b"
    r"|\brose\b|rewind|spotlight|\bblast\b|\bcrush\b",
    re.I,
)

# Nearly full-screen scrim / dismiss behind a bottom sheet (e.g. Boo Super Love).
_SCRIM_MIN_W = 900
_SCRIM_MIN_H = 1800


def _label(n: Dict[str, Any]) -> str:
    return str(n.get("text") or n.get("label") or n.get("desc") or "").strip()


def _is_fullscreen_scrim(n: Dict[str, Any]) -> bool:
    """True when node bounds cover (nearly) the whole screen."""
    x1, y1, x2, y2 = n.get("x1"), n.get("y1"), n.get("x2"), n.get("y2")
    if x1 is None or y1 is None or x2 is None or y2 is None:
        return False
    return (int(x2) - int(x1)) >= _SCRIM_MIN_W and (int(y2) - int(y1)) >= _SCRIM_MIN_H


def _sheet_top_y(nodes: list, scrim: Dict[str, Any]) -> Optional[int]:
    """Lowest content y1 that is not the full-screen scrim (sheet top)."""
    tops: list[int] = []
    for n in nodes:
        if n is scrim or n.get("y1") is None or n.get("y2") is None:
            continue
        if _is_fullscreen_scrim(n):
            continue
        y1, y2 = int(n["y1"]), int(n["y2"])
        if y2 - y1 < 40:
            continue
        if y1 > 200:
            tops.append(y1)
    return min(tops) if tops else None


def scrim_close_xy(n: Dict[str, Any], nodes: list) -> Optional[Tuple[int, int, str]]:
    """Close target for a full-screen dismiss/scrim: dimmed band above the sheet.

    Never returns the scrim centre (that lands on the sheet). When the sheet
    top cannot be inferred, returns None so the caller uses Back.
    """
    if not _is_fullscreen_scrim(n) or n.get("x") is None:
        return None
    sheet_top = _sheet_top_y(nodes, n)
    if sheet_top is None or sheet_top <= 200:
        return None
    # Mid of the dimmed area above the sheet; keep clear of the status bar.
    y = max(110, min(sheet_top - 80, sheet_top // 2))
    lab = _label(n).lower().strip(" .!") or "dismiss"
    return (int(n["x"]), int(y), lab)


def is_paid_popup(tree: str) -> bool:
    nodes = _parse_compact_nodes(tree or "")
    if not nodes or any(n.get("editable") for n in nodes):
        return False
    labels = [_label(n) for n in nodes]
    blob = " ".join(labels)
    blob_l = blob.lower()
    # In-deck Boo "Upgrade Now" promo card (Pass/Like action row): boo_fixed_run
    # taps Pass/X and continues. Not a full-screen paid popup / daily limit.
    if "upgrade now" in blob_l and any(
        lab.strip().lower() in ("pass", "like", "x", "✕", "×") for lab in labels
    ):
        return False
    # Hily message-limit full-screen pack sheet (28 Nov 2026 owner photo;
    # 23:22 Continue variant may omit X — Unlock features + Major Crush + Continue)
    if "unlock features" in blob_l or (
        "major crush" in blob_l and "with no subscription or commitment" in blob_l
    ):
        return True
    if "unlock features" in blob_l and "major crush" in blob_l and "continue" in blob_l:
        return True
    # Boo daily-limit full-screen BOO INFINITY sheet (28 Nov 2026 owner photo)
    if (
        "boo infinity" in blob_l
        or "unlimited loves" in blob_l
        or "find your best match faster" in blob_l
    ):
        return True
    # Boo shared-interests Super Love upsell (live task_a34377fddcc83479).
    # Deck chrome that only shows a Super Love chip next to Pass/Like is not
    # a paid popup — that is handled as a normal card.
    deck_chrome = any(
        lab.strip().lower() in ("pass", "like", "x", "✕", "×") for lab in labels
    )
    if (
        not deck_chrome
        and "super love" in blob_l
        and (
            ("share" in blob_l and "interest" in blob_l)
            or any(_PAID_CTA.match(lab.lower().strip(" .!")) for lab in labels)
        )
    ):
        return True
    if _PRICE_RE.search(blob):
        return True
    if not _PAID_WORDS.search(blob):
        return False
    clickable = [n for n in nodes if n.get("clickable")]
    cta = any(_PAID_CTA.match(_label(n).lower().strip(" .!")) for n in clickable)
    return cta and len(clickable) <= 6


def is_boo_infinity_sheet(tree: str) -> bool:
    """Any Boo Infinity overlay (launch promo or daily-limit paywall)."""
    blob = " ".join(_label(n) for n in _parse_compact_nodes(tree or "")).lower()
    return (
        "boo infinity" in blob
        or "boo infinity page" in blob
        or ("infinity" in blob and "boo" in blob)
        or "unlimited loves" in blob
        or "find your best match faster" in blob
    )


def is_boo_infinity_paywall(tree: str) -> bool:
    """Full-screen Boo Infinity / Unlimited Loves sheet (may or may not be a hard limit).

    Launch marketing upsells that only brand Boo Infinity and show weekly
    connection promo copy (no Unlimited Loves / best-match / priced plans /
    out-of-likes wording) are NOT Infinity paywalls. Whether likes should
    stop is decided separately by ``is_boo_daily_limit_text`` / consecutive
    same-profile paywall streak — a single mid-swipe Infinity upsell is not
    enough to mark ``_daily_limit``.
    """
    blob = " ".join(_label(n) for n in _parse_compact_nodes(tree or "")).lower()
    if not is_boo_infinity_sheet(tree):
        return False
    if is_boo_daily_limit_text(tree):
        return True
    if "unlimited loves" in blob or "find your best match faster" in blob:
        return True
    # Priced Infinity plan sheet (CONTINUE / £$€).
    if "infinity" in blob and (
        _PRICE_RE.search(blob) or re.search(r"\bcontinue\b", blob, re.I)
    ):
        return True
    return False


_BOO_DAILY_LIMIT_PHRASES = (
    "out of likes",
    "out of loves",
    "no more likes",
    "no likes left",
    "no more loves",
    "daily limit",
    "limit reached",
    "come back tomorrow",
    "you're all out",
    "you are all out",
    "you’re all out",
    "you're out of likes",
    "you’re out of likes",
    "you've run out",
    "you’ve run out",
    "0 left",
)


def is_boo_daily_limit_text(tree: str) -> bool:
    """True when the screen explicitly says likes/loves are exhausted for today."""
    blob = " ".join(_label(n) for n in _parse_compact_nodes(tree or "")).lower()
    return any(p in blob for p in _BOO_DAILY_LIMIT_PHRASES)


def _boo_awaiting_like(state: Optional[Dict[str, Any]]) -> bool:
    if not isinstance(state, dict):
        return False
    br = state.get("boo_run")
    return isinstance(br, dict) and bool(br.get("awaiting"))


def apply_boo_paid_interrupt(tree: str, state: Optional[Dict[str, Any]]) -> bool:
    """Update boo_run after a paid popup interrupts a like / deck step.

    Returns True when ``_daily_limit`` is (or becomes) set.

    Rules (live task_ee429c4e756c5b50):
      * Explicit out-of-likes / daily-limit wording → mark daily limit.
      * A single Boo Infinity / Upgrade / Boost / Super Love upsell right after
        Like (``awaiting``) is dismissed and likes continue — do NOT mark.
      * Safety net: if Like → paywall → dismiss → Like again on the **same**
        profile → paywall again (2+ consecutive, no profile advance), mark
        daily limit so we never loop forever on a silent out-of-likes sheet.
    """
    if not isinstance(state, dict):
        return False
    br = state.setdefault("boo_run", {})
    if not isinstance(br, dict):
        return False

    awaiting = bool(br.get("awaiting"))
    if awaiting:
        br["awaiting"] = False
        br["unverified"] = int(br.get("unverified") or 0) + 1

    if is_boo_daily_limit_text(tree):
        br["_daily_limit"] = True
        br.pop("_paywall_like_streak", None)
        br.pop("_paywall_like_sig", None)
        return True

    # Mid-swipe / launch Infinity / generic paid upsell: count only when it
    # blocked a just-tapped Like on a still-current profile.
    if awaiting and (is_boo_infinity_sheet(tree) or is_paid_popup(tree)):
        # Stable key: card sig when known, else a sentinel so two paywalls
        # with no readable name still count as the same blocked profile.
        sig = str(br.get("sig") or "") or "_nosig"
        last = str(br.get("_paywall_like_sig") or "")
        streak = int(br.get("_paywall_like_streak") or 0) + 1 if last == sig else 1
        br["_paywall_like_sig"] = sig
        br["_paywall_like_streak"] = streak
        if streak >= 2:
            br["_daily_limit"] = True
            return True
        return bool(br.get("_daily_limit"))

    return bool(br.get("_daily_limit"))


def reset_boo_paywall_like_streak(state: Optional[Dict[str, Any]]) -> None:
    """Clear consecutive paywall-after-like streak after a successful like."""
    if not isinstance(state, dict):
        return
    br = state.get("boo_run")
    if isinstance(br, dict):
        br.pop("_paywall_like_streak", None)
        br.pop("_paywall_like_sig", None)


def paid_close_target(tree: str) -> Optional[Tuple[int, int, str]]:
    nodes = [n for n in _parse_compact_nodes(tree or "") if n.get("x") is not None]
    for group in _CLOSE_ORDER:
        for n in nodes:
            lab = _label(n).lower().strip(" .")
            nid = str(n.get("id") or "").lower()
            if lab in group or (
                group[0] == "close"
                and ("close" in nid or nid.endswith("dismiss") or "button2" in nid)
            ):
                if _NEVER.search(lab) and lab != "send like anyway":
                    continue
                # Full-screen dismiss/scrim: never tap its centre (lands on sheet).
                if _is_fullscreen_scrim(n):
                    alt = scrim_close_xy(n, nodes)
                    if alt:
                        return alt
                    continue
                return (int(n["x"]), int(n["y"]), lab or nid)
    return None


def paid_popup_action(
    tree: str, planner: str, state: Optional[Dict[str, Any]] = None
) -> Optional[Dict[str, Any]]:
    """One close step for a paid popup, or None. Drops any like awaiting
    verification (the popup came up instead of the next card)."""
    if not is_paid_popup(tree):
        if isinstance(state, dict):
            state.pop("paid_popup_n", None)
        return None
    st = state if isinstance(state, dict) else {}
    for k in ("hily_run", "tinder_run", "fixed_like_run"):
        r = st.get(k)
        if isinstance(r, dict):
            for a in ("awaiting_like", "awaiting"):
                if r.get(a):
                    r[a] = False
                    r["unverified" if k != "hily_run" else "unverified_likes"] = (
                        int(
                            r.get(
                                "unverified" if k != "hily_run" else "unverified_likes"
                            )
                            or 0
                        )
                        + 1
                    )
    # Boo: dismiss upsells; only mark daily limit on real out-of-likes text or
    # 2+ consecutive same-profile paywalls after Like (never on a single
    # Infinity / Upgrade / Boost interrupt just because awaiting was True).
    br = st.get("boo_run") if isinstance(st.get("boo_run"), dict) else None
    if (
        is_boo_infinity_sheet(tree)
        or is_boo_daily_limit_text(tree)
        or "super love"
        in " ".join(_label(n) for n in _parse_compact_nodes(tree or "")).lower()
        or (br is not None and br.get("awaiting"))
    ):
        apply_boo_paid_interrupt(tree, st)
    n = int(st.get("paid_popup_n") or 0) + 1
    st["paid_popup_n"] = n
    st["paid_popups_closed"] = int(st.get("paid_popups_closed") or 0) + 1
    base = {"planner": planner, "llm_provider": None, "_no_llm_handoff": True}
    if n > 6:
        return _fp(
            {
                **base,
                "action": "fail",
                "reason": f"Paid popup will not close after 6 tries — stopped, nothing bought ({planner})",
            },
            "paid_popup_stuck",
        )
    # One close tap only; if the sheet is still up, fall back to Back
    # (never repeat the same centre-of-scrim tap ×3).
    c = paid_close_target(tree) if n <= 1 else None
    if c:
        return _fp(
            {
                **base,
                "action": "tap",
                "x": c[0],
                "y": c[1],
                "reason": f"Paid popup — '{c[2]}' (never Continue/Buy/Upgrade) ({planner})",
            },
            "paid_popup_close",
        )
    return _fp(
        {
            **base,
            "action": "press_button",
            "button": "back",
            "reason": f"Paid popup — Back (never Continue/Buy/Upgrade) ({planner})",
        },
        "paid_popup_back",
    )
