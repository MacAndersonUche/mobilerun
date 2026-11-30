"""Job wall scales with dating_run wall_s (target count), not a fixed 900s."""

from __future__ import annotations

import time

from backend.cloud_agent import (
    TASK_TIMEOUT_S,
    job_task_wall_s,
    job_task_wall_timeout_error,
)
from backend.dating_run import build_job


def test_job_task_wall_defaults_to_task_timeout():
    assert job_task_wall_s({}) == TASK_TIMEOUT_S
    assert job_task_wall_s(None) == TASK_TIMEOUT_S
    assert job_task_wall_s({"wall_s": 0}) == TASK_TIMEOUT_S
    assert job_task_wall_s({"wall_s": "bad"}) == TASK_TIMEOUT_S


def test_job_task_wall_scales_with_wall_s_capped_at_1h():
    assert job_task_wall_s({"wall_s": 1500}) == 1500
    # Yubo n=20 → dating_run sets 180+120*20 = 2580
    assert job_task_wall_s({"wall_s": 2580}) == 2580
    assert job_task_wall_s({"wall_s": 99999}) == 3600
    # Smaller than default → keep TASK_TIMEOUT_S
    assert job_task_wall_s({"wall_s": 600}) == TASK_TIMEOUT_S


def test_yubo_and_facebook_dating_jobs_carry_scaled_wall_for_n20():
    yubo = build_job(
        device_id="phone1",
        queue=["co.yellw.yellowapp"],
        count=20,
        dry_run=False,
    )
    assert int(yubo["wall_s"]) == min(3600, 180 + 120 * 20)
    assert job_task_wall_s(yubo) == int(yubo["wall_s"])

    fb = build_job(
        device_id="phone1",
        queue=["com.facebook.katana"],
        count=20,
        dry_run=False,
    )
    assert int(fb["wall_s"]) == min(3600, 180 + 90 * 20)
    assert job_task_wall_s(fb) == int(fb["wall_s"])


def test_timeout_error_uses_scaled_wall_not_fixed_900():
    now = int(time.time())
    # Past default 900s but under wall_s=2580 → still running
    under = {
        "started_at": now - 1200,
        "wall_s": 2580,
    }
    assert job_task_wall_timeout_error(under, now=now) is None

    # Past wall_s → error cites the scaled wall
    over = {
        "started_at": now - 2700,
        "wall_s": 2580,
    }
    err = job_task_wall_timeout_error(over, now=now)
    assert err == "Task timed out after 2580s"

    # No wall_s → classic 900s
    classic = {"started_at": now - (TASK_TIMEOUT_S + 1)}
    assert job_task_wall_timeout_error(classic, now=now) == (
        f"Task timed out after {TASK_TIMEOUT_S}s"
    )
