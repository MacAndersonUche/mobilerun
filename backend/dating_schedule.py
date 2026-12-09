"""Dating run workflows / schedules (r44 + workflows): per-app and combo runs.

A workflow fires the same per-app job chain as Run-page Start
(``dating_run.build_job``): apps run one after another, never in parallel.

Shape (stored in the Settings table under ``user:_scheduler:dating_schedules``)::

    {"id", "name", "enabled", "kind": "app"|"combo",
     "items": [{"app": "<package>", "runs": 1, "count": 5}, ...],
     "run_mode": "schedule"|"once"|"manual",
     # schedule (repeat):
     "time": "HH:MM", "days": [0..6] (Mon=0; [] = every day),
     # once (single run at a London datetime):
     "run_at": "YYYY-MM-DDTHH:MM" (Europe/London wall time),
     # manual: saved only (no auto run / schedule); Run now still works
     "dry_run": bool, "device_id", "owner",
     "last_fired_key", "last_fired_at", "last_result"}

Existing scheduled jobs keep working: missing ``run_mode`` means
``schedule``. Times are Europe/London. The StepWorker's 1-minute
EventBridge tick calls ``fire_due``. A slot fires at most once, only
within ``FIRE_WINDOW_S`` of its time, and is skipped when a run is
already active on the device or the phone is offline. Manual workflows
never auto-fire.
"""

from __future__ import annotations

import copy
import logging
import re
import secrets
import time
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional, Tuple

try:
    from dating_run import (
        DEFAULT_LIKES,
        DEFAULT_MODE,
        HILY_MODES,
        FIXED_APP_MODES,
        LIKE_CAP_MODES,
        LIKE_AFTER,
        MAX_COUNT,
        MAX_LIKES,
        RUN_APPS,
        build_job,
        is_coming_soon,
        resolve_package,
    )
except ImportError:  # pragma: no cover
    from backend.dating_run import (  # type: ignore
        DEFAULT_LIKES,
        DEFAULT_MODE,
        HILY_MODES,
        FIXED_APP_MODES,
        LIKE_CAP_MODES,
        LIKE_AFTER,
        MAX_COUNT,
        MAX_LIKES,
        RUN_APPS,
        build_job,
        is_coming_soon,
        resolve_package,
    )

logger = logging.getLogger(__name__)

