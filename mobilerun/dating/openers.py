"""Template opener library for Dating mode (first-contact only, no LLM).

Slots by Europe/London local time (shared by every runner + the guard):
  evening   00:00–01:59 and 17:00–23:59
  morning   02:00–11:59
  afternoon 12:00–16:59
  any       time-neutral (always eligible with the current slot)

Rules:
- Random pick among current slot + any
- If that pool is empty, fall back to any enabled saved template (never
  MESSAGE_BANK / config/dating_openers.json defaults)
- Never repeat the same template to the same match
- Avoid the same line twice in a row within a run
- {name} placeholder only when a real name is known; otherwise omit
- Active templates clamped to 2-50
"""

from __future__ import annotations

import json
import random
import re
from copy import deepcopy
from dataclasses import asdict, dataclass, field
from datetime import datetime, time as dtime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple
from zoneinfo import ZoneInfo

LONDON = ZoneInfo("Europe/London")

BUCKETS = ("morning", "afternoon", "evening", "any")
MIN_ACTIVE = 2
MAX_ACTIVE = 50

_DEFAULT_PATHS = [
    Path(__file__).resolve().parents[2] / "config" / "dating_openers.json",
    Path.cwd() / "config" / "dating_openers.json",
]


@dataclass
class OpenerTemplate:
    id: str
    text: str
    bucket: str = "any"  # morning | afternoon | evening | any
    enabled: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "OpenerTemplate":
        from mobilerun.dating.text_sanitize import strip_em_en_dashes

        bucket = str(data.get("bucket") or "any").lower()
        if bucket not in BUCKETS:
            bucket = "any"
        return cls(
            id=str(data.get("id") or ""),
            text=strip_em_en_dashes(str(data.get("text") or "").strip()),
            bucket=bucket,
            enabled=template_is_enabled(data),
        )


@dataclass
class OpenerLibrary:
    templates: List[OpenerTemplate] = field(default_factory=list)
    opener_mode: str = "templates"  # templates | ai
    version: int = 1
    min_active: int = MIN_ACTIVE
    max_active: int = MAX_ACTIVE
    # Per-app override: package_name -> templates | ai | None (inherit global)
    per_app_mode: Dict[str, str] = field(default_factory=dict)
    # Rotation / no-repeat state
    used_by_match: Dict[str, List[str]] = field(default_factory=dict)
    last_sent_template_id: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "version": self.version,
            "opener_mode": self.opener_mode,
            "min_active": self.min_active,
            "max_active": self.max_active,
            "per_app_mode": dict(self.per_app_mode),
            "templates": [t.to_dict() for t in self.templates],
            "used_by_match": {k: list(v) for k, v in self.used_by_match.items()},
            "last_sent_template_id": self.last_sent_template_id,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "OpenerLibrary":
        raw = data or {}
        templates = [
            OpenerTemplate.from_dict(t)
            for t in (raw.get("templates") or [])
            if t and t.get("id") and t.get("text")
        ]
        mode = str(raw.get("opener_mode") or "templates").lower()
        if mode not in ("templates", "ai"):
            mode = "templates"
        per_app = {}
        for k, v in (raw.get("per_app_mode") or {}).items():
            vv = str(v).lower()
            if vv in ("templates", "ai"):
                per_app[str(k)] = vv
        used = {
            str(k): [str(x) for x in (v or [])]
            for k, v in (raw.get("used_by_match") or {}).items()
        }
        return cls(
            templates=templates,
            opener_mode=mode,
            version=int(raw.get("version") or 1),
            min_active=int(raw.get("min_active") or MIN_ACTIVE),
            max_active=int(raw.get("max_active") or MAX_ACTIVE),
            per_app_mode=per_app,
            used_by_match=used,
            last_sent_template_id=raw.get("last_sent_template_id"),
        )

    def active_templates(self) -> List[OpenerTemplate]:
        enabled = [t for t in self.templates if t.enabled and t.text]
        # Prefer first max_active enabled (UI should enforce; clamp here)
        return (
            enabled[: max(self.min_active, min(self.max_active, len(enabled) or 0))]
            or enabled
        )

    def mode_for_app(self, package_name: str = "") -> str:
        if package_name and package_name in self.per_app_mode:
            return self.per_app_mode[package_name]
        return self.opener_mode

    def set_template(self, tmpl: OpenerTemplate) -> None:
        for i, t in enumerate(self.templates):
            if t.id == tmpl.id:
                self.templates[i] = tmpl
                return
        self.templates.append(tmpl)

    def delete_template(self, template_id: str) -> bool:
        before = len(self.templates)
        self.templates = [t for t in self.templates if t.id != template_id]
        return len(self.templates) < before

    def enabled_count(self) -> int:
        return sum(1 for t in self.templates if t.enabled)


