#!/usr/bin/env python3
"""READ-ONLY audit: dating openers used by Free Apps / Best Apps workflow jobs.

Loads Mac's saved dating_openers from DynamoDB settings and scans workflow
jobs for the last N days. Classifies each sent message as from his saved
templates or a fallback (file defaults / MESSAGE_BANK / guard / other).

Strictly read-only AWS APIs: GetItem, Query, Scan, FilterLogEvents.
Never prints secrets or match/profile names.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

try:
    from zoneinfo import ZoneInfo

    LONDON = ZoneInfo("Europe/London")
except Exception:  # pragma: no cover
    LONDON = timezone.utc

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OPENERS_PATH = REPO_ROOT / "config" / "dating_openers.json"

SETTINGS_TABLE = os.environ.get("SETTINGS_TABLE", "mobilerun-settings")
JOBS_TABLE = os.environ.get("JOBS_TABLE", "mobilerun-jobs")
AWS_REGION = os.environ.get("AWS_REGION") or os.environ.get(
    "AWS_DEFAULT_REGION", "eu-west-2"
)

WORKFLOW_NAMES = {"free apps", "best apps"}
SCHED_KEY = "user:_scheduler:dating_schedules"

# Per-app hardcoded MESSAGE_BANK / BANK (must match fixed runners).
APP_MESSAGE_BANKS: Dict[str, Tuple[str, ...]] = {
    "com.hily.app": (
        "hey how are you",
        "hi miss",
        "hello miss",
        "good morning",
    ),
    "co.hinge.app": (
        "hey how are you",
        "hi miss",
        "hello miss",
        "good morning",
        "good evening beautiful",
    ),
    "co.yellw.yellowapp": (
        "hey how are you",
        "hi miss",
        "hello miss",
        "good morning",
        "good evening beautiful",
    ),
    "com.facebook.katana": (
        "hey how are you",
        "hi miss",
        "hello miss",
        "good morning",
        "hi miss you look beautiful",
        "good evening beautiful",
    ),
    "com.taggedapp": (
        "hey how are you",
        "hi miss",
        "hello miss",
        "good morning",
        "good evening beautiful",
    ),
    "enterprises.dating.boo": (
        "hey how are you",
        "hi miss",
        "hello miss",
        "good morning",
    ),
    "com.badoo.mobile": (
        "hey how are you",
        "hi miss",
        "hello miss",
        "good morning",
        "good evening beautiful",
    ),
}

APP_LABELS = {
    "com.hily.app": "Hily",
    "co.hinge.app": "Hinge",
    "co.yellw.yellowapp": "Yubo",
    "com.facebook.katana": "Facebook",
    "com.taggedapp": "Tagged",
    "enterprises.dating.boo": "Boo",
    "com.badoo.mobile": "Badoo",
    "com.bumble.app": "Bumble",
}

CAUSE_SAVED = "saved_template"
CAUSE_NO_LIB_DEFAULTS = "no_opener_library_defaults"
CAUSE_MESSAGE_BANK = "message_bank"
CAUSE_GUARD_DEFAULT = "guard_allowed_default"
CAUSE_OTHER = "other"

_TYPE_RE = re.compile(
    r"(?:^|\b)(?:type|typed|typing)\b.*?['\"]([^'\"]{2,160})['\"]",
    re.I,
)
_TYPE_RE2 = re.compile(
    r"(?:type|typed)\s+(?:text\s+)?[=:]?\s*['\"]?([^'\"\n|]{2,160})",
    re.I,
)


def norm_text(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def load_default_texts(path: Optional[Path] = None) -> Set[str]:
    p = path or DEFAULT_OPENERS_PATH
    if not p.exists():
        return set()
    data = json.loads(p.read_text(encoding="utf-8"))
    out: Set[str] = set()
    for tmpl in data.get("templates") or []:
        if isinstance(tmpl, dict) and tmpl.get("text"):
            out.add(norm_text(str(tmpl["text"])))
    return out


def saved_texts_from_library(data: Optional[Dict[str, Any]]) -> Set[str]:
    if not isinstance(data, dict):
        return set()
    out: Set[str] = set()
    for tmpl in data.get("templates") or []:
        if not isinstance(tmpl, dict):
            continue
        if tmpl.get("enabled", True) is False:
            continue
        text = str(tmpl.get("text") or "").strip()
        if text:
            out.add(norm_text(text))
    return out


def job_has_opener_library(job: Dict[str, Any]) -> bool:
    """True when the job/state carried a non-empty opener_library blob."""
    for blob in (
        job.get("opener_library"),
        (job.get("state") or {}).get("opener_library"),
    ):
        if isinstance(blob, dict) and (blob.get("templates") or []):
            return True
    return False


def classify_send(
    text: str,
    *,
    saved: Set[str],
    defaults: Set[str],
    app: str,
    has_opener_library: bool,
    source: str = "",
    planner: str = "",
) -> Tuple[bool, str]:
    """Return (in_saved_20, cause).

    Causes for non-saved sends:
      no_opener_library_defaults — job lacked opener_library; text is a file default
      message_bank — matches per-app hardcoded MESSAGE_BANK
      guard_allowed_default — default line allowed (LLM/nav typed; guard or source)
      other — everything else
    """
    n = norm_text(text)
    if not n:
        return False, CAUSE_OTHER
    if n in saved:
        return True, CAUSE_SAVED

    bank = {norm_text(x) for x in APP_MESSAGE_BANKS.get(app, ())}
    src = f"{source} {planner}".lower()

    if not has_opener_library and n in defaults:
        return False, CAUSE_NO_LIB_DEFAULTS
    if n in bank and n not in defaults:
        return False, CAUSE_MESSAGE_BANK
    if n in defaults and (
        "llm" in src
        or "guard" in src
        or "vision" in src
        or source.lower() in ("job_bank_or_user", "")
    ):
        # Default file line sent while a library may have been present, or
        # guard/LLM path. Prefer message_bank only when not a file default.
        if not has_opener_library:
            return False, CAUSE_NO_LIB_DEFAULTS
        return False, CAUSE_GUARD_DEFAULT
    if n in defaults:
        if not has_opener_library:
            return False, CAUSE_NO_LIB_DEFAULTS
        return False, CAUSE_GUARD_DEFAULT
    if n in bank:
        return False, CAUSE_MESSAGE_BANK
    return False, CAUSE_OTHER


def _walk_sticky_texts(obj: Any, out: List[str], *, depth: int = 0) -> None:
    if depth > 8 or obj is None:
        return
    if isinstance(obj, dict):
        # Sticky opener store used by fixed runners
        t = obj.get("text")
        if (
            isinstance(t, str)
            and t.strip()
            and (
                "awaiting_sent" in obj
                or "typed" in obj
                or "done" in obj
                or "template_id" in obj
                or "bucket" in obj
            )
        ):
            out.append(t.strip())
        pending = obj.get("awaiting_sent")
        if isinstance(pending, str) and pending.strip():
            out.append(pending.strip())
        composed = obj.get("last_composed_text")
        if isinstance(composed, str) and composed.strip():
            out.append(composed.strip())
        for v in obj.values():
            _walk_sticky_texts(v, out, depth=depth + 1)
    elif isinstance(obj, list):
        for v in obj:
            _walk_sticky_texts(v, out, depth=depth + 1)


def _texts_from_history(history: Sequence[Any]) -> List[str]:
    found: List[str] = []
    for raw in history or []:
        line = str(raw or "")
        for rx in (_TYPE_RE, _TYPE_RE2):
            m = rx.search(line)
            if m:
                frag = m.group(1).strip().rstrip(" .")
                if len(frag) >= 2 and "planner" not in frag.lower():
                    found.append(frag)
    return found


def extract_sends_from_job(job: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Best-effort list of sent opener texts from a stored dating job."""
    st = job.get("state") if isinstance(job.get("state"), dict) else {}
    app = str(
        job.get("dating_app") or st.get("current_app") or job.get("package") or ""
    )
    source = str(
        st.get("last_composed_source") or job.get("last_composed_source") or ""
    )
    planner = str(
        st.get("planner") or job.get("planner") or st.get("last_planner") or ""
    )
    # Prefer planner from last history / result
    hist = st.get("history") if isinstance(st.get("history"), list) else []
    if not planner:
        for h in reversed(hist[-12:]):
            hs = str(h)
            m = re.search(r"\(([a-z][a-z0-9_]{8,})\)\s*$", hs)
            if m:
                planner = m.group(1)
                break

    texts: List[str] = []
    if st.get("last_composed_text"):
        texts.append(str(st["last_composed_text"]).strip())
    _walk_sticky_texts(st, texts)
    texts.extend(_texts_from_history(hist))

    # Dedupe preserving order (normalized)
    seen: Set[str] = set()
    sends: List[Dict[str, Any]] = []
    created = int(job.get("created_at") or job.get("updated_at") or 0)
    for t in texts:
        n = norm_text(t)
        if len(n) < 2 or n in seen:
            continue
        # Skip obvious non-message UI strings
        if n in ("back", "send", "like", "continue", "done", "fail"):
            continue
        seen.add(n)
        sends.append(
            {
                "app": app,
                "text": t.strip(),
                "source": source,
                "planner": planner,
                "job_id": str(job.get("job_id") or ""),
                "workflow_name": str(job.get("workflow_name") or ""),
                "created_at": created,
                "has_opener_library": job_has_opener_library(job),
            }
        )
    return sends