SCHED_USER = "_scheduler"
SCHED_NAME = "dating_schedules"
FIRE_WINDOW_S = 15 * 60
MAX_RUNS_PER_APP = 10
MAX_SCHEDULES = 50
_TIME_RE = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")
_RUN_AT_RE = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})[T ]([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?"
)
RUN_MODE_SCHEDULE = "schedule"
RUN_MODE_ONCE = "once"
RUN_MODE_MANUAL = "manual"
RUN_MODES = (RUN_MODE_SCHEDULE, RUN_MODE_ONCE, RUN_MODE_MANUAL)


def london_tz():
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo("Europe/London")
    except Exception:  # pragma: no cover - Lambda without tzdata
        from dateutil import tz

        return tz.gettz("Europe/London")


def _now_local(now: Optional[float] = None) -> datetime:
    return datetime.fromtimestamp(time.time() if now is None else now, london_tz())


class ScheduleError(ValueError):
    pass


def parse_run_at(raw: Any) -> Optional[datetime]:
    """Parse a London wall-time run_at string into an aware datetime."""
    if raw is None:
        return None
    if isinstance(raw, datetime):
        if raw.tzinfo is None:
            return raw.replace(tzinfo=london_tz())
        return raw.astimezone(london_tz())
    s = str(raw).strip()
    if not s:
        return None
    m = _RUN_AT_RE.match(s)
    if not m:
        return None
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    h, mi = int(m.group(4)), int(m.group(5))
    sec = int(m.group(6) or 0)
    try:
        return datetime(y, mo, d, h, mi, sec, tzinfo=london_tz())
    except ValueError:
        return None


def format_run_at(dt: datetime) -> str:
    loc = dt.astimezone(london_tz()) if dt.tzinfo else dt.replace(tzinfo=london_tz())
    return loc.strftime("%Y-%m-%dT%H:%M")


def default_workflow_name(items: List[Dict[str, Any]]) -> str:
    """Sensible name from selected dating apps (migration + unnamed saves)."""
    parts = []
    for i in items:
        pkg = i.get("app")
        label = RUN_APPS.get(pkg, (str(pkg or "app"),))[0].title()
        parts.append(label)
    return " + ".join(parts)[:60] or "Workflow"


def migrate_schedule(s: Dict[str, Any]) -> Dict[str, Any]:
    """Ensure legacy schedule rows look like workflows (idempotent)."""
    out = dict(s)
    mode = str(out.get("run_mode") or "").strip().lower()
    if mode not in RUN_MODES:
        out["run_mode"] = (
            RUN_MODE_ONCE
            if out.get("run_at") and not out.get("time")
            else RUN_MODE_SCHEDULE
        )
    if not str(out.get("name") or "").strip():
        out["name"] = default_workflow_name(list(out.get("items") or []))
    if out["run_mode"] == RUN_MODE_ONCE and out.get("run_at"):
        parsed = parse_run_at(out["run_at"])
        if parsed:
            out["run_at"] = format_run_at(parsed)
            out["time"] = parsed.strftime("%H:%M")
    elif out["run_mode"] == RUN_MODE_SCHEDULE:
        out.pop("run_at", None)
    elif out["run_mode"] == RUN_MODE_MANUAL:
        out.pop("run_at", None)
        if not str(out.get("time") or "").strip():
            out["time"] = "20:00"
        if out.get("days") is None:
            out["days"] = []
    return out


def normalize(
    raw: Dict[str, Any], existing: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """Validate + clean a workflow/schedule from the portal. Raises ScheduleError."""
    if not isinstance(raw, dict):
        raise ScheduleError("workflow must be an object")
    base = migrate_schedule(dict(existing or {}))
    items_explicit = "items" in raw
    items_in = raw.get("items", base.get("items"))
    items: List[Dict[str, Any]] = []
    for it in items_in or []:
        if not isinstance(it, dict):
            continue
        raw_app = str(it.get("app") or "")
        pkg = resolve_package(raw_app)
        # Coming soon: reject on create/update when the client sent items;
        # keep legacy saved rows so pause/partial updates do not break.
        if is_coming_soon(pkg) or is_coming_soon(raw_app):
            if items_explicit:
                label = (
                    RUN_APPS.get(pkg or "", (raw_app or "app",))[0].title()
                    if pkg and pkg in RUN_APPS
                    else (raw_app or "app")
                )
                raise ScheduleError(f"{label} is coming soon")
            try:
                runs = int(it.get("runs") or 1)
                count = int(it.get("count") or 5)
            except (TypeError, ValueError):
                runs, count = 1, 5
            items.append(
                {
                    "app": pkg or raw_app,
                    "runs": max(1, min(MAX_RUNS_PER_APP, runs)),
                    "count": max(1, min(MAX_COUNT, count)),
                }
            )
            continue
        if not pkg or pkg not in RUN_APPS:
            raise ScheduleError(f"app not runnable: {it.get('app')}")
        try:
            runs = int(it.get("runs") or 1)
            # Keep explicit 0 (Boo messages=0); ``or 5`` would turn 0 into 5.
            if (
                "count" in it
                and it.get("count") is not None
                and str(it.get("count")).strip() != ""
            ):
                count = int(it.get("count"))
            else:
                count = 5
        except (TypeError, ValueError):
            raise ScheduleError("runs and count must be numbers")
        runs = max(1, min(MAX_RUNS_PER_APP, runs))
        mode = str(it.get("mode") or "").strip().lower()
        if pkg in ("enterprises.dating.boo", "com.hily.app"):
            # Boo / Hily: messages may be 0 when Max likes > 0 (total > 0).
            count = max(0, min(MAX_COUNT, count))
        else:
            count = max(1, min(MAX_COUNT, count))
        if pkg == "com.facebook.katana":
            count = min(count, 50)
        item = {"app": pkg, "runs": runs, "count": count}
        if pkg == "com.taggedapp":
            item["mode"] = mode if mode in ("swipe", "message") else "swipe"
        if pkg == "com.hily.app":
            # r46: Likes only | Message + likes, each with its max likes
            item["mode"] = mode if mode in HILY_MODES else "message_likes"
            count = min(count, 5)
            item["count"] = count
            try:
                likes = int(it.get("likes") or DEFAULT_LIKES)
            except (TypeError, ValueError):
                raise ScheduleError("max likes must be a number")
            item["likes"] = max(1, min(MAX_LIKES, likes))
            if item["mode"] == "message_likes":
                likes_n = int(item.get("likes") or 0)
                if count == 0 and likes_n < 1:
                    raise ScheduleError(
                        "Hily: set Max likes when messages per run is 0"
                    )
                if count + likes_n <= 0:
                    raise ScheduleError(
                        "Hily: set messages or Max likes (total must be more than 0)"
                    )
        if pkg in FIXED_APP_MODES:
            # r50: Boo / Breeze / Taimi / Pure / 3Fun modes (+ Max likes)
            modes_ok = FIXED_APP_MODES[pkg]
            default_mode = DEFAULT_MODE.get(pkg) or modes_ok[0]
            item["mode"] = mode if mode in modes_ok else default_mode
            if item["mode"] in LIKE_CAP_MODES.get(pkg, ()):
                try:
                    # Keep explicit 0 so count=0 + likes=0 can be rejected
                    # (``or DEFAULT`` would turn 0 into the default).
                    if (
                        "likes" in it
                        and it.get("likes") is not None
                        and str(it.get("likes")).strip() != ""
                    ):
                        likes = int(it.get("likes"))
                    else:
                        likes = DEFAULT_LIKES
                except (TypeError, ValueError):
                    raise ScheduleError("max likes must be a number")
                if pkg == "enterprises.dating.boo":
                    if count == 0 and likes < 1:
                        raise ScheduleError(
                            "Boo: set Max likes when messages per run is 0"
                        )
                    if count + max(0, likes) <= 0:
                        raise ScheduleError(
                            "Boo: set messages or Max likes (total must be more than 0)"
                        )
                item["likes"] = max(1, min(MAX_LIKES, likes))
            if pkg == "enterprises.dating.boo" and item["mode"] == "likes":
                if count < 1:
                    raise ScheduleError(
                        "Boo Auto like: choose Auto message + like to use 0 messages"
                    )
        items.append(item)
    if not items:
        raise ScheduleError("pick at least one app")

    run_mode = (
        str(raw.get("run_mode", base.get("run_mode") or RUN_MODE_SCHEDULE))
        .strip()
        .lower()
    )
    if run_mode not in RUN_MODES:
        raise ScheduleError("run_mode must be schedule, once, or manual")

    t = str(raw.get("time", base.get("time")) or "").strip()
    days_in = raw.get("days", base.get("days"))
    if days_in is None:
        days_in = []
    run_at_raw = raw.get("run_at", base.get("run_at"))
    run_at_dt: Optional[datetime] = None

    if run_mode == RUN_MODE_MANUAL:
        # Saved only: no schedule fire and no auto once-run. Keep a
        # placeholder time so legacy readers stay happy.
        m_manual = _TIME_RE.match(t)
        if not m_manual:
            t = "20:00"
        else:
            t = f"{int(m_manual.group(1)):02d}:{m_manual.group(2)}"
        days = []
        run_at_dt = None
    elif run_mode == RUN_MODE_ONCE:
        run_at_dt = parse_run_at(run_at_raw)
        if run_at_dt is None:
            # Allow "now" by using current London minute when run_at omitted on create
            if raw.get("run_at") in (None, "") and not existing:
                run_at_dt = _now_local().replace(second=0, microsecond=0)
            else:
                raise ScheduleError("run_at must be YYYY-MM-DDTHH:MM (London time)")
        t = run_at_dt.strftime("%H:%M")
        days = []
    else:
        m = _TIME_RE.match(t)
        if not m:
            raise ScheduleError("time must be HH:MM (24h, London time)")
        t = f"{int(m.group(1)):02d}:{m.group(2)}"
        try:
            days = sorted({int(d) for d in days_in if 0 <= int(d) <= 6})
        except (TypeError, ValueError):
            raise ScheduleError("days must be 0-6 (Mon-Sun)")
        if len(days) == 7:
            days = []

    kind = "app" if len(items) == 1 and items[0]["runs"] == 1 else "combo"
    name = str(raw.get("name", base.get("name")) or "").strip()[:60]
    if not name:
        name = default_workflow_name(items)
    out = dict(base)
    out.update(
        {
            "id": base.get("id") or f"wf_{secrets.token_hex(5)}",
            "name": name,
            "enabled": bool(raw.get("enabled", base.get("enabled", True))),
            "kind": kind,
            "items": items,
            "run_mode": run_mode,
            "time": t,
            "days": days,
            # Portal no longer offers dry-run — never persist / fire as dry.
            "dry_run": False,
            "device_id": str(raw.get("device_id") or base.get("device_id") or ""),
            "created_at": int(base.get("created_at") or time.time()),
        }
    )
    if run_mode == RUN_MODE_ONCE and run_at_dt is not None:
        out["run_at"] = format_run_at(run_at_dt)
    else:
        out.pop("run_at", None)
    if raw.get("owner"):
        out["owner"] = str(raw["owner"])
    if not out["device_id"]:
        raise ScheduleError("pick your phone first")
    # Edited time/days/run_at: allow the new slot to fire
    if existing and (
        existing.get("time") != t
        or existing.get("days") != days
        or existing.get("run_at") != out.get("run_at")
        or existing.get("run_mode") != run_mode
    ):
        out.pop("last_fired_key", None)
    return out


def _slot(day: datetime, hhmm: str) -> datetime:
    h, m = (int(x) for x in hhmm.split(":"))
    return day.replace(hour=h, minute=m, second=0, microsecond=0)


def _day_ok(s: Dict[str, Any], d: datetime) -> bool:
    days = s.get("days") or []
    return not days or d.weekday() in [int(x) for x in days]


def slot_key(slot: datetime) -> str:
    return slot.strftime("%Y-%m-%d %H:%M")


def next_run(s: Dict[str, Any], now: Optional[float] = None) -> Optional[datetime]:
    """Next London slot not yet fired (None when disabled or manual)."""
    s = migrate_schedule(s)
    if not s.get("enabled"):
        return None
    if s.get("run_mode") == RUN_MODE_MANUAL:
        return None
    loc = _now_local(now)
    if s.get("run_mode") == RUN_MODE_ONCE:
        slot = parse_run_at(s.get("run_at"))
        if slot is None:
            return None
        if slot_key(slot) == s.get("last_fired_key"):
            return None
        if slot.timestamp() + FIRE_WINDOW_S < loc.timestamp():
            return None
        return slot
    for i in range(0, 8):
        day = (loc + timedelta(days=i)).replace(tzinfo=None)
        day = datetime(day.year, day.month, day.day, tzinfo=london_tz())
        if not _day_ok(s, day):
            continue
        slot = _slot(day, s["time"])
        if slot_key(slot) == s.get("last_fired_key"):
            continue
        if slot.timestamp() + FIRE_WINDOW_S < loc.timestamp():
            continue
        return slot
    return None


def due_slot(s: Dict[str, Any], now: Optional[float] = None) -> Optional[datetime]:
    """Slot when it is due now (within the fire window, not fired)."""
    s = migrate_schedule(s)
    if not s.get("enabled"):
        return None
    if s.get("run_mode") == RUN_MODE_MANUAL:
        return None
    loc = _now_local(now)
    if s.get("run_mode") == RUN_MODE_ONCE:
        slot = parse_run_at(s.get("run_at"))
        if slot is None:
            return None
        delta = loc.timestamp() - slot.timestamp()
        if delta < 0 or delta > FIRE_WINDOW_S:
            return None
        if slot_key(slot) == s.get("last_fired_key"):
            return None
        return slot
    day = datetime(loc.year, loc.month, loc.day, tzinfo=london_tz())
    if not _day_ok(s, day):
        return None
    slot = _slot(day, s["time"])
    delta = loc.timestamp() - slot.timestamp()
    if delta < 0 or delta > FIRE_WINDOW_S:
        return None
    if slot_key(slot) == s.get("last_fired_key"):
        return None
    return slot


def build_queue(s: Dict[str, Any]) -> Tuple[List[str], Dict[str, int]]:
    """Run queue (each app repeated ``runs`` times) + per-app counts.

    Coming soon apps in a legacy saved workflow are skipped so fire/run
    does not break.
    """
    queue: List[str] = []
    counts: Dict[str, int] = {}
    for it in s.get("items") or []:
        pkg = it["app"]
        if is_coming_soon(pkg):
            continue
        if (
            "count" in it
            and it.get("count") is not None
            and str(it.get("count")).strip() != ""
        ):
            counts[pkg] = int(it.get("count"))
        else:
            counts[pkg] = 5
        for _ in range(int(it.get("runs") or 1)):
            queue.append(pkg)
            if pkg in LIKE_AFTER:
                queue.append(LIKE_AFTER[pkg])
    return queue, counts


def build_modes(s: Dict[str, Any]) -> Dict[str, str]:
    """r45: per-app run mode from schedule items (Tagged swipe / message)."""
    return {
        it["app"]: str(it.get("mode")) for it in s.get("items") or [] if it.get("mode")
    }


def build_like_caps(s: Dict[str, Any]) -> Dict[str, int]:
    """r46: Hily max likes for the item's mode."""
    out: Dict[str, int] = {}
    for it in s.get("items") or []:
        if it.get("app") == "com.hily.app" and it.get("likes"):
            mode = str(it.get("mode") or "message_likes")
            out[f"com.hily.app:{mode}"] = int(it["likes"])
        elif it.get("app") in LIKE_CAP_MODES and it.get("likes") and it.get("mode"):
            out[f"{it['app']}:{it['mode']}"] = int(it["likes"])  # r50
    return out


def run_active(device_id: str, jobs: List[Dict[str, Any]]) -> Optional[str]:
    """job_id of a running job on this device, if any."""
    for j in jobs or []:
        if str(j.get("status") or "") != "running":
            continue
        if device_id and str(j.get("device_id") or "") not in ("", device_id):
            continue
        return str(j.get("job_id") or "?")
    return None


def stamp_workflow_job(job: Dict[str, Any], s: Dict[str, Any], session_id: str) -> None:
    """Attach workflow config/status fields onto a dating job (mutates job).

    ``run_id`` stays the dating-run chain id (first job_id) so Dating live
    activity ``latest_in_run`` keeps working. ``workflow_session_id`` is the
    portal-facing session key (same value when we mint from that run_id).
    """
    wid = s.get("id")
    job["schedule_id"] = wid
    job["workflow_id"] = wid
    job["workflow_session_id"] = session_id
    job["workflow_name"] = str(s.get("name") or "") or default_workflow_name(
        list(s.get("items") or [])
    )


def app_label(pkg: Optional[str]) -> str:
    return RUN_APPS.get(pkg or "", (str(pkg or "app"),))[0].title()


# Soft ends: daily/message/like limits. Read-time remap so a past session
# that hard-failed on a paywall still shows as done with a short reason.
_SOFT_LIMIT_KEYS = (
    "message_limit",
    "daily_limit",
    "out_of_likes",
    "allowance_exhausted",
    "swipes_exhausted",
)


def _job_text_blob(job: Dict[str, Any]) -> str:
    """Concatenate stored result/error/state notes/history for read-time parse."""
    parts: List[str] = [
        str(job.get("result") or ""),
        str(job.get("error") or ""),
    ]
    st = job.get("state") if isinstance(job.get("state"), dict) else {}
    for k in ("last_action", "goal_result", "last_result"):
        parts.append(str(st.get(k) or ""))
    hist = st.get("history")
    if isinstance(hist, list):
        parts.extend(str(h) for h in hist[-40:])
    for nest_key in ("hily_run", "boo_run", "tinder_run", "hinge_fixed", "fb_dating"):
        nest = st.get(nest_key)
        if isinstance(nest, dict):
            parts.append(str(nest.get("msg_end") or ""))
            if nest.get("_daily_limit"):
                parts.append("daily limit reached")
            if nest.get("stopped_reason"):
                parts.append(str(nest.get("stopped_reason")))
            fc = nest.get("fc") if isinstance(nest.get("fc"), dict) else {}
            bulk = (
                fc.get("bulk_message_new")
                if isinstance(fc.get("bulk_message_new"), dict)
                else {}
            )
            if bulk.get("stopped_reason"):
                parts.append(str(bulk.get("stopped_reason")))
    return " ".join(p for p in parts if p)


def _clean_status_text(s: str) -> str:
    """Short status text: drop planner ids / latency; no em/en dashes."""
    t = str(s or "")
    t = re.sub(
        r"\s*[·•|,;:-]?\s*p50\s*=\s*[\d.]+\s*ms(?:\s+p95\s*=\s*[\d.]+\s*ms)?",
        "",
        t,
        flags=re.I,
    )
    t = re.sub(r"\s*[·•|,;:-]?\s*p95\s*=\s*[\d.]+\s*ms", "", t, flags=re.I)
    t = re.sub(r"\s*\(\s*daily\s+cap\s+\d+\s*\)", "", t, flags=re.I)
    t = re.sub(r"\s*\([a-z][a-z0-9]*(?:_[a-z0-9]+)+\)", "", t, flags=re.I)
    t = t.replace("—", ",").replace("–", ",").replace(" - ", ", ")
    t = re.sub(r"\s{2,}", " ", t).strip(" ,;.")
    return t


def detect_soft_limit(job: Dict[str, Any]) -> Optional[str]:
    """Return a short soft-limit label, or None. Uses stored text only."""
    st = job.get("state") if isinstance(job.get("state"), dict) else {}
    for nest_key in ("hily_run", "boo_run", "tinder_run"):
        nest = st.get(nest_key)
        if isinstance(nest, dict):
            if nest.get("_daily_limit"):
                return "daily limit reached"
            sr = str(nest.get("stopped_reason") or "").lower()
            if sr in (
                "message_limit",
                "daily_limit",
                "out_of_likes",
                "allowance_exhausted",
            ):
                return {
                    "message_limit": "message limit reached",
                    "daily_limit": "daily limit reached",
                    "out_of_likes": "out of likes",
                    "allowance_exhausted": "allowance exhausted",
                }[sr]
    blob = _job_text_blob(job).lower()
    if "message limit" in blob or "switched to likes" in blob:
        return "message limit reached"
    if "daily limit" in blob:
        return "daily limit reached"
    if (
        "out of likes" in blob
        or "you're all out of likes" in blob
        or "like limits encourage" in blob
        or "get more likes" in blob
    ):
        return "out of likes"
    pkg = str(
        job.get("dating_app") or st.get("current_app") or job.get("package") or ""
    ).lower()
    # Past Bumble runs hard-failed on the Get CTA of the out-of-likes sheet.
    if "bumble" in pkg and (
        "get cta" in blob or "paid wording (get" in blob or "get more likes" in blob
    ):
        return "out of likes"
    return None


def _parse_counts_from_text(text: str) -> Tuple[int, int]:
    """Best-effort messages / likes from a free-text job result.

    Prefer ``N/M likes`` numerators (including ``0/20 likes``). Never treat a
    successful 0 as missing and fall through to the denominator (``20 likes``).
    """
    s = _clean_status_text(text)
    messages = 0
    likes = 0
    likes_from_ratio = False
    m = re.search(r"\bsent\s+(\d+)\s*/\s*\d+\b", s, flags=re.I) or re.search(
        r"\b(\d+)\s*/\s*\d+\s+messages?\b", s, flags=re.I
    )
    if m:
        messages = int(m.group(1))
    m = re.search(r"\b(\d+)\s*/\s*\d+\s+finder\s+likes\b", s, flags=re.I) or re.search(
        r"\b(\d+)\s*/\s*\d+\s+likes\b", s, flags=re.I
    )
    if m:
        likes = int(m.group(1))
        likes_from_ratio = True
    if not likes_from_ratio:
        # Bare ``N likes`` — do not match the denominator of ``0/20 likes``.
        m = re.search(r"(?<![/\d])\b(\d+)\s+likes\b", s, flags=re.I)
        if m:
            likes = int(m.group(1))
            likes_from_ratio = True
    if not likes_from_ratio:
        m = re.search(r"\b(?:swiped|finished)\s+(\d+)\s*/\s*\d+\b", s, flags=re.I)
        if m:
            likes = int(m.group(1))
    return messages, likes


def job_progress(job: Dict[str, Any]) -> Dict[str, int]:
    """Swipes / messages sent / failed from a dating job state (status layer).

    Uses the same counter snapshot helper as durable dating stats so failed or
    stopped workflow rows still show real per app progress across every fixed
    runner, including Tagged's ``tagged_fixed.done`` and Yubo's ``yubo_card``.
    """
    st = job.get("state") if isinstance(job.get("state"), dict) else {}
    try:
        from dating_stats_io import _counter_snapshot
    except ImportError:
        from backend.dating_stats_io import _counter_snapshot  # type: ignore

    messages, swipes = _counter_snapshot(st, job)
    txt_m, txt_l = _parse_counts_from_text(_job_text_blob(job))
    messages = max(messages, txt_m)
    swipes = max(swipes, txt_l)
    soft = detect_soft_limit(job)
    raw_failed = str(job.get("status") or "") == "failed"
    failed = 1 if raw_failed and not soft else 0
    return {
        "swipes": swipes,
        "messages_sent": messages,
        "failed": failed,
    }


def normalize_job_outcome(job: Dict[str, Any]) -> Dict[str, Any]:
    """Read-time per-app status for workflow cards (no rerun required).

    Soft limit / paywall ends (message limit, daily limit, out of likes)
    display as completed with counts + short reason, even when the stored
    job status was ``failed``.
    """
    raw = str(job.get("status") or "") or "unknown"
    soft = detect_soft_limit(job)
    prog = job_progress(job)
    raw_reason = ""
    if raw == "failed":
        raw_reason = str(job.get("error") or job.get("result") or "failed")
    elif raw == "completed":
        raw_reason = str(job.get("result") or "completed")
    else:
        raw_reason = str(job.get("result") or job.get("error") or "")
    cleaned = _clean_status_text(raw_reason)
    status = raw
    if soft and raw in ("failed", "completed", "stopped"):
        status = "completed"
    # Build a short display reason the frontend can format.
    bits: List[str] = []
    if prog.get("messages_sent") or (
        soft == "message limit reached" or "sent " in cleaned.lower()
    ):
        # Prefer explicit sent N/M from text when present
        m = re.search(r"\bsent\s+(\d+)\s*/\s*(\d+)\b", cleaned, flags=re.I)
        if m:
            bits.append(f"{m.group(1)}/{m.group(2)} messages")
        elif prog.get("messages_sent"):
            bits.append(f"{prog['messages_sent']} messages")
    # Prefer explicit N/M likes from text (including 0/20) over the absolute count.
    like_m = re.search(
        r"\b(\d+)\s*/\s*(\d+)\s+(?:finder\s+)?likes\b", cleaned, flags=re.I
    )
    if like_m:
        bits.append(f"{like_m.group(1)}/{like_m.group(2)} likes")
    elif prog.get("swipes"):
        bits.append(f"{prog['swipes']} likes")
    elif soft in ("daily limit reached", "out of likes") and re.search(
        r"\blikes\b", cleaned, flags=re.I
    ):
        # Soft end with 0 confirmed likes — still show the zero count.
        bits.append(f"{int(prog.get('swipes') or 0)} likes")
    elif soft == "out of likes" and "likes" not in " ".join(bits).lower():
        # Count missing from stored state/result: still name the soft end.
        pass
    if soft:
        bits.append(soft)
    elif cleaned:
        # Hard fail / stop: keep the partial counts AND the reason.
        bits.append(cleaned)
    reason = ", ".join(bits) if bits else cleaned
    missing: List[str] = []
    if soft == "out of likes" and not prog.get("swipes"):
        missing.append("like count")
    if (
        soft == "message limit reached"
        and not prog.get("swipes")
        and not re.search(r"finder\s+likes|\b\d+\s+likes\b", cleaned, flags=re.I)
    ):
        missing.append("like count after message limit")
    return {
        "status": status,
        "reason": reason,
        "progress": prog,
        "stopped_reason": {
            "message limit reached": "message_limit",
            "daily limit reached": "daily_limit",
            "out of likes": "out_of_likes",
            "allowance exhausted": "allowance_exhausted",
        }.get(soft or "", ""),
        "soft_limit": soft or "",
        "missing": missing,
        "raw_status": raw,
    }


def _session_key(job: Dict[str, Any]) -> str:
    return str(
        job.get("workflow_session_id") or job.get("run_id") or job.get("job_id") or ""
    )


def jobs_for_workflow(
    workflow_id: str, jobs: List[Dict[str, Any]]
) -> List[Dict[str, Any]]:
    """Dating jobs tied to this workflow (any session), newest first preferred."""
    wid = str(workflow_id or "")
    out: List[Dict[str, Any]] = []
    for j in jobs or []:
        if not isinstance(j, dict):
            continue
        if str(j.get("workflow_id") or j.get("schedule_id") or "") != wid:
            continue
        out.append(j)
    return out


def latest_session_id(
    workflow: Dict[str, Any], jobs: List[Dict[str, Any]]
) -> Optional[str]:
    """Most recent session for a workflow (stored last_session_id or from jobs)."""
    stored = str(workflow.get("last_session_id") or "").strip()
    if stored:
        return stored
    for j in jobs_for_workflow(str(workflow.get("id") or ""), jobs):
        sid = _session_key(j)
        if sid:
            return sid
    return None


def session_jobs(session_id: str, jobs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """All child dating jobs for one workflow session (oldest first)."""
    sid = str(session_id or "")
    if not sid:
        return []
    matched = [
        j for j in (jobs or []) if isinstance(j, dict) and _session_key(j) == sid
    ]
    # list_recent_jobs is newest first; reverse for chronological app order
    return list(reversed(matched))


def live_session(
    workflow: Dict[str, Any],
    jobs: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Live / final status for the workflow's latest session.

    While any child dating job is running: status=running, current app,
    step X of N, and that app's swipe/message progress. When the session
    ends: per-app completed/failed with reason.
    """
    queue, _counts = build_queue(workflow)
    # Collapse like-after steps for display (one step per dating app run)
    display_queue = [q for q in queue if q in RUN_APPS]
    step_total = len(display_queue) or len(list(workflow.get("items") or []))
    empty: Dict[str, Any] = {
        "session_id": None,
        "status": "idle",
        "current_app": None,
        "current_app_label": None,
        "step_index": 0,
        "step_total": step_total,
        "progress": {"swipes": 0, "messages_sent": 0, "failed": 0},
        "apps": [],
        "job_id": None,
        "pending_run": bool(workflow.get("pending_run")),
    }
    if jobs is None:
        try:
            jobs = _storage().list_recent_jobs(limit=60)
        except Exception:
            jobs = []
    sid = latest_session_id(workflow, jobs)
    if not sid:
        return empty
    children = session_jobs(sid, jobs)
    if not children:
        # Session id stored but jobs aged out of recent list
        return {
            **empty,
            "session_id": sid,
            "status": "idle",
        }

    apps_out: List[Dict[str, Any]] = []
    running_job: Optional[Dict[str, Any]] = None
    for j in children:
        pkg = str(
            j.get("dating_app") or (j.get("state") or {}).get("current_app") or ""
        )
        if pkg and pkg not in RUN_APPS and "#" in pkg:
            continue  # skip internal like-after steps in UI
        raw_st = str(j.get("status") or "")
        outcome = normalize_job_outcome(j)
        # Running jobs keep live status; finished ones use read-time remap
        # so soft limits (message/daily/out of likes) show as completed.
        if raw_st == "running":
            st = "running"
            reason = str(j.get("result") or "")
            prog = job_progress(j)
            stopped = ""
            soft = ""
            missing: List[str] = []
        else:
            st = str(outcome.get("status") or raw_st or "unknown")
            reason = str(outcome.get("reason") or "")
            prog = outcome.get("progress") or job_progress(j)
            stopped = str(outcome.get("stopped_reason") or "")
            soft = str(outcome.get("soft_limit") or "")
            missing = list(outcome.get("missing") or [])
        apps_out.append(
            {
                "app": pkg,
                "label": app_label(pkg),
                "status": st or "unknown",
                "reason": reason,
                "progress": prog,
                "stopped_reason": stopped,
                "soft_limit": soft,
                "missing": missing,
                "job_id": j.get("job_id"),
            }
        )
        if raw_st == "running":
            running_job = j

    # Pending apps from the active job's remaining queue
    if running_job is not None:
        remaining = [q for q in (running_job.get("run_queue") or []) if q in RUN_APPS]
        seen = {a["app"] for a in apps_out}
        for pkg in remaining:
            if pkg in seen:
                continue
            apps_out.append(
                {
                    "app": pkg,
                    "label": app_label(pkg),
                    "status": "pending",
                    "reason": "",
                    "progress": {"swipes": 0, "messages_sent": 0, "failed": 0},
                    "job_id": None,
                }
            )

    if running_job is not None:
        pkg = str(
            running_job.get("dating_app")
            or (running_job.get("state") or {}).get("current_app")
            or ""
        )
        # step index: completed apps before this one + 1
        done_before = sum(
            1
            for a in apps_out
            if a.get("app") != pkg and a.get("status") in ("completed", "failed")
        )
        # Prefer position in display_queue when available
        step_index = done_before + 1
        if display_queue and pkg in display_queue:
            # Count how many of this pkg occurrence we are on
            finished_same = sum(
                1
                for a in apps_out
                if a.get("app") == pkg and a.get("status") in ("completed", "failed")
            )
            occ = 0
            for i, q in enumerate(display_queue):
                if q != pkg:
                    continue
                if occ == finished_same:
                    step_index = i + 1
                    break
                occ += 1
        prog = job_progress(running_job)
        return {
            "session_id": sid,
            "status": "running",
            "current_app": pkg,
            "current_app_label": app_label(pkg),
            "step_index": step_index,
            "step_total": step_total or max(step_index, len(apps_out)),
            "progress": prog,
            "apps": apps_out,
            "job_id": running_job.get("job_id"),
            "pending_run": bool(workflow.get("pending_run")),
        }

    # Session finished: aggregate final status
    if any(a.get("status") == "failed" for a in apps_out):
        final = "failed"
    elif apps_out and all(
        a.get("status") in ("completed", "stopped", "cancelled") for a in apps_out
    ):
        final = "completed"
    elif apps_out:
        final = str(apps_out[-1].get("status") or "idle")
    else:
        final = "idle"
    last = children[-1] if children else None
    return {
        "session_id": sid,
        "status": final,
        "current_app": None,
        "current_app_label": None,
        "step_index": step_total,
        "step_total": step_total or len(apps_out),
        "progress": job_progress(last) if last else empty["progress"],
        "apps": apps_out,
        "job_id": last.get("job_id") if last else None,
        "pending_run": bool(workflow.get("pending_run")),
    }


# ---- storage -------------------------------------------------------------


def _storage():
    try:
        import storage  # type: ignore
    except ImportError:  # pragma: no cover
        from backend import storage  # type: ignore
    return storage


def load_all() -> List[Dict[str, Any]]:
    data = _storage().get_user_setting(SCHED_USER, SCHED_NAME) or {}
    out = data.get("schedules") if isinstance(data, dict) else None
    migrated = [migrate_schedule(dict(s)) for s in (out or []) if isinstance(s, dict)]
    # Persist migration when legacy rows lack run_mode / name
    dirty = False
    raw_list = [dict(s) for s in (out or []) if isinstance(s, dict)]
    if len(raw_list) == len(migrated):
        for before, after in zip(raw_list, migrated):
            if before.get("run_mode") != after.get("run_mode") or before.get(
                "name"
            ) != after.get("name"):
                dirty = True
                break
    if dirty:
        try:
            save_all(migrated)
        except Exception as e:  # pragma: no cover
            logger.warning("workflow migrate save failed: %s", e)
    return migrated


def save_all(schedules: List[Dict[str, Any]]) -> None:
    cleaned = [migrate_schedule(dict(s)) for s in schedules]
    _storage().save_user_setting(
        SCHED_USER, SCHED_NAME, {"schedules": cleaned[:MAX_SCHEDULES]}
    )


def with_next(
    s: Dict[str, Any],
    now: Optional[float] = None,
    *,
    jobs: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    out = migrate_schedule(s)
    nr = next_run(out, now)
    out["next_run"] = nr.isoformat() if nr else None
    out["next_run_label"] = nr.strftime("%a %d %b %H:%M") + " London" if nr else None
    steps = []
    for it in out.get("items") or []:
        pkg = it.get("app")
        label = RUN_APPS.get(pkg, (str(pkg or "app"),))[0].title()
        mode = it.get("mode")
        runs = int(it.get("runs") or 1)
        bit = label
        if mode:
            bit = f"{bit} {mode}"
        if runs > 1:
            bit = f"{bit} x{runs}"
        steps.append(bit)
    out["steps"] = steps
    out["steps_label"] = " then ".join(steps) if steps else ""
    try:
        out["live"] = live_session(out, jobs)
    except Exception as e:  # pragma: no cover
        logger.warning("workflow live status failed: %s", e)
        out["live"] = {
            "session_id": out.get("last_session_id"),
            "status": "idle",
            "step_index": 0,
            "step_total": len(steps),
            "apps": [],
            "pending_run": bool(out.get("pending_run")),
        }
    return out


def queue_workflow_job(
    s: Dict[str, Any],
    *,
    put_job: Callable[[Dict[str, Any]], None],
    recent_jobs: Callable[[], List[Dict[str, Any]]],
    reachable: Callable[[str], bool],
    defer_if_active: bool = True,
) -> Dict[str, Any]:
    """Queue the dating job chain for a workflow. Returns result dict.

    When a run is already active and ``defer_if_active`` is True, the
    workflow is marked pending (caller persists ``pending_run``) instead of
    a silent skip.
    """
    did = str(s.get("device_id") or "")
    res: Dict[str, Any] = {"id": s.get("id")}
    jobs = recent_jobs()
    active = run_active(did, jobs)
    if active:
        if defer_if_active:
            res["result"] = f"queued: waiting for active run to finish ({active})"
            res["pending"] = True
            res["active_job_id"] = active
        else:
            res["result"] = f"skipped: run already active ({active})"
            res["skipped"] = True
            res["active_job_id"] = active
        return res
    if not reachable(did):
        res["result"] = "skipped: phone offline"
        res["skipped"] = True
        return res
    queue, counts = build_queue(s)
    if not queue:
        res["result"] = "skipped: no runnable apps"
        res["skipped"] = True
        return res
    owner = str(s.get("owner") or "").strip() or None
    job = build_job(
        device_id=did,
        queue=queue,
        count=None,
        dry_run=False,
        counts=counts,
        modes=build_modes(s),
        like_caps=build_like_caps(s),
        user_id=owner,
        owner=owner,
    )
    # Session id = dating run_id (first job_id) so child jobs stay linked and
    # Dating live activity can still resolve the active app via latest_in_run.
    session_id = str(job.get("run_id") or job["job_id"])
    stamp_workflow_job(job, s, session_id)
    put_job(job)
    res["result"] = "queued"
    res["job_id"] = job["job_id"]
    res["session_id"] = session_id
    res["workflow_name"] = job.get("workflow_name")
    return res


def _resume_state_from_failed_job(job: Dict[str, Any], now: int) -> Dict[str, Any]:
    """Carry app-specific progress forward, but reset generic worker runtime."""
    st = copy.deepcopy(job.get("state") if isinstance(job.get("state"), dict) else {})
    if not isinstance(st, dict):
        st = {}
    st["steps"] = 0
    st["last_progress_at"] = now
    st["last_ui_progress_at"] = now
    st["offline_streak"] = 0
    st.pop("cancelled", None)
    st.pop("goal_met", None)
    st.pop("goal_satisfied", None)
    st.pop("goal_result", None)
    st.pop("job_busy_sent", None)
    st.pop("job_cleanup_done", None)
    st.pop("recovery_tried", None)
    st.pop("job_busy_ended", None)
    return st


def _build_resume_job(
    workflow: Dict[str, Any], failed_job: Dict[str, Any]
) -> Dict[str, Any]:
    """Fresh queued job that resumes the failed app with preserved app state."""
    pkg = str(
        failed_job.get("dating_app")
        or ((failed_job.get("state") or {}).get("current_app"))
        or ""
    )
    if pkg not in RUN_APPS:
        raise ScheduleError("failed workflow app cannot be resumed")
    queue = [pkg] + [q for q in (failed_job.get("run_queue") or []) if q]
    now = int(time.time())
    prev_lib = failed_job.get("opener_library")
    if not isinstance(prev_lib, dict):
        st = (
            failed_job.get("state") if isinstance(failed_job.get("state"), dict) else {}
        )
        prev_lib = st.get("opener_library") if isinstance(st, dict) else None
    resumed = build_job(
        device_id=str(failed_job.get("device_id") or workflow.get("device_id") or ""),
        queue=queue,
        count=int(failed_job.get("run_count") or 0) or None,
        dry_run=bool(failed_job.get("dry_run")),
        speed_preset=str(failed_job.get("speed_preset") or "balanced"),
        counts=(
            failed_job.get("run_counts")
            if isinstance(failed_job.get("run_counts"), dict)
            else None
        ),
        modes=(
            failed_job.get("run_modes")
            if isinstance(failed_job.get("run_modes"), dict)
            else None
        ),
        like_caps=(
            failed_job.get("run_like_caps")
            if isinstance(failed_job.get("run_like_caps"), dict)
            else None
        ),
        user_id=str(failed_job.get("user_id") or failed_job.get("owner") or "").strip()
        or None,
        owner=str(failed_job.get("owner") or failed_job.get("user_id") or "").strip()
        or None,
        opener_library=prev_lib if isinstance(prev_lib, dict) else None,
    )
    resumed["state"] = _resume_state_from_failed_job(failed_job, now)
    resumed["resumed_from_job_id"] = failed_job.get("job_id")
    resumed["resumed_from_session_id"] = _session_key(failed_job)
    session_id = str(resumed.get("run_id") or resumed["job_id"])
    stamp_workflow_job(resumed, workflow, session_id)
    return resumed


def _apply_queue_result(s: Dict[str, Any], res: Dict[str, Any], *, prefix: str) -> None:
    """Update workflow row from a queue_workflow_job result."""
    if res.get("pending"):
        s["pending_run"] = True
    elif res.get("result") == "queued" and res.get("job_id"):
        s["pending_run"] = False
        if res.get("session_id"):
            s["last_session_id"] = res["session_id"]
    s["last_result"] = f"{prefix}{res['result']}" + (
        f" {res['job_id']}" if res.get("job_id") else ""
    )


def run_now(
    schedule_id: str,
    *,
    load: Optional[Callable[[], List[Dict[str, Any]]]] = None,
    save: Optional[Callable[[List[Dict[str, Any]]], None]] = None,
    recent_jobs: Optional[Callable[[], List[Dict[str, Any]]]] = None,
    put_job: Optional[Callable[[Dict[str, Any]], None]] = None,
    reachable: Optional[Callable[[str], bool]] = None,
    now: Optional[float] = None,
) -> Dict[str, Any]:
    """Run a saved workflow immediately (portal Run now)."""
    load = load or load_all
    save = save or save_all
    schedules = load()
    for s in schedules:
        if s.get("id") != schedule_id:
            continue
        st = _storage() if (recent_jobs is None or put_job is None) else None
        recent_jobs = recent_jobs or (lambda: st.list_recent_jobs(limit=40))
        put_job = put_job or st.put_job
        if reachable is None:
            try:
                from device_push import device_is_reachable as reachable  # type: ignore
            except ImportError:  # pragma: no cover
                try:
                    from backend.device_push import device_is_reachable as reachable  # type: ignore
                except ImportError:
                    reachable = lambda _d: True  # noqa: E731
        res = queue_workflow_job(
            s, put_job=put_job, recent_jobs=recent_jobs, reachable=reachable
        )
        key = _now_local(now).strftime("%Y-%m-%d %H:%M")
        s["last_fired_key"] = key
        s["last_fired_at"] = int(time.time() if now is None else now)
        _apply_queue_result(s, res, prefix="run now: ")
        if s.get("run_mode") == RUN_MODE_ONCE and res.get("result") == "queued":
            s["enabled"] = False
        save(schedules)
        return res
    raise ScheduleError("workflow not found")


def resume_failed(
    workflow_id: str,
    *,
    load: Optional[Callable[[], List[Dict[str, Any]]]] = None,
    save: Optional[Callable[[List[Dict[str, Any]]], None]] = None,
    recent_jobs: Optional[Callable[[], List[Dict[str, Any]]]] = None,
    put_job: Optional[Callable[[Dict[str, Any]], None]] = None,
    reachable: Optional[Callable[[str], bool]] = None,
) -> Dict[str, Any]:
    """Resume the failed app in the latest workflow session."""
    load = load or load_all
    save = save or save_all
    schedules = load()
    for s in schedules:
        if s.get("id") != workflow_id:
            continue
        st = _storage() if (recent_jobs is None or put_job is None) else None
        recent_jobs = recent_jobs or (lambda: st.list_recent_jobs(limit=80))
        put_job = put_job or st.put_job
        if reachable is None:
            try:
                from device_push import device_is_reachable as reachable  # type: ignore
            except ImportError:  # pragma: no cover
                try:
                    from backend.device_push import device_is_reachable as reachable  # type: ignore
                except ImportError:
                    reachable = lambda _d: True  # noqa: E731
        did = str(s.get("device_id") or "")
        active = run_active(did, recent_jobs())
        if active:
            res = {
                "id": s.get("id"),
                "result": f"queued: waiting for active run to finish ({active})",
                "pending": True,
                "active_job_id": active,
            }
            _apply_queue_result(s, res, prefix="resume: ")
            save(schedules)
            return res
        if not reachable(did):
            res = {
                "id": s.get("id"),
                "result": "skipped: phone offline",
                "skipped": True,
            }
            _apply_queue_result(s, res, prefix="resume: ")
            save(schedules)
            return res
        jobs = recent_jobs()
        sid = latest_session_id(s, jobs)
        if not sid:
            raise ScheduleError("workflow has no session to resume")
        children = session_jobs(sid, jobs)
        failed_job = next(
            (
                j
                for j in reversed(children)
                if str(j.get("status") or "").lower()
                in ("failed", "stopped", "cancelled")
            ),
            None,
        )
        if not failed_job:
            raise ScheduleError("latest workflow session is not resumable")
        resumed = _build_resume_job(s, failed_job)
        put_job(resumed)
        res = {
            "id": s.get("id"),
            "result": "queued",
            "job_id": resumed["job_id"],
            "session_id": resumed["workflow_session_id"],
            "workflow_name": resumed.get("workflow_name"),
            "resumed_from_job_id": failed_job.get("job_id"),
        }
        _apply_queue_result(s, res, prefix="resume: ")
        save(schedules)
        return res
    raise ScheduleError("workflow not found")


# ---- firing (StepWorker tick) ---------------------------------------------


def fire_due(
    now: Optional[float] = None,
    *,
    load: Callable[[], List[Dict[str, Any]]] = load_all,
    save: Callable[[List[Dict[str, Any]]], None] = save_all,
    recent_jobs: Optional[Callable[[], List[Dict[str, Any]]]] = None,
    put_job: Optional[Callable[[Dict[str, Any]], None]] = None,
    reachable: Optional[Callable[[str], bool]] = None,
) -> List[Dict[str, Any]]:
    """Queue jobs for due schedules and drain pending Run now requests."""
    try:
        schedules = load()
    except Exception as e:
        logger.warning("schedules load failed: %s", e)
        return []
    has_due = any(due_slot(s, now) for s in schedules)
    has_pending = any(s.get("pending_run") for s in schedules)
    if not has_due and not has_pending:
        return []
    st = _storage() if (recent_jobs is None or put_job is None) else None
    recent_jobs = recent_jobs or (lambda: st.list_recent_jobs(limit=40))
    put_job = put_job or st.put_job
    if reachable is None:
        try:
            from device_push import device_is_reachable as reachable  # type: ignore
        except ImportError:  # pragma: no cover
            try:
                from backend.device_push import device_is_reachable as reachable  # type: ignore
            except ImportError:
                reachable = lambda _d: True  # noqa: E731
    results: List[Dict[str, Any]] = []
    changed = False
    for s in schedules:
        s.update(migrate_schedule(s))
        slot = due_slot(s, now)
        if not slot:
            continue
        key = slot_key(slot)
        s["last_fired_key"] = key
        s["last_fired_at"] = int(time.time() if now is None else now)
        changed = True
        try:
            res = queue_workflow_job(
                s, put_job=put_job, recent_jobs=recent_jobs, reachable=reachable
            )
        except Exception as e:
            res = {"id": s.get("id"), "result": f"error: {e}"}
            logger.warning("schedule fire failed: %s", e)
        res["slot"] = key
        if s.get("run_mode") == RUN_MODE_ONCE and res.get("result") == "queued":
            s["enabled"] = False
        _apply_queue_result(s, res, prefix=f"{key}: ")
        logger.info(
            "dating workflow fire id=%s slot=%s result=%s job=%s",
            s.get("id"),
            key,
            res["result"],
            res.get("job_id"),
        )
        results.append(res)

    # Drain Run now / schedule fires that waited for an active device run
    for s in schedules:
        if not s.get("pending_run"):
            continue
        did = str(s.get("device_id") or "")
        if run_active(did, recent_jobs()):
            continue
        changed = True
        try:
            res = queue_workflow_job(
                s,
                put_job=put_job,
                recent_jobs=recent_jobs,
                reachable=reachable,
                defer_if_active=False,
            )
        except Exception as e:
            res = {"id": s.get("id"), "result": f"error: {e}"}
            logger.warning("pending workflow fire failed: %s", e)
        if res.get("result") == "queued":
            s["pending_run"] = False
            if res.get("session_id"):
                s["last_session_id"] = res["session_id"]
            if s.get("run_mode") == RUN_MODE_ONCE:
                s["enabled"] = False
        elif res.get("skipped") and "offline" in str(res.get("result") or ""):
            # Keep pending so we retry when the phone is back
            pass
        else:
            # Active again or no apps: clear pending to avoid a stuck flag
            if res.get("skipped") and "already active" in str(res.get("result") or ""):
                s["pending_run"] = True
            else:
                s["pending_run"] = False
        s["last_fired_at"] = int(time.time() if now is None else now)
        s["last_result"] = f"pending: {res['result']}" + (
            f" {res['job_id']}" if res.get("job_id") else ""
        )
        res["from_pending"] = True
        logger.info(
            "dating workflow pending id=%s result=%s job=%s",
            s.get("id"),
            res["result"],
            res.get("job_id"),
        )
        results.append(res)

    if changed:
        try:
            save(schedules)
        except Exception as e:  # pragma: no cover
            logger.warning("schedules save failed: %s", e)
    return results