def default_openers_path() -> Path:
    for p in _DEFAULT_PATHS:
        if p.exists():
            return p
    return _DEFAULT_PATHS[0]


def load_default_library(path: Optional[Path] = None) -> OpenerLibrary:
    path = path or default_openers_path()
    if not path.exists():
        return OpenerLibrary()
    data = json.loads(path.read_text())
    return OpenerLibrary.from_dict(data)


def merge_with_defaults(
    user_data: Optional[Dict[str, Any]],
    *,
    defaults: Optional[OpenerLibrary] = None,
) -> OpenerLibrary:
    """User library wins; empty user → seed from file defaults.

    Portal settings UI / seed loads may still use this. Fixed runners and
    job attach paths must use ``library_from_saved`` instead so file defaults
    never become the live message bank.
    """
    base = defaults or load_default_library()
    if not user_data:
        return deepcopy(base)
    lib = OpenerLibrary.from_dict(user_data)
    if not lib.templates:
        lib.templates = list(base.templates)
    return lib


NO_SAVED_TEMPLATES_REASON = "no saved templates"


def template_is_enabled(tmpl: Any) -> bool:
    """True unless the template is explicitly disabled (handles Dynamo quirks)."""
    if not isinstance(tmpl, dict):
        return bool(getattr(tmpl, "enabled", True))
    if "enabled" not in tmpl:
        return True
    raw = tmpl.get("enabled")
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, (int, float)):
        return raw != 0
    s = str(raw or "").strip().lower()
    if s in ("", "1", "true", "yes", "on"):
        return True
    if s in ("0", "false", "no", "off"):
        return False
    return bool(raw)


def library_from_saved(user_data: Optional[Dict[str, Any]]) -> OpenerLibrary:
    """Load ONLY the saved template list — never merge ``dating_openers.json``."""
    if isinstance(user_data, dict) and isinstance(user_data.get("templates"), list):
        return OpenerLibrary.from_dict(user_data)
    return OpenerLibrary(templates=[])


def has_enabled_saved_templates(state_or_lib: Optional[Any]) -> bool:
    """True when a job/state opener_library has at least one enabled template."""
    raw = state_or_lib
    if isinstance(state_or_lib, dict) and "templates" not in state_or_lib:
        raw = state_or_lib.get("opener_library")
    lib = library_from_saved(raw if isinstance(raw, dict) else None)
    return bool(lib.active_templates())


def seed_child_opener_library(
    parent: Optional[Dict[str, Any]], child: Optional[Dict[str, Any]]
) -> None:
    """Copy job-level opener_library into a nested planner state if missing/empty."""
    if not isinstance(parent, dict) or not isinstance(child, dict):
        return
    if has_enabled_saved_templates(child):
        return
    lib = parent.get("opener_library")
    if isinstance(lib, dict) and has_enabled_saved_templates(lib):
        child["opener_library"] = deepcopy(lib)
        child.pop("no_saved_templates", None)
        child.pop("messaging_skip_reason", None)
        return
    if parent.get("no_saved_templates"):
        child["no_saved_templates"] = True
    if parent.get("messaging_skip_reason"):
        child["messaging_skip_reason"] = parent.get("messaging_skip_reason")


