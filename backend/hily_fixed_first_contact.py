"""Hily first-contact: Message Before Match from Likes sent (daily cap 5).

Each message spends 1 Major Crush — a limited credit, not free (video,
24 Nov 2026: allowance 9 → 8 after one send). Only run it with Mac's
approval, and stop when the allowance hits 0.

Verified on the S21+ (1080x2400), 23 Nov 2026:
  Shann    — "hey how are you" via sendMessageButton (980, 1329)
  Charlotte — "hello pretty lady" via sendMessageButton (980, 1329)
  Allowance: 9 → 8 after the first send.

Route: Activity (tree ``bottomNavTab_4``, was 740/now ~341) → Likes sent
(900, 265) → chat_request envelope → type a message-bank line → Send.
Never tap deck Crush, icebreakers, They liked you, Boost/rocket, or send
when allowance is 0.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

try:
    from dm_heuristics import (
        _fp,
        _parse_compact_nodes,
        _tree_id_center,
        hily_back_from_photo_viewer,
        hily_close_mbm,
        hily_dismiss_popup,
        hily_first_grid_tile_center,
        hily_mbm_allowance,
        hily_on_chats_list,
        hily_on_mbm,
        hily_on_photo_viewer,
        hily_on_profile_sheet,
        hily_on_top_picks_grid,
    )
except ImportError:  # pragma: no cover
    from backend.dm_heuristics import (  # type: ignore
        _fp,
        _parse_compact_nodes,
        _tree_id_center,
        hily_back_from_photo_viewer,
        hily_close_mbm,
        hily_dismiss_popup,
        hily_first_grid_tile_center,
        hily_mbm_allowance,
        hily_on_chats_list,
        hily_on_mbm,
        hily_on_photo_viewer,
        hily_on_profile_sheet,
        hily_on_top_picks_grid,
    )

PLANNER = "hily_fixed_first_contact_no_llm_handoff"
HILY_PKG = "com.hily.app"
# Bounded opens when the phone is still on another app (e.g. Hinge left over
# from the previous Best Apps step — 2026-12-01 task_06c718018b6bd241).
MAX_HILY_OPEN_TRIES = 3
MESSAGE_BANK = (
    "hey how are you",
    "hi miss you look beautiful",
    "hello pretty lady",
    "good morning",
)
DAILY_CAP = 5
# Fallback map (pre–4 Dec 2026 order). Live taps must resolve via
# ``_bottom_tab_xy`` — Hily reordered the bottom nav; ids stayed the same
# but x positions moved (Activity 740→341, Discover 540→739, Chats 341→540).
ACTIVITY_TAB_XY = (740, 2190)
LIKES_SENT_XY = (900, 265)
SEND_XY = (980, 1329)
CLOSE_XY = (74, 160)
CRUSH_XY = (540, 1959)  # deck Major Crush — never
TEXT_INPUT_XY = (540, 1344)
DISCOVER_TAB_XY = (540, 2190)  # bottomNavTab_7 Discover
FINDER_TAB_XY = (142, 2190)  # bottomNavTab_1 Finder
_NAV_Y_LO = 2100
_NAV_Y_HI = 2260


def _bottom_tab_xy(
    tree: str,
    tab_id: str,
    label: str,
    fallback: Tuple[int, int],
) -> Tuple[int, int]:
    """Centre of a Hily bottom-nav tab from the a11y tree.

    Prefer resource-id (``bottomNavTab_4`` Activity, ``_7`` Discover,
    ``_1`` Finder — ids unchanged after the 4 Dec 2026 reorder). Else match
    label text in the bottom band (y≈2100–2260). Fall back to the S21 map
    constant only when the tree has no hit.
    """
    c = _tree_id_center(tree, tab_id, f"id/{tab_id}")
    if c:
        return (int(c[0]), int(c[1]))
    want = (label or "").strip().lower()
    if want:
        for n in _parse_compact_nodes(tree or ""):
            y = int(n.get("y") or 0)
            if not (_NAV_Y_LO <= y <= _NAV_Y_HI):
                continue
            if n.get("x") is None:
                continue
            fields = (
                str(n.get("text") or "").strip().lower(),
                str(n.get("desc") or "").strip().lower(),
                str(n.get("label") or "").strip().lower(),
            )
            if want in fields:
                return (int(n["x"]), y)
    return (int(fallback[0]), int(fallback[1]))


def allowed_message(
    text: str,
    state: Optional[Dict[str, Any]] = None,
    *,
    profile_name: str = "",
    store: Optional[Dict[str, Any]] = None,
) -> str:
    """Saved portal opener templates only (no MESSAGE_BANK / file defaults).

    When ``store`` is given, stick the chosen line on ``store['text']`` for
    that person so every planner step reuses it (no mid-send re-pick).
    Returns ``""`` when no enabled saved templates exist.
    """
    try:
        from mobilerun.dating.openers import sticky_first_contact_text
    except ImportError:  # pragma: no cover
        from dating.openers import sticky_first_contact_text  # type: ignore
    if isinstance(store, dict):
        return sticky_first_contact_text(
            store,
            fallback_bank=(),
            message=text,
            state=state if isinstance(state, dict) else None,
            package_name="com.hily.app",
            profile_name=profile_name or None,
        )
    try:
        from mobilerun.dating.openers import pick_runner_first_contact_text
    except ImportError:  # pragma: no cover
        from dating.openers import pick_runner_first_contact_text  # type: ignore
    return pick_runner_first_contact_text(
        fallback_bank=(),
        message=text,
        state=state if isinstance(state, dict) else None,
        package_name="com.hily.app",
        profile_name=profile_name or None,
    )


def _clear_stuck_text(bulk: Dict[str, Any]) -> None:
    try:
        from mobilerun.dating.openers import clear_sticky_opener
    except ImportError:  # pragma: no cover
        from dating.openers import clear_sticky_opener  # type: ignore
    clear_sticky_opener(bulk)


def _is_hily_companion_pkg(pkg: str) -> bool:
    p = (pkg or "").lower().strip()
    if not p:
        return True
    if p in ("com.android.systemui", "com.samsung.android.honeyboard"):
        return True
    if "honeyboard" in p or "inputmethod" in p:
        return True
    if "mobilerun.selfhosted" in p or p.endswith(".selfhosted"):
        return True
    return False


def _foreign_tree(tree: str, reported_package: str = "") -> str:
    """Non-Hily foreground package ('' when Hily is present / unknown)."""
    m = re.search(r'\bpackages="([^"]*)"', tree or "")
    pkgs = [p.strip() for p in m.group(1).split(",") if p.strip()] if m else []
    if HILY_PKG in pkgs:
        return ""
    non_companion = [p for p in pkgs if not _is_hily_companion_pkg(p)]
    if non_companion:
        return non_companion[0]
    rep = (reported_package or "").strip()
    if rep and HILY_PKG not in rep.lower() and not _is_hily_companion_pkg(rep):
        # Tree missing packages= but job/device reported another app FG
        # (Best Apps handoff still on Hinge).
        return rep
    if pkgs and not non_companion:
        # Helper / IME only — treat as not-yet-Hily so we open Hily.
        return pkgs[0]
    return ""


def _blob(tree: str) -> str:
    return (tree or "").lower()


def _is_paywall(tree: str) -> bool:
    """Paid / limit sheets — not the free Major Crush CTA on the MBM composer.

    #127 wrongly added bare 'major crush' here; live MBM copy says
    'Send Major Crush as a special like…', so the planner Back'd forever
    and never typed. Pack sheets use Unlock features / prices / bundles.
    """
    blob = _blob(tree)
    needles = (
        "upgrade to premium",
        "get premium",
        "buy credits",
        "out of messages",
        "subscribe",
        "unlock message",
        "unlock features",
        "with no subscription or commitment",
        "top 20 features",
        "big bundle",
    )
    if any(n in blob for n in needles):
        return True
    # Priced Major Crush packs only (not the free Crush button on MBM)
    if "major crush" in blob and any(
        t in blob for t in ("£", "$", "€", "4.99", "12.99", "27.49", "bundle")
    ):
        return True
    return False


def _is_message_limit_paywall(tree: str) -> bool:
    """Full-screen Unlock features / Major Crush pack sheet (message limit).

    Owner 28 Nov 23:22 variant: Unlock features + Major Crush packs +
    Continue, sometimes with no visible X (info icon top-right only).
    Match that exact sheet; also the earlier Unlock + Major Crush X variant.
    """
    blob = _blob(tree)
    # Exact Continue / pack sheet (owner photo 23:22)
    if "unlock features" in blob and "major crush" in blob and "continue" in blob:
        return True
    # Unlock features + Major Crush packs (with or without X)
    if "unlock features" in blob and "major crush" in blob:
        return True
    if "unlock features" in blob and (
        "with no subscription or commitment" in blob or "big bundle" in blob
    ):
        return True
    if "major crush" in blob and any(
        t in blob for t in ("£", "$", "€", "4.99", "12.99", "27.49", "bundle")
    ):
        return True
    return False


def _paywall_close_xy(tree: str) -> Optional[Tuple[int, int]]:
    """Top-left X/Close on the Unlock-features sheet if present — never packs."""
    try:
        from paid_popup import paid_close_target
    except ImportError:  # pragma: no cover
        from backend.paid_popup import paid_close_target  # type: ignore

    hit = paid_close_target(tree)
    if hit and int(hit[1]) < 400 and int(hit[0]) < 250:
        lab = str(hit[2] or "").lower()
        if "continue" in lab or "crush" in lab or "£" in lab or "bundle" in lab:
            hit = None
        else:
            return int(hit[0]), int(hit[1])
    # Prefer an unlabeled / close control in the top-left band
    for n in _parse_compact_nodes(tree):
        x, y = int(n.get("x") or 0), int(n.get("y") or 0)
        if not (20 <= x <= 160 and 80 <= y <= 280):
            continue
        lab = f"{n.get('text') or ''} {n.get('desc') or ''} {n.get('label') or ''}".lower()
        nid = str(n.get("id") or "").lower()
        if any(
            t in lab or t in nid for t in ("close", "dismiss", "cancel", "×", "✕", "x")
        ) or (n.get("clickable") and not lab.strip() and "info" not in lab):
            if any(
                t in lab
                for t in (
                    "crush",
                    "unlock",
                    "continue",
                    "£",
                    "$",
                    "€",
                    "bundle",
                    "info",
                )
            ):
                continue
            return x, y
    return None


def _outside_dismiss_xy(tree: str) -> Tuple[int, int]:
    """Tap a safe top/dimmed band — never Continue (bottom) or pack rows.

    y≥100 so tap_firewall status-bar guard (y<90) does not refuse it.
    """
    return (540, 110)


def _message_limit_dismiss_action(
    tree: str,
    bulk: Dict[str, Any],
    planner: str,
    *,
    reason_prefix: str,
) -> Dict[str, Any]:
    """Dismiss Unlock-features without Continue/packs: X → Back → outside tap."""
    stage = str(bulk.get("_limit_dismiss") or "")
    close = _paywall_close_xy(tree)
    if close and stage not in ("x", "back", "outside"):
        bulk["_limit_dismiss"] = "x"
        bulk["_limit_x_tapped"] = True
        return _fp(
            {
                "action": "tap",
                "x": int(close[0]),
                "y": int(close[1]),
                "reason": (
                    f"{reason_prefix} — tap X top-left, never Continue / "
                    f"Major Crush packs ({planner})"
                ),
                "planner": planner,
                "llm_provider": None,
            },
            "hily_fixed_fc_limit_close",
        )
    if stage not in ("back", "outside"):
        # No a11y X (owner 28 Nov 23:22 Continue sheet) — system Back
        bulk["_limit_dismiss"] = "back"
        bulk["_limit_x_tapped"] = True
        return _fp(
            {
                "action": "press_button",
                "button": "back",
                "reason": (
                    f"{reason_prefix} — Back (no X), never Continue / Major Crush packs ({planner})"
                ),
                "planner": planner,
                "llm_provider": None,
            },
            "hily_fixed_fc_limit_back",
        )
    if stage == "back":
        bulk["_limit_dismiss"] = "outside"
        bulk["_limit_x_tapped"] = True
        ox, oy = _outside_dismiss_xy(tree)
        return _fp(
            {
                "action": "tap",
                "x": int(ox),
                "y": int(oy),
                "reason": (
                    f"{reason_prefix} — tap outside top (never Continue / packs) ({planner})"
                ),
                "planner": planner,
                "llm_provider": None,
            },
            "hily_fixed_fc_limit_outside",
        )
    # Already tried outside — hand off to likes
    bulk["_limit_x_tapped"] = True
    bulk["_limit_dismiss"] = "done"
    return _fp(
        {
            "action": "done",
            "reason": f"Hily message limit reached, switched to likes ({planner})",
            "planner": planner,
            "llm_provider": None,
            "stopped_reason": "message_limit",
        },
        "hily_fixed_fc_message_limit",
    )


def _message_limit_done(
    bulk: Dict[str, Any],
    st: Dict[str, Any],
    *,
    done: int,
    cap: int,
    planner: str,
    dry_run: bool,
    extra: str = "",
) -> Dict[str, Any]:
    bulk["awaiting_sent"] = ""
    bulk["send_retry"] = 0
    bulk["typed"] = False
    bulk.pop("_limit_x_tapped", None)
    bulk.pop("_limit_dismiss", None)
    _clear_stuck_text(bulk)
    st["bulk_message_new"] = bulk
    why = "Hily message limit reached, switched to likes"
    if extra:
        why = f"{why} {extra}"
    why = f"{why} ({done}/{cap} sent) ({planner})"
    return _fp(
        {
            "action": "done",
            "reason": why,
            "planner": planner,
            "llm_provider": None,
            "dry_run": bool(dry_run),
            "stopped_reason": "message_limit",
        },
        "hily_fixed_fc_message_limit",
    )


def _on_likes_tab(tree: str) -> bool:
    """Activity → Likes (people who liked Mac): cards carry like/show, no envelopes.

    The "Likes sent" tab header is visible on every Activity tab, so the
    header alone never proves Likes sent is open (r53 live run: the run read
    the Likes tab as an empty Likes sent and finished 0/5).
    """
    if _first_chat_request(tree):
        return False
    for n in _parse_compact_nodes(tree):
        d = str(n.get("desc") or "").strip().lower()
        if d in ("like", "show") and n.get("clickable"):
            return True
    return False


def _on_likes_sent(tree: str, bulk: Optional[Dict[str, Any]] = None) -> bool:
    blob = _blob(tree)
    if not ("likes sent" in blob and "activity" in blob):
        return False
    if _first_chat_request(tree):
        return True
    if _on_likes_tab(tree):
        return False
    # No envelopes and no Likes-tab cards: only trust it once we tapped the tab
    return bool(bulk is None or bulk.get("_ls_tapped"))


def _on_activity(tree: str) -> bool:
    return "activity" in _blob(tree) and (
        "likes sent" in _blob(tree) or "visitors" in _blob(tree)
    )


def _message_sent_sheet(tree: str) -> bool:
    blob = _blob(tree)
    return "message sent" in blob or (hily_on_mbm(tree) and "message sent" in blob)


def _first_chat_request(tree: str) -> Optional[Tuple[int, int]]:
    for n in _parse_compact_nodes(tree):
        d = str(n.get("desc") or n.get("label") or "").strip().lower()
        nid = str(n.get("id") or "").lower()
        if d == "chat_request" or nid.endswith("chat_request") or d == "chat request":
            return (int(n["x"]), int(n["y"]))
    return None


def _send_center(tree: str) -> Optional[Tuple[int, int]]:
    c = _tree_id_center(
        tree,
        "sendMessageButton",
        "id/sendMessageButton",
        "com.hily.app:id/sendMessageButton",
    )
    return (int(c[0]), int(c[1])) if c else None


def plan_hily_fixed_first_contact(
    instruction: str,
    ui_tree: str,
    history: List[str],
    *,
    state: Optional[Dict[str, Any]] = None,
    package: str = "",
    dry_run: bool = False,
    message: str = "",
    target: int = 2,
    planner: str = PLANNER,
) -> Optional[Dict[str, Any]]:
    """Plan one Hily first-contact step. No vision / LLM handoff."""
    cap = min(DAILY_CAP, max(1, int(target or 1)))
    st = state if isinstance(state, dict) else {}
    bulk = st.setdefault(
        "bulk_message_new",
        {"done": 0, "typed": False, "awaiting_sheet": False},
    )
    done = int(bulk.get("done") or 0)
    if done >= cap:
        return _fp(
            {
                "action": "done",
                "reason": (
                    f"Hily first-contact finished {done}/{cap} (daily cap {DAILY_CAP}) ({planner})"
                ),
                "planner": planner,
                "llm_provider": None,
                "dry_run": bool(dry_run),
            },
            "hily_fixed_fc_done",
        )

    # 2026-12-01 (task_06c718018b6bd241): Best Apps started Hily 1s after
    # Hinge hit the 600s wall while the phone was still on co.hinge.app.
    # History had no "Opened Hily"; every step tapped Activity coords on
    # Hinge → foreign overlay Back → fail. Launch Hily first whenever the
    # foreground is not Hily (fallback only — never replaces a working open).
    foreign = _foreign_tree(ui_tree, reported_package=package)
    if foreign:
        n_open = int(bulk.get("_hily_open_n") or 0) + 1
        bulk["_hily_open_n"] = n_open
        st["bulk_message_new"] = bulk
        if n_open > MAX_HILY_OPEN_TRIES:
            return _fp(
                {
                    "action": "fail",
                    "reason": (
                        f"Hily did not open (still on {foreign}) after "
                        f"{MAX_HILY_OPEN_TRIES} tries — stop, nothing sent "
                        f"({planner})"
                    ),
                    "planner": planner,
                    "llm_provider": None,
                },
                "hily_fixed_fc_open_fail",
            )
        return _fp(
            {
                "action": "open_app",
                "app": "Hily",
                "package": HILY_PKG,
                "reason": (
                    f"Foreground is {foreign}, not Hily — open Hily before "
                    f"any Activity / Likes-sent tap ({planner})"
                ),
                "planner": planner,
                "llm_provider": None,
            },
            "hily_fixed_fc_open",
        )
    bulk.pop("_hily_open_n", None)

    # Navigation landed — the tab-tap counters below reset. (25 Nov 2026:
    # the Activity / Likes-sent taps used to repeat every cycle when they
    # did not land, until the executor's same-decision guard stopped the
    # run. They are now bounded and fail honestly instead.)
    if _on_activity(ui_tree):
        bulk["_activity_tries"] = 0
    if _on_likes_sent(ui_tree, bulk):
        bulk["_likes_sent_tries"] = 0

    pending = str(bulk.get("awaiting_sent") or "")
    if pending:
        # Message-limit Unlock-features sheet can cover the composer; dismiss
        # without Continue/packs, then hand the run over to likes-only.
        if _is_message_limit_paywall(ui_tree) or (
            _is_paywall(ui_tree) and not hily_on_mbm(ui_tree)
        ):
            if not bulk.get("_limit_x_tapped"):
                act = _message_limit_dismiss_action(
                    ui_tree,
                    bulk,
                    planner,
                    reason_prefix="Hily message limit paywall",
                )
                st["bulk_message_new"] = bulk
                return act
            return _message_limit_done(
                bulk, st, done=done, cap=cap, planner=planner, dry_run=dry_run
            )
        box = ""
        for n in _parse_compact_nodes(ui_tree):
            if "textinput" in str(n.get("id") or "").lower() or n.get("editable"):
                box = (n.get("text") or "").strip()
                break
        still = hily_on_mbm(ui_tree) and box.lower() == pending.lower()
        if still and "message sent" not in _blob(ui_tree):
            tries = int(bulk.get("send_retry") or 0)
            bulk["send_retry"] = tries + 1
            st["bulk_message_new"] = bulk
            if tries < 1:
                send = _send_center(ui_tree) or SEND_XY
                return _fp(
                    {
                        "action": "tap",
                        "x": int(send[0]),
                        "y": int(send[1]),
                        "reason": f"Hily Send again — '{pending}' still in the box ({planner})",
                        "planner": planner,
                        "llm_provider": None,
                    },
                    "hily_fixed_fc_send_retry",
                )
            # Still unsent after retry: treat as message limit (owner 28 Nov).
            # Dismiss Unlock-features without Continue/packs, then likes.
            if _is_message_limit_paywall(ui_tree) and not bulk.get("_limit_x_tapped"):
                act = _message_limit_dismiss_action(
                    ui_tree,
                    bulk,
                    planner,
                    reason_prefix="Hily unsent after retry — Unlock features",
                )
                st["bulk_message_new"] = bulk
                return act
            return _message_limit_done(
                bulk,
                st,
                done=done,
                cap=cap,
                planner=planner,
                dry_run=dry_run,
                extra=f"('{pending}' still unsent)",
            )
        done += 1
        bulk["done"] = done
        bulk["awaiting_sent"] = ""
        bulk["send_retry"] = 0
        bulk["typed"] = False
        _clear_stuck_text(bulk)
        st["bulk_message_new"] = bulk
        if done >= cap:
            return _fp(
                {
                    "action": "done",
                    "reason": f"Hily first-contact finished {done}/{cap} — sent, now auto-like ({planner})",
                    "planner": planner,
                    "llm_provider": None,
                    "dry_run": bool(dry_run),
                },
                "hily_fixed_fc_done",
            )

    popup = hily_dismiss_popup(ui_tree, planner=planner)
    if popup:
        return popup
    if hily_on_photo_viewer(ui_tree):
        return hily_back_from_photo_viewer(planner=planner)
    if hily_on_profile_sheet(ui_tree) and not hily_on_mbm(ui_tree):
        return _fp(
            {
                "action": "press_button",
                "button": "back",
                "reason": (
                    f"Close Hily Crush/profile sheet — never deck Crush ({planner})"
                ),
                "planner": planner,
                "llm_provider": None,
            },
            "hily_fixed_fc_sheet_back",
        )

    # Unlock-features pack sheet (with or without X): dismiss safely, then
    # likes. Never treat the MBM composer (free Major Crush copy) as paywall.
    if _is_message_limit_paywall(ui_tree) and not hily_on_mbm(ui_tree):
        if not bulk.get("_limit_x_tapped"):
            act = _message_limit_dismiss_action(
                ui_tree,
                bulk,
                planner,
                reason_prefix="Hily Unlock features paywall",
            )
            st["bulk_message_new"] = bulk
            return act
        return _message_limit_done(
            bulk, st, done=done, cap=cap, planner=planner, dry_run=dry_run
        )
    if _is_paywall(ui_tree) and not hily_on_mbm(ui_tree):
        return _fp(
            {
                "action": "press_button",
                "button": "back",
                "reason": (f"Hily first-contact paywall — Back, never pay ({planner})"),
                "planner": planner,
                "llm_provider": None,
                "stopped_reason": "paywall",
            },
            "hily_fixed_fc_paywall_back",
        )

    text = allowed_message(message, state=st, store=bulk)
    if not str(text or "").strip():
        st["messaging_skip_reason"] = "no saved templates"
        return _fp(
            {
                "action": "done",
                "reason": (
                    f"Hily first-contact skipped — no saved templates ({done}/{cap}) ({planner})"
                ),
                "planner": planner,
                "llm_provider": None,
                "dry_run": bool(dry_run),
                "stopped_reason": "no_saved_templates",
            },
            "hily_fixed_fc_no_saved_templates",
        )

    if _message_sent_sheet(ui_tree) or (
        hily_on_mbm(ui_tree) and "message sent" in _blob(ui_tree)
    ):
        close = (
            _tree_id_center(
                ui_tree,
                "closeButton",
                "id/closeButton",
                "com.hily.app:id/closeButton",
            )
            or CLOSE_XY
        )
        cx, cy = int(close[0]), int(close[1])
        return _fp(
            {
                "action": "tap",
                "x": cx,
                "y": cy,
                "reason": f"Close Hily Message sent sheet ({planner})",
                "planner": planner,
                "llm_provider": None,
            },
            "hily_fixed_fc_close_sent",
        )

    if hily_on_mbm(ui_tree):
        allow = hily_mbm_allowance(ui_tree)
        if allow == 0:
            closed = hily_close_mbm(ui_tree, planner=planner)
            if closed:
                closed["reason"] = (
                    f"Hily Message Before Match allowance is 0 — close, never pay ({planner})"
                )
                closed["stopped_reason"] = "allowance_exhausted"
                return closed
            return _fp(
                {
                    "action": "press_button",
                    "button": "back",
                    "reason": (
                        f"Hily Message Before Match allowance is 0 — Back, never pay ({planner})"
                    ),
                    "planner": planner,
                    "llm_provider": None,
                    "stopped_reason": "allowance_exhausted",
                },
                "hily_fixed_fc_allowance_0",
            )
        if dry_run:
            bulk["done"] = cap
            bulk["typed"] = True
            st["bulk_message_new"] = bulk
            return _fp(
                {
                    "action": "done",
                    "reason": (
                        f"[DRY RUN] Hily Message Before Match composer "
                        f"verified (allowance {allow}); would send '{text}' "
                        f"— never typed, never Crush ({planner})"
                    ),
                    "planner": planner,
                    "llm_provider": None,
                    "dry_run": True,
                    "dry_run_verified": True,
                    "would_send_text": text,
                },
                "hily_fixed_fc_dry_sheet",
            )
        if not bulk.get("typed"):
            # textInput is usually already focused.
            hist = " ".join(history[-12:]).lower()
            compose = _tree_id_center(
                ui_tree, "textInput", "id/textInput", "com.hily.app:id/textInput"
            )
            if (
                compose
                and "focus" not in hist
                and "type " not in hist
                and "typed" not in hist
            ):
                # Already focused in live tests — type directly when focused.
                focused = False
                for n in _parse_compact_nodes(ui_tree):
                    if "textinput" in str(n.get("id") or "").lower() and n.get(
                        "focused"
                    ):
                        focused = True
                        break
                if not focused:
                    return _fp(
                        {
                            "action": "tap",
                            "x": int(compose[0]),
                            "y": int(compose[1]),
                            "reason": f"Focus Hily MBM composer ({planner})",
                            "planner": planner,
                            "llm_provider": None,
                        },
                        "hily_fixed_fc_focus",
                    )
            bulk["typed"] = True
            st["bulk_message_new"] = bulk
            return _fp(
                {
                    "action": "type",
                    "text": text,
                    "reason": (f"Type MBM first-contact '{text}' ({planner})"),
                    "planner": planner,
                    "llm_provider": None,
                    "clear": True,
                },
                "hily_fixed_fc_type",
            )
        send = _send_center(ui_tree) or SEND_XY
        if send == CRUSH_XY:
            return _fp(
                {
                    "action": "press_button",
                    "button": "back",
                    "reason": (
                        f"Refuse Hily deck Crush coords — never send there ({planner})"
                    ),
                    "planner": planner,
                    "llm_provider": None,
                },
                "hily_fixed_fc_refuse_crush",
            )
        # PR #83 rule, every app (video, 24 Nov 2026): Send only when the
        # exact line is verified in the box. A type that never landed
        # retypes (bounded) — it must never reach Send.
        box = ""
        for n in _parse_compact_nodes(ui_tree):
            if "textinput" in str(n.get("id") or "").lower() or n.get("editable"):
                box = (n.get("text") or "").strip()
                break
        if box.lower() != text.lower():
            tries = int(bulk.get("type_tries") or 0)
            if tries >= 2:
                return _fp(
                    {
                        "action": "fail",
                        "reason": (
                            f"Hily MBM comment never landed in the box after "
                            f"2 tries — stop, nothing sent ({planner})"
                        ),
                        "planner": planner,
                        "llm_provider": None,
                    },
                    "hily_fixed_fc_type_fail",
                )
            bulk["type_tries"] = tries + 1
            bulk["typed"] = False
            st["bulk_message_new"] = bulk
            return _fp(
                {
                    "action": "type",
                    "text": text,
                    "reason": (f"Type MBM first-contact '{text}' (retry) ({planner})"),
                    "planner": planner,
                    "llm_provider": None,
                    "clear": True,
                },
                "hily_fixed_fc_type",
            )
        bulk["type_tries"] = 0
        # r45: count only once Hily confirms (Message sent / sheet closed)
        bulk["awaiting_sent"] = text
        st["bulk_message_new"] = bulk
        return _fp(
            {
                "action": "tap",
                "x": int(send[0]),
                "y": int(send[1]),
                "reason": (
                    f"Hily Send first-contact {done + 1}/{cap} — never Crush ({planner})"
                ),
                "planner": planner,
                "llm_provider": None,
            },
            "hily_fixed_fc_send",
        )

    # Navigate to Likes sent and open the next envelope.
    if dry_run and not hily_on_mbm(ui_tree):
        bulk["done"] = cap
        st["bulk_message_new"] = bulk
        return _fp(
            {
                "action": "done",
                "reason": (
                    f"[DRY RUN] would open Activity → Likes sent → "
                    f"chat_request → type '{text}' → Send to {cap} people "
                    f"(daily cap {DAILY_CAP}) — never typed, never Crush "
                    f"({planner})"
                ),
                "planner": planner,
                "llm_provider": None,
                "dry_run": True,
                "dry_run_verified": True,
                "would_send_text": text,
            },
            "hily_fixed_fc_dry_nav",
        )

    req = _first_chat_request(ui_tree)
    if req and _on_activity(ui_tree):
        bulk["typed"] = False
        bulk["_ls_scrolls"] = 0
        bulk.pop("_ls_names", None)
        st["bulk_message_new"] = bulk
        return _fp(
            {
                "action": "tap",
                "x": int(req[0]),
                "y": int(req[1]),
                "reason": (
                    f"Open Hily Likes-sent chat_request for first-contact ({planner})"
                ),
                "planner": planner,
                "llm_provider": None,
            },
            "hily_fixed_fc_open_request",
        )

    if _on_activity(ui_tree) and not _on_likes_sent(ui_tree, bulk):
        tries = int(bulk.get("_likes_sent_tries") or 0) + 1
        bulk["_likes_sent_tries"] = tries
        bulk["_ls_tapped"] = True
        st["bulk_message_new"] = bulk
        if tries > 3:
            return _fp(
                {
                    "action": "fail",
                    "reason": (
                        f"Hily Likes sent tab did not open after 3 taps — "
                        f"stop, nothing sent ({planner})"
                    ),
                    "planner": planner,
                    "llm_provider": None,
                },
                "hily_fixed_fc_likes_sent_fail",
            )
        return _fp(
            {
                "action": "tap",
                "x": LIKES_SENT_XY[0],
                "y": LIKES_SENT_XY[1],
                "reason": f"Open Hily Likes sent ({planner})",
                "planner": planner,
                "llm_provider": None,
            },
            "hily_fixed_fc_likes_sent",
        )

    # r45 (Mac): new people from Discover — open a Top-picks tile, then the
    # free message envelope on the profile. Never Crush.
    if (
        bulk.get("_via_discover")
        and hily_on_top_picks_grid(ui_tree)
        and not hily_on_chats_list(ui_tree)  # chat rows carry Crush chips
        and not _tree_id_center(ui_tree, "ActionButton_LIKE", "id/ActionButton_LIKE")
    ):
        tile = hily_first_grid_tile_center(ui_tree)
        n_tiles = int(bulk.get("_discover_opens") or 0)
        if tile and n_tiles < cap + 5:
            bulk["_discover_opens"] = n_tiles + 1
            st["bulk_message_new"] = bulk
            return _fp(
                {
                    "action": "tap",
                    "x": int(tile[0]),
                    "y": int(tile[1]),
                    "reason": f"Open a new person from Hily Discover ({planner})",
                    "planner": planner,
                    "llm_provider": None,
                },
                "hily_fixed_fc_discover_tile",
            )
    if bulk.get("_via_discover") and not _on_activity(ui_tree):
        env_xy = _first_chat_request(ui_tree)
        if env_xy:
            return _fp(
                {
                    "action": "tap",
                    "x": int(env_xy[0]),
                    "y": int(env_xy[1]),
                    "reason": f"Open free message on this Discover profile ({planner})",
                    "planner": planner,
                    "llm_provider": None,
                },
                "hily_fixed_fc_discover_envelope",
            )
        if int(bulk.get("_discover_misses") or 0) >= 3:
            return _fp(
                {
                    "action": "done",
                    "reason": (
                        f"Hily: no free message button on Discover profiles "
                        f"after {done}/{cap} sent — moving on to likes ({planner})"
                    ),
                    "planner": planner,
                    "llm_provider": None,
                    "stopped_reason": "no_more_targets",
                },
                "hily_fixed_fc_discover_none",
            )
        if not hily_on_top_picks_grid(ui_tree) or hily_on_chats_list(ui_tree):
            bulk["_discover_misses"] = int(bulk.get("_discover_misses") or 0) + 1
            st["bulk_message_new"] = bulk
            dx, dy = _bottom_tab_xy(
                ui_tree, "bottomNavTab_7", "Discover", DISCOVER_TAB_XY
            )
            return _fp(
                {
                    "action": "tap",
                    "x": dx,
                    "y": dy,
                    "reason": f"Back to Hily Discover for the next new person ({planner})",
                    "planner": planner,
                    "llm_provider": None,
                },
                "hily_fixed_fc_discover_tab",
            )

    if _on_likes_sent(ui_tree, bulk) and not req:
        # r53 (live 27 Nov 2026): after 4 sends the next people sat in the
        # grid row behind the bottom nav — scroll Likes sent before calling
        # it empty. Stop scrolling once the visible names stop changing.
        names = "|".join(
            str(n.get("text") or "")
            for n in _parse_compact_nodes(ui_tree)
            if str(n.get("id") or "").lower().endswith("center_name")
        )
        scrolls = int(bulk.get("_ls_scrolls") or 0)
        if scrolls < 4 and names != str(bulk.get("_ls_names") or "\x00"):
            bulk["_ls_scrolls"] = scrolls + 1
            bulk["_ls_names"] = names
            st["bulk_message_new"] = bulk
            return _fp(
                {
                    "action": "swipe",
                    "x1": 540,
                    "y1": 1800,
                    "x2": 540,
                    "y2": 900,
                    "duration_ms": 450,
                    "reason": (
                        f"Scroll Hily Likes sent for more envelopes ({done}/{cap} sent) ({planner})"
                    ),
                    "planner": planner,
                    "llm_provider": None,
                },
                "hily_fixed_fc_likes_sent_scroll",
            )
        bulk["_via_discover"] = True
        st["bulk_message_new"] = bulk
        dx, dy = _bottom_tab_xy(ui_tree, "bottomNavTab_7", "Discover", DISCOVER_TAB_XY)
        return _fp(
            {
                "action": "tap",
                "x": dx,
                "y": dy,
                "reason": (
                    f"Likes sent has no free envelopes left ({done}/{cap}) — "
                    f"go to Discover for new people ({planner})"
                ),
                "planner": planner,
                "llm_provider": None,
            },
            "hily_fixed_fc_to_discover",
        )
    if False:
        return _fp(
            {
                "action": "done",
                "reason": (
                    f"Hily Likes sent has no chat_request envelopes left "
                    f"after {done}/{cap} ({planner})"
                ),
                "planner": planner,
                "llm_provider": None,
                "stopped_reason": "no_more_targets",
            },
            "hily_fixed_fc_no_targets",
        )

    # Finder / elsewhere — open Activity. Never tap deck Crush.
    tries = int(bulk.get("_activity_tries") or 0) + 1
    bulk["_activity_tries"] = tries
    bulk["_ls_tapped"] = False
    st["bulk_message_new"] = bulk
    if tries > 3:
        return _fp(
            {
                "action": "fail",
                "reason": (
                    f"Hily Activity tab did not open after 3 taps — stop, nothing sent ({planner})"
                ),
                "planner": planner,
                "llm_provider": None,
            },
            "hily_fixed_fc_activity_fail",
        )
    ax, ay = _bottom_tab_xy(ui_tree, "bottomNavTab_4", "Activity", ACTIVITY_TAB_XY)
    return _fp(
        {
            "action": "tap",
            "x": ax,
            "y": ay,
            "reason": (f"Open Hily Activity for Likes-sent first-contact ({planner})"),
            "planner": planner,
            "llm_provider": None,
        },
        "hily_fixed_fc_activity",
    )
