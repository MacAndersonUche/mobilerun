"""Dating run workflows / schedules (r44 + workflows): per-app and combo runs.

A workflow fires the same per-app job chain as Run-page Start
(``dating_run.build_job``): apps run one after another, never in parallel.

Shape (stored in the Settings table under ``user:_scheduler:dating_schedules``)::

    {"id", "name", "enabled", "kind": "app"|"combo",
     "items": [{"app": "<package>", "runs": 1, "count": 5}, ...],
     "run_mode": "schedule"|"once",
     # schedule (repeat):
     "time": "HH:MM", "days": [0..6] (Mon=0; [] = every day),
     # once (single run at a London datetime):
     "run_at": "YYYY-MM-DDTHH:MM" (Europe/London wall time),
     "dry_run": bool, "device_id", "owner",
     "last_fired_key", "last_fired_at", "last_result"}

Existing scheduled jobs keep working: missing ``run_mode`` means
``schedule``. Times are Europe/London. The StepWorker's 1-minute
EventBridge tick calls ``fire_due``. A slot fires at most once, only
within ``FIRE_WINDOW_S`` of its time, and is skipped when a run is
already active on the device or the phone is offline.
"""

from __future__ import annotations

import logging
import re
import secrets
import time
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional, Tuple

try:
    from dating_run import (
        DEFAULT_LIKES,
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
    if mode not in (RUN_MODE_SCHEDULE, RUN_MODE_ONCE):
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
            count = int(it.get("count") or 5)
        except (TypeError, ValueError):
            raise ScheduleError("runs and count must be numbers")
        runs = max(1, min(MAX_RUNS_PER_APP, runs))
        count = max(1, min(MAX_COUNT, count))
        if pkg == "com.facebook.katana":
            count = min(count, 50)
        item = {"app": pkg, "runs": runs, "count": count}
        mode = str(it.get("mode") or "").strip().lower()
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
        if pkg in FIXED_APP_MODES:
            # r50: Boo / Breeze / Taimi / Pure / 3Fun modes (+ Max likes)
            modes_ok = FIXED_APP_MODES[pkg]
            item["mode"] = mode if mode in modes_ok else modes_ok[0]
            if item["mode"] in LIKE_CAP_MODES.get(pkg, ()):
                try:
                    likes = int(it.get("likes") or DEFAULT_LIKES)
                except (TypeError, ValueError):
                    raise ScheduleError("max likes must be a number")
                item["likes"] = max(1, min(MAX_LIKES, likes))
        items.append(item)
    if not items:
        raise ScheduleError("pick at least one app")

    run_mode = (
        str(raw.get("run_mode", base.get("run_mode") or RUN_MODE_SCHEDULE))
        .strip()
        .lower()
    )
    if run_mode not in (RUN_MODE_SCHEDULE, RUN_MODE_ONCE):
        raise ScheduleError("run_mode must be schedule or once")

    t = str(raw.get("time", base.get("time")) or "").strip()
    days_in = raw.get("days", base.get("days"))
    if days_in is None:
        days_in = []
    run_at_raw = raw.get("run_at", base.get("run_at"))
    run_at_dt: Optional[datetime] = None

    if run_mode == RUN_MODE_ONCE:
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
    """Next London slot not yet fired (None when disabled)."""
    s = migrate_schedule(s)
    if not s.get("enabled"):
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
        counts[pkg] = int(it.get("count") or 5)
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


def with_next(s: Dict[str, Any], now: Optional[float] = None) -> Dict[str, Any]:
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
    return out


def queue_workflow_job(
    s: Dict[str, Any],
    *,
    put_job: Callable[[Dict[str, Any]], None],
    recent_jobs: Callable[[], List[Dict[str, Any]]],
    reachable: Callable[[str], bool],
) -> Dict[str, Any]:
    """Queue the dating job chain for a workflow. Returns result dict."""
    did = str(s.get("device_id") or "")
    res: Dict[str, Any] = {"id": s.get("id")}
    active = run_active(did, recent_jobs())
    if active:
        res["result"] = f"skipped: run already active ({active})"
        return res
    if not reachable(did):
        res["result"] = "skipped: phone offline"
        return res
    queue, counts = build_queue(s)
    if not queue:
        res["result"] = "skipped: no runnable apps"
        return res
    job = build_job(
        device_id=did,
        queue=queue,
        count=None,
        dry_run=False,
        counts=counts,
        modes=build_modes(s),
        like_caps=build_like_caps(s),
    )
    job["schedule_id"] = s.get("id")
    job["workflow_id"] = s.get("id")
    put_job(job)
    res["result"] = "queued"
    res["job_id"] = job["job_id"]
    return res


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
        s["last_result"] = f"run now: {res['result']}" + (
            f" {res['job_id']}" if res.get("job_id") else ""
        )
        if s.get("run_mode") == RUN_MODE_ONCE and res.get("result") == "queued":
            s["enabled"] = False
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
    """Queue jobs for due schedules. Returns [{id, result, job_id?}]."""
    try:
        schedules = load()
    except Exception as e:
        logger.warning("schedules load failed: %s", e)
        return []
    if not any(due_slot(s, now) for s in schedules):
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
        s["last_result"] = f"{key}: {res['result']}" + (
            f" {res['job_id']}" if res.get("job_id") else ""
        )
        logger.info(
            "dating workflow fire id=%s slot=%s result=%s job=%s",
            s.get("id"),
            key,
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