def ensure_saved_opener_library_on_state(
    state: Optional[Dict[str, Any]],
    job: Optional[Dict[str, Any]] = None,
) -> OpenerLibrary:
    """Make sure ``state['opener_library']`` has enabled saved templates when possible.

    Resolution order: state → job.opener_library → settings via job user_id/owner.
    Never merges file defaults.
    """
    st = state if isinstance(state, dict) else None
    if st is not None and has_enabled_saved_templates(st):
        return library_from_saved(st.get("opener_library"))

    job = job if isinstance(job, dict) else {}
    raw = (
        job.get("opener_library")
        if isinstance(job.get("opener_library"), dict)
        else None
    )
    if has_enabled_saved_templates(raw):
        if st is not None:
            st["opener_library"] = deepcopy(raw)
            st.pop("no_saved_templates", None)
            st.pop("messaging_skip_reason", None)
        return library_from_saved(raw)

    uid = (
        str(job.get("user_id") or "").strip()
        or str(job.get("owner") or "").strip()
        or (str(st.get("user_id") or "").strip() if st else "")
    )
    if uid:
        try:
            try:
                from backend.storage import get_user_setting  # type: ignore
            except ImportError:  # pragma: no cover
                from storage import get_user_setting

            loaded = get_user_setting(uid, "dating_openers")
            if has_enabled_saved_templates(loaded):
                if st is not None:
                    st["opener_library"] = deepcopy(loaded)
                    st.pop("no_saved_templates", None)
                    st.pop("messaging_skip_reason", None)
                if job is not None:
                    job["opener_library"] = deepcopy(loaded)
                return library_from_saved(loaded)
        except Exception:
            pass

    if st is not None:
        st.setdefault(
            "opener_library",
            {"version": 1, "opener_mode": "templates", "templates": []},
        )
        st["no_saved_templates"] = True
        st["messaging_skip_reason"] = NO_SAVED_TEMPLATES_REASON
    return OpenerLibrary(templates=[])


def bucket_for_local_time(now: Optional[datetime] = None) -> str:
    """Return morning | afternoon | evening for Europe/London local time.

    00:00–01:59 evening · 02:00–11:59 morning · 12:00–16:59 afternoon ·
    17:00–23:59 evening. Shared by every dating runner and the message guard.
    """
    if now is None:
        now = datetime.now(LONDON)
    if isinstance(now, datetime):
        if now.tzinfo is None:
            # Tests pass naive datetimes as Europe/London wall-clock.
            t = now.time()
        else:
            t = now.astimezone(LONDON).time()
    else:
        t = now
    # Late night continues evening until 02:00
    if t < dtime(2, 0):
        return "evening"
    if t < dtime(12, 0):
        return "morning"
    if t < dtime(17, 0):
        return "afternoon"
    return "evening"


_NAME_PLACEHOLDER = re.compile(r"\{\s*name\s*\}", re.I)
# Trailing fragments after stripping unknown name, e.g. "Hey ," → "Hey"
_CLEAN_SPACE = re.compile(r"[ \t]{2,}")
_CLEAN_PUNCT = re.compile(r"\s+([,;])")


def render_opener_text(text: str, name: Optional[str] = None) -> str:
    """Substitute {name} only when known; otherwise omit the placeholder cleanly."""
    known = bool(
        name
        and str(name).strip()
        and str(name).strip().lower()
        not in (
            "unknown",
            "match",
            "someone",
            "?",
        )
    )
    if known:
        out = _NAME_PLACEHOLDER.sub(str(name).strip(), text)
    else:
        out = _NAME_PLACEHOLDER.sub("", text)
        out = _CLEAN_PUNCT.sub(r"\1", out)
        out = _CLEAN_SPACE.sub(" ", out)
        out = out.replace(" ,", ",").replace("  ", " ").strip()
        # Fix "Hey ," leftovers
        out = re.sub(r"\s+,", ",", out)
        out = re.sub(r"^[,;\-\s]+", "", out)
        out = re.sub(r"\s{2,}", " ", out).strip()
    return out.strip()


@dataclass
class OpenerPick:
    template_id: str
    text: str
    bucket: str
    raw_text: str
    used_llm: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _eligible(
    lib: OpenerLibrary,
    bucket: str,
    *,
    match_key: str,
    exclude_ids: Optional[Set[str]] = None,
) -> List[OpenerTemplate]:
    used = set(lib.used_by_match.get(match_key) or [])
    if exclude_ids:
        used |= set(exclude_ids)
    active = lib.active_templates()
    # Primary: current bucket; always allow "any" neutrals in the pool
    pool = [
        t
        for t in active
        if t.id not in used and (t.bucket == bucket or t.bucket == "any")
    ]
    return pool