def uk_time_str(ts: int) -> str:
    if not ts:
        return ""
    dt = datetime.fromtimestamp(int(ts), tz=timezone.utc).astimezone(LONDON)
    return dt.strftime("%Y-%m-%d %H:%M %Z")


def summarize(
    rows: List[Dict[str, Any]],
) -> Tuple[Dict[str, Dict[str, Any]], List[str]]:
    """Per-app totals + markdown table lines."""
    by_app: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        app = r["app"] or "unknown"
        slot = by_app.setdefault(
            app,
            {
                "label": APP_LABELS.get(app, app),
                "total": 0,
                "saved": 0,
                "fallback": 0,
                "causes": Counter(),
            },
        )
        slot["total"] += 1
        if r.get("in_saved"):
            slot["saved"] += 1
        else:
            slot["fallback"] += 1
            slot["causes"][r.get("cause") or CAUSE_OTHER] += 1

    lines = [
        "| App | Total sends | From saved 20 | Fallback | Cause breakdown |",
        "| --- | ---: | ---: | ---: | --- |",
    ]
    for app, slot in sorted(by_app.items(), key=lambda kv: kv[1]["label"]):
        causes = ", ".join(f"{k}={v}" for k, v in sorted(slot["causes"].items())) or "—"
        lines.append(
            f"| {slot['label']} | {slot['total']} | {slot['saved']} | "
            f"{slot['fallback']} | {causes} |"
        )
    if not by_app:
        lines.append("| (none) | 0 | 0 | 0 | — |")
    return by_app, lines


