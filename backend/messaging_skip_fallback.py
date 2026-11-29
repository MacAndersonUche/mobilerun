"""Shared fallback helpers for per-contact messaging failures."""

from __future__ import annotations

from typing import Any, Dict


def _norm_name(name: str) -> str:
    return " ".join(str(name or "").strip().lower().split())


def note_contact_skip(
    store: Dict[str, Any],
    *,
    reason: str,
    name: str = "",
    skip_list_key: str = "skip_names",
) -> int:
    """Record a per-contact skip without counting it as a sent opener."""
    store["skipped_n"] = int(store.get("skipped_n") or 0) + 1
    store["last_skip_reason"] = str(reason or "").strip()
    who = str(name or "").strip()
    if who:
        want = _norm_name(who)
        names = [str(x) for x in (store.get(skip_list_key) or []) if str(x).strip()]
        if want and all(_norm_name(x) != want for x in names):
            names.append(who)
            store[skip_list_key] = names
    return int(store["skipped_n"] or 0)