def pick_template_opener(
    lib: OpenerLibrary,
    *,
    match_id: str,
    package_name: str = "",
    profile_name: Optional[str] = None,
    now: Optional[datetime] = None,
    rng: Optional[random.Random] = None,
    accept_text: Optional[Callable[[str], bool]] = None,
) -> OpenerPick:
    """
    Pick a first-contact opener from templates.
    Raises ValueError if library cannot satisfy (caller may fall back to AI).

    ``accept_text``: optional predicate on the rendered line (e.g. honeyboard
    keyable). When set, only matching templates are chosen; if none match in
    the normal pool, broader pools are tried before raising.
    """
    rng = rng or random.Random()
    match_key = f"{package_name}:{match_id}" if package_name else str(match_id)
    bucket = bucket_for_local_time(now)
    exclude: Set[str] = set()
    if lib.last_sent_template_id:
        exclude.add(lib.last_sent_template_id)

    def _filter(pool: List[OpenerTemplate]) -> List[OpenerTemplate]:
        if not accept_text:
            return list(pool)
        out: List[OpenerTemplate] = []
        for t in pool:
            rendered = render_opener_text(t.text, profile_name)
            if accept_text(rendered):
                out.append(t)
        return out

    pool = _filter(_eligible(lib, bucket, match_key=match_key, exclude_ids=exclude))
    if not pool:
        # Allow repeating last_sent across matches if pool empty, still no-repeat per match
        pool = _filter(_eligible(lib, bucket, match_key=match_key, exclude_ids=None))
    if not pool:
        # Slot pool empty (e.g. 02:00 UK morning with only evening lines): use
        # every unused enabled template regardless of morning/afternoon/evening.
        used = set(lib.used_by_match.get(match_key) or [])
        pool = _filter([t for t in lib.active_templates() if t.id not in used])
    if not pool:
        # All enabled templates already used for this match — allow repeats
        # across the full saved library (still never file defaults / MESSAGE_BANK).
        pool = _filter(list(lib.active_templates()))
    if not pool:
        raise ValueError(f"No unused templates left for match {match_key}")

    # Random among current slot + any, or the cross-slot fallback pool
    tmpl = rng.choice(pool)
    rendered = render_opener_text(tmpl.text, profile_name)

    # Record usage
    lib.used_by_match.setdefault(match_key, []).append(tmpl.id)
    lib.last_sent_template_id = tmpl.id

    return OpenerPick(
        template_id=tmpl.id,
        text=rendered,
        bucket=bucket,
        raw_text=tmpl.text,
        used_llm=False,
    )


def compose_dating_message(
    *,
    is_opener: bool,
    lib: OpenerLibrary,
    match_id: str,
    package_name: str = "",
    profile_name: Optional[str] = None,
    now: Optional[datetime] = None,
    rng: Optional[random.Random] = None,
    ai_callable=None,
    inbound_preview: str = "",
) -> Dict[str, Any]:
    """
    Compose an opener or reply.

    - Openers with mode=templates → template library (no LLM)
    - Replies / AI mode openers → ai_callable (required for those paths)
    """
    mode = lib.mode_for_app(package_name)
    if is_opener and mode == "templates":
        pick = pick_template_opener(
            lib,
            match_id=match_id,
            package_name=package_name,
            profile_name=profile_name,
            now=now,
            rng=rng,
        )
        return {
            "text": pick.text,
            "source": "template",
            "template_id": pick.template_id,
            "bucket": pick.bucket,
            "used_llm": False,
            "is_opener": True,
        }

    if ai_callable is None:
        raise ValueError("AI callable required for replies / AI openers")
    text = ai_callable(
        is_opener=is_opener,
        profile_name=profile_name or "",
        inbound_preview=inbound_preview,
        package_name=package_name,
    )
    if isinstance(text, dict):
        out = dict(text)
        out.setdefault("used_llm", True)
        out.setdefault("source", "ai")
        out["is_opener"] = is_opener
        return out
    return {
        "text": str(text),
        "source": "ai",
        "used_llm": True,
        "is_opener": is_opener,
    }


def validate_active_bounds(lib: OpenerLibrary) -> Tuple[bool, str]:
    n = lib.enabled_count()
    lo = lib.min_active or MIN_ACTIVE
    hi = lib.max_active or MAX_ACTIVE
    if n < lo:
        return False, f"Need at least {lo} enabled templates (have {n})"
    if n > hi:
        return False, f"At most {hi} enabled templates (have {n}; disable some)"
    return True, "ok"