# ---- AWS (read-only) -----------------------------------------------------


def _dynamo():
    import boto3

    return boto3.resource("dynamodb", region_name=AWS_REGION)


def _from_dynamo(obj: Any) -> Any:
    from decimal import Decimal

    if isinstance(obj, list):
        return [_from_dynamo(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _from_dynamo(v) for k, v in obj.items()}
    if isinstance(obj, Decimal):
        if obj % 1 == 0:
            return int(obj)
        return float(obj)
    return obj


def scan_settings_openers(
    table_name: str = SETTINGS_TABLE,
) -> List[Tuple[str, Dict[str, Any]]]:
    """Return (user_id, dating_openers data) for every user:*:dating_openers key."""
    table = _dynamo().Table(table_name)
    out: List[Tuple[str, Dict[str, Any]]] = []
    scan_kw: Dict[str, Any] = {
        "ProjectionExpression": "#k, #d, user_id, #n",
        "ExpressionAttributeNames": {"#k": "key", "#d": "data", "#n": "name"},
    }
    while True:
        resp = table.scan(**scan_kw)
        for item in resp.get("Items") or []:
            item = _from_dynamo(item)
            key = str(item.get("key") or "")
            if not key.startswith("user:") or not key.endswith(":dating_openers"):
                continue
            data = item.get("data")
            if not isinstance(data, dict):
                continue
            uid = str(item.get("user_id") or "")
            if not uid:
                # key = user:{uid}:dating_openers
                parts = key.split(":")
                if len(parts) >= 3:
                    uid = parts[1]
            out.append((uid, data))
        lek = resp.get("LastEvaluatedKey")
        if not lek:
            break
        scan_kw["ExclusiveStartKey"] = lek
    return out


def load_scheduler_workflows(
    table_name: str = SETTINGS_TABLE,
) -> List[Dict[str, Any]]:
    table = _dynamo().Table(table_name)
    resp = table.get_item(Key={"key": SCHED_KEY})
    item = _from_dynamo(resp.get("Item") or {})
    data = item.get("data") if isinstance(item, dict) else None
    if not isinstance(data, dict):
        return []
    rows = data.get("schedules") or data.get("workflows") or []
    return [r for r in rows if isinstance(r, dict)]


def pick_mac_openers(
    openers: List[Tuple[str, Dict[str, Any]]],
    workflows: List[Dict[str, Any]],
) -> Tuple[str, Dict[str, Any]]:
    """Prefer the owner of Free/Best Apps workflows; else largest template set."""
    owners: Set[str] = set()
    for wf in workflows:
        name = str(wf.get("name") or "").strip().lower()
        if name in WORKFLOW_NAMES and wf.get("owner"):
            owners.add(str(wf["owner"]).lower())
    for uid, data in openers:
        if uid.lower() in owners:
            return uid, data
    if not openers:
        return "", {}
    openers_sorted = sorted(
        openers,
        key=lambda p: len(saved_texts_from_library(p[1])),
        reverse=True,
    )
    return openers_sorted[0]


def iter_recent_jobs(
    since_ts: int,
    *,
    table_name: str = JOBS_TABLE,
    limit_per_status: int = 200,
) -> List[Dict[str, Any]]:
    table = _dynamo().Table(table_name)
    out: List[Dict[str, Any]] = []
    for status in ("completed", "failed", "stopped", "running", "paused"):
        kwargs: Dict[str, Any] = {
            "IndexName": "status-index",
            "KeyConditionExpression": "#s = :st",
            "ExpressionAttributeNames": {"#s": "status"},
            "ExpressionAttributeValues": {":st": status},
            "ScanIndexForward": False,
            "Limit": limit_per_status,
        }
        while True:
            resp = table.query(**kwargs)
            for item in resp.get("Items") or []:
                job = _from_dynamo(item)
                created = int(job.get("created_at") or job.get("updated_at") or 0)
                if created and created < since_ts:
                    continue
                out.append(job)
            lek = resp.get("LastEvaluatedKey")
            if not lek or len(resp.get("Items") or []) == 0:
                break
            # Stop paging a status once we are clearly older than window
            oldest = (
                min(
                    int(j.get("created_at") or j.get("updated_at") or 0)
                    for j in (_from_dynamo(x) for x in (resp.get("Items") or []))
                )
                if resp.get("Items")
                else 0
            )
            if oldest and oldest < since_ts:
                break
            kwargs["ExclusiveStartKey"] = lek
    return out


def is_target_workflow_job(job: Dict[str, Any]) -> bool:
    name = str(job.get("workflow_name") or "").strip().lower()
    if name in WORKFLOW_NAMES:
        return True
    # Fallback: dating_run with free/best apps packages in session
    if not job.get("dating_run"):
        return False
    # Some older rows may only have workflow_id; still include Free/Best by name
    return False


def optional_cloudwatch_hints(
    since_ts: int,
    *,
    limit_groups: int = 8,
) -> List[str]:
    """Optional FilterLogEvents for opener/source lines (read-only)."""
    try:
        import boto3

        logs = boto3.client("logs", region_name=AWS_REGION)
    except Exception:
        return []
    hints: List[str] = []
    try:
        groups = logs.describe_log_groups(logGroupNamePrefix="/aws/lambda/", limit=50)
    except Exception:
        return []
    names = [
        g["logGroupName"]
        for g in groups.get("logGroups") or []
        if "obilerun" in g.get("logGroupName", "").lower()
        or "HttpFunction" in g.get("logGroupName", "")
        or "StepWorker" in g.get("logGroupName", "")
    ][:limit_groups]
    start_ms = int(since_ts * 1000)
    for gname in names:
        try:
            resp = logs.filter_log_events(
                logGroupName=gname,
                startTime=start_ms,
                filterPattern='"last_composed" ? opener_library ? "hi miss"',
                limit=50,
            )
            for ev in resp.get("events") or []:
                msg = str(ev.get("message") or "")
                # Redact emails / long tokens
                msg = re.sub(
                    r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", "[email]", msg, flags=re.I
                )
                msg = re.sub(r"(AKIA|ASIA)[A-Z0-9]{16}", "[key]", msg)
                if msg.strip():
                    hints.append(f"{gname}: {msg.strip()[:240]}")
        except Exception:
            continue
    return hints[:40]


def run_audit(days: int = 7) -> Dict[str, Any]:
    now = int(datetime.now(tz=timezone.utc).timestamp())
    since = now - int(days) * 86400
    defaults = load_default_texts()

    openers = scan_settings_openers()
    workflows = load_scheduler_workflows()
    uid, lib = pick_mac_openers(openers, workflows)
    saved = saved_texts_from_library(lib)
    saved_list = sorted(saved)

    jobs = [j for j in iter_recent_jobs(since) if is_target_workflow_job(j)]
    rows: List[Dict[str, Any]] = []
    for job in jobs:
        for send in extract_sends_from_job(job):
            in_saved, cause = classify_send(
                send["text"],
                saved=saved,
                defaults=defaults,
                app=send["app"],
                has_opener_library=bool(send.get("has_opener_library")),
                source=str(send.get("source") or ""),
                planner=str(send.get("planner") or ""),
            )
            rows.append(
                {
                    "app": send["app"],
                    "app_label": APP_LABELS.get(send["app"], send["app"]),
                    "uk_time": uk_time_str(int(send.get("created_at") or 0)),
                    "text": send["text"],
                    "source": send.get("source") or "",
                    "planner": send.get("planner") or "",
                    "in_saved": in_saved,
                    "cause": cause if not in_saved else CAUSE_SAVED,
                    "job_id": send.get("job_id") or "",
                    "workflow_name": send.get("workflow_name") or "",
                    "has_opener_library": bool(send.get("has_opener_library")),
                }
            )

    by_app, md_lines = summarize(rows)
    jobs_with_lib = sum(1 for j in jobs if job_has_opener_library(j))
    root = (
        "Workflow/dating_run jobs do not attach user dating_openers; "
        f"{len(jobs) - jobs_with_lib}/{len(jobs)} scanned jobs had no opener_library, "
        "so runners used config/dating_openers.json defaults (and MESSAGE_BANK)."
        if jobs
        else "No Free Apps / Best Apps jobs found in the lookback window."
    )

    cw_hints: List[str] = []
    if os.environ.get("OPENER_AUDIT_LOGS", "").lower() in ("1", "true", "yes"):
        cw_hints = optional_cloudwatch_hints(since)

    return {
        "user_id": uid,
        "saved_count": len(saved),
        "saved_texts": saved_list,
        "days": days,
        "jobs_scanned": len(jobs),
        "jobs_with_opener_library": jobs_with_lib,
        "sends": rows,
        "by_app": {
            k: {
                "label": v["label"],
                "total": v["total"],
                "saved": v["saved"],
                "fallback": v["fallback"],
                "causes": dict(v["causes"]),
            }
            for k, v in by_app.items()
        },
        "markdown_table": md_lines,
        "root_cause": root,
        "cloudwatch_hints": cw_hints,
    }


def write_outputs(result: Dict[str, Any], out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / "opener_audit.csv"
    fields = [
        "app_label",
        "app",
        "uk_time",
        "text",
        "source",
        "planner",
        "in_saved",
        "cause",
        "workflow_name",
        "job_id",
        "has_opener_library",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for row in result.get("sends") or []:
            w.writerow(row)

    summary_path = out_dir / "opener_audit_summary.md"
    lines = [
        f"# Opener audit (last {result.get('days')} days)",
        "",
        f"Saved templates loaded: **{result.get('saved_count')}** "
        f"(user key present: `{'yes' if result.get('user_id') else 'no'}`).",
        "",
        f"Workflow jobs scanned: **{result.get('jobs_scanned')}** "
        f"(with opener_library: **{result.get('jobs_with_opener_library')}**).",
        "",
        "## Per-app",
        "",
    ]
    lines.extend(list(result.get("markdown_table") or []))
    lines.extend(
        [
            "",
            "## Root cause",
            "",
            str(result.get("root_cause") or ""),
            "",
            "## Saved template texts (normalized)",
            "",
        ]
    )
    for t in result.get("saved_texts") or []:
        lines.append(f"- {t}")
    if not result.get("saved_texts"):
        lines.append("- (none found)")
    if result.get("cloudwatch_hints"):
        lines.extend(["", "## CloudWatch hints (redacted)", ""])
        for h in result["cloudwatch_hints"]:
            lines.append(f"- {h}")
    summary_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    gh = os.environ.get("GITHUB_STEP_SUMMARY")
    if gh:
        Path(gh).write_text(summary_path.read_text(encoding="utf-8"), encoding="utf-8")

    return csv_path


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--days", type=int, default=7)
    p.add_argument(
        "--out-dir",
        type=Path,
        default=Path(os.environ.get("OPENER_AUDIT_OUT", "opener-audit-out")),
    )
    p.add_argument(
        "--dry-fixture",
        type=Path,
        default=None,
        help="Skip AWS; classify a JSON fixture of {saved, defaults, sends}",
    )
    args = p.parse_args(list(argv) if argv is not None else None)

    if args.dry_fixture:
        data = json.loads(args.dry_fixture.read_text(encoding="utf-8"))
        saved = {norm_text(x) for x in data.get("saved") or []}
        defaults = {
            norm_text(x) for x in data.get("defaults") or []
        } or load_default_texts()
        rows = []
        for s in data.get("sends") or []:
            in_saved, cause = classify_send(
                s["text"],
                saved=saved,
                defaults=defaults,
                app=s.get("app") or "",
                has_opener_library=bool(s.get("has_opener_library")),
                source=s.get("source") or "",
                planner=s.get("planner") or "",
            )
            rows.append(
                {
                    "app": s.get("app") or "",
                    "app_label": APP_LABELS.get(s.get("app") or "", s.get("app") or ""),
                    "uk_time": s.get("uk_time") or "",
                    "text": s["text"],
                    "source": s.get("source") or "",
                    "planner": s.get("planner") or "",
                    "in_saved": in_saved,
                    "cause": cause if not in_saved else CAUSE_SAVED,
                    "job_id": s.get("job_id") or "",
                    "workflow_name": s.get("workflow_name") or "",
                    "has_opener_library": bool(s.get("has_opener_library")),
                }
            )
        _, md = summarize(rows)
        result = {
            "user_id": "fixture",
            "saved_count": len(saved),
            "saved_texts": sorted(saved),
            "days": args.days,
            "jobs_scanned": 0,
            "jobs_with_opener_library": 0,
            "sends": rows,
            "markdown_table": md,
            "root_cause": "fixture run",
            "cloudwatch_hints": [],
        }
        path = write_outputs(result, args.out_dir)
        print(f"wrote {path}")
        return 0

    result = run_audit(days=max(1, int(args.days)))
    path = write_outputs(result, args.out_dir)
    print(f"wrote {path} ({len(result.get('sends') or [])} sends)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