def _honeyboard_keyable(text: str) -> bool:
    try:
        from honeyboard_keys import is_honeyboard_keyable
    except ImportError:
        try:
            from backend.honeyboard_keys import is_honeyboard_keyable  # type: ignore
        except ImportError:  # pragma: no cover
            # Letters / space / , ' ? — keep in sync with honeyboard_keys.py
            allowed = set("abcdefghijklmnopqrstuvwxyz ,'?")
            s = (text or "").strip()
            return bool(s) and all(ch in allowed for ch in s.lower())
    return is_honeyboard_keyable(text)


def pick_runner_first_contact_text(
    *,
    fallback_bank: Sequence[str] = (),
    message: str = "",
    state: Optional[Dict[str, Any]] = None,
    now: Optional[datetime] = None,
    match_id: str = "fc",
    package_name: str = "",
    profile_name: Optional[str] = None,
    rng: Optional[random.Random] = None,
    require_keyable: bool = False,
    allow_bank_fallback: bool = False,
) -> str:
    """
    Single source for fixed first-contact runners: saved opener templates only.

    Picks from ``state['opener_library']`` enabled templates (time buckets /
    rotation). Does **not** merge ``config/dating_openers.json`` and does not
    write file defaults into state. Returns ``""`` when no enabled saved
    templates exist (callers skip messaging with ``no saved templates``).

    ``allow_bank_fallback``: legacy test/path only — when True, may use
    ``fallback_bank`` / ``message`` if the saved library is empty.
    """
    raw = (message or "").strip()
    bank = [str(x).strip() for x in (fallback_bank or []) if str(x).strip()]
    accept = _honeyboard_keyable if require_keyable else None
    lib = ensure_saved_opener_library_on_state(
        state if isinstance(state, dict) else None
    )
    if not lib.active_templates():
        if isinstance(state, dict):
            state["no_saved_templates"] = True
            state["messaging_skip_reason"] = NO_SAVED_TEMPLATES_REASON
        if not allow_bank_fallback:
            return ""
    else:
        try:
            # Unique match key per send so we rotate within a run without
            # locking to one person forever when runners lack real match ids.
            done = 0
            if isinstance(state, dict):
                bulk = state.get("bulk_message_new") or state.get("tagged_fixed") or {}
                if isinstance(bulk, dict):
                    done = int(bulk.get("done") or 0)
            mid = f"{match_id}:{done}"
            pick = pick_template_opener(
                lib,
                match_id=mid,
                package_name=package_name or "dating",
                profile_name=profile_name,
                now=now,
                rng=rng,
                accept_text=accept,
            )
            if isinstance(state, dict):
                # Persist rotation only — never file defaults.
                state["opener_library"] = lib.to_dict()
                state["last_opener_template_id"] = pick.template_id
                state["last_opener_bucket"] = pick.bucket
                state.pop("no_saved_templates", None)
            if accept and not accept(pick.text):
                # Cross-slot already tried; fall through to any keyable enabled line
                for t in lib.active_templates():
                    rendered = render_opener_text(t.text, profile_name)
                    if accept(rendered):
                        if isinstance(state, dict):
                            state["last_opener_template_id"] = t.id
                            state["last_opener_bucket"] = t.bucket
                        return rendered
                if not allow_bank_fallback:
                    return ""
            else:
                return pick.text
        except Exception:
            # Library exists — never treat a pick glitch as "no saved templates".
            # Last resort: any enabled saved line (still no MESSAGE_BANK / file defaults).
            for t in lib.active_templates():
                rendered = render_opener_text(t.text, profile_name)
                if accept and not accept(rendered):
                    continue
                if isinstance(state, dict):
                    state["opener_library"] = lib.to_dict()
                    state["last_opener_template_id"] = t.id
                    state["last_opener_bucket"] = t.bucket
                    state.pop("no_saved_templates", None)
                return rendered
            if not allow_bank_fallback:
                return ""

    if not allow_bank_fallback:
        return ""

    # Legacy bank fallback (prefer keyable when required)
    if raw and (not accept or accept(raw)):
        low = raw.lower()
        for phrase in bank:
            if low == phrase.lower():
                return phrase
        if not accept:
            return raw
    for phrase in bank:
        if not accept or accept(phrase):
            return phrase
    return bank[0] if bank else ("hey how are you" if require_keyable else "")


def sticky_first_contact_text(
    store: Dict[str, Any],
    *,
    fallback_bank: Sequence[str] = (),
    message: str = "",
    state: Optional[Dict[str, Any]] = None,
    package_name: str = "",
    profile_name: Optional[str] = None,
    require_keyable: bool = False,
    now: Optional[datetime] = None,
    rng: Optional[random.Random] = None,
    allow_bank_fallback: bool = False,
) -> str:
    """Pick once per person into ``store['text']`` and reuse until cleared.

    Fixed runners used to call ``pick_runner_first_contact_text`` every step;
    the library's no-repeat rule then returned a different line each tick, so
    the landed/send check compared against the wrong text. Stick the chosen
    line on the per-person bulk blob until that send finishes.

    Empty pick (no saved templates) is not written into ``store['text']``.
    """
    if not isinstance(store, dict):
        return pick_runner_first_contact_text(
            fallback_bank=fallback_bank,
            message=message,
            state=state,
            package_name=package_name,
            profile_name=profile_name,
            require_keyable=require_keyable,
            now=now,
            rng=rng,
            allow_bank_fallback=allow_bank_fallback,
        )
    existing = str(store.get("text") or "").strip()
    if existing:
        if require_keyable and not _honeyboard_keyable(existing):
            store.pop("text", None)
            store.pop("template_id", None)
            store.pop("bucket", None)
        else:
            # Re-surface pick metadata on state every step (nested Hily fc
            # state used to leave job-level last_opener_template_id empty).
            if isinstance(state, dict):
                tid = store.get("template_id")
                if tid:
                    state["last_opener_template_id"] = tid
                if store.get("bucket"):
                    state["last_opener_bucket"] = store.get("bucket")
            return existing
    text = pick_runner_first_contact_text(
        fallback_bank=fallback_bank,
        message=message,
        state=state,
        package_name=package_name,
        profile_name=profile_name,
        require_keyable=require_keyable,
        now=now,
        rng=rng,
        allow_bank_fallback=allow_bank_fallback,
    )
    if not text:
        return ""
    if require_keyable and not _honeyboard_keyable(text):
        if not allow_bank_fallback:
            return ""
        try:
            from honeyboard_keys import first_keyable_line
        except ImportError:
            from backend.honeyboard_keys import first_keyable_line  # type: ignore
        text = first_keyable_line(
            list(fallback_bank or ()) + [message or "", "hey how are you"]
        )
        if not text:
            return ""
    store["text"] = text
    if isinstance(state, dict):
        tid = state.get("last_opener_template_id")
        if tid:
            store["template_id"] = tid
        if state.get("last_opener_bucket"):
            store["bucket"] = state.get("last_opener_bucket")
    return text


def clear_sticky_opener(store: Optional[Dict[str, Any]]) -> None:
    """Drop the stuck opener so the next person gets a fresh pick."""
    if isinstance(store, dict):
        store.pop("text", None)
        store.pop("template_id", None)
        store.pop("bucket", None)


def promote_opener_state(
    child: Optional[Dict[str, Any]], parent: Optional[Dict[str, Any]]
) -> None:
    """Copy opener pick metadata from a nested planner state onto the job state.

    Hily fixed-run keeps first-contact bulk under ``hr['fc']``; without this,
    ``last_opener_template_id`` stays empty on the job.
    """
    if not isinstance(child, dict) or not isinstance(parent, dict):
        return
    for k in ("opener_library", "last_opener_template_id", "last_opener_bucket"):
        if k in child and child[k] is not None:
            parent[k] = child[k]


def clamp_enabled_to_max(lib: OpenerLibrary) -> int:
    """If too many are enabled, disable extras from the end (keeps file seeds loadable)."""
    enabled = [t for t in lib.templates if t.enabled]
    hi = lib.max_active or MAX_ACTIVE
    if len(enabled) <= hi:
        return 0
    disabled = 0
    for t in reversed(enabled):
        if lib.enabled_count() <= hi:
            break
        t.enabled = False
        disabled += 1
    return disabled


def summarize_buckets(lib: OpenerLibrary) -> Dict[str, int]:
    counts = {b: 0 for b in BUCKETS}
    for t in lib.templates:
        if t.enabled:
            counts[t.bucket if t.bucket in counts else "any"] += 1
    return counts
