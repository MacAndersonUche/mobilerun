/** Dating run workflows (r44 schedules + named workflows) → /api/dating/workflows. */
import {
  DEFAULT_LIKES,
  LIKES_MAX,
  RUNNABLE_APPS,
  type RunMode,
  clampRunCount,
  hasLikeCap,
  hasRunMode,
  isComingSoonApp,
  runModeFor,
} from './datingRun.ts';
import type { WorkflowLive } from './workflowLive.ts';

export type ScheduleItem = {
  app: string;
  runs: number;
  count: number;
  mode?: RunMode;
  likes?: number; // r46: Hily max likes for the item's mode
};

export type WorkflowRunMode = 'schedule' | 'once' | 'manual';

export type DatingSchedule = {
  id?: string;
  name?: string;
  enabled: boolean;
  kind?: 'app' | 'combo';
  items: ScheduleItem[];
  run_mode?: WorkflowRunMode;
  time: string; // HH:MM London (schedule)
  days: number[]; // Mon=0 … Sun=6; [] = every day
  run_at?: string | null; // YYYY-MM-DDTHH:MM London (once)
  dry_run: boolean;
  device_id?: string;
  next_run?: string | null;
  next_run_label?: string | null;
  last_result?: string | null;
  last_session_id?: string | null;
  pending_run?: boolean;
  steps?: string[];
  steps_label?: string | null;
  /** Live / final status for the latest workflow session */
  live?: WorkflowLive | null;
};

/** @deprecated use DatingSchedule / workflow naming in UI */
export type DatingWorkflow = DatingSchedule;

export const DAY_LABELS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
export const MAX_RUNS_PER_APP = 10;

export function clampRuns(n: unknown): number {
  const v = Math.floor(Number(n));
  if (!Number.isFinite(v) || v < 1) return 1;
  return Math.min(MAX_RUNS_PER_APP, v);
}

export function daysLabel(days: number[]): string {
  if (!days || days.length === 0 || days.length === 7) return 'Every day';
  return [...days].sort().map((d) => DAY_LABELS[d]).join(', ');
}

export function validTime(t: string): boolean {
  return /^([01]?\d|2[0-3]):[0-5]\d$/.test((t || '').trim());
}

export function validRunAt(v: string): boolean {
  return /^\d{4}-\d{2}-\d{2}[T ]([01]?\d|2[0-3]):[0-5]\d/.test((v || '').trim());
}

/** Normalize datetime-local value to YYYY-MM-DDTHH:MM for the API. */
export function normalizeRunAt(v: string): string {
  const s = (v || '').trim().replace(' ', 'T');
  const m = s.match(/^(\d{4}-\d{2}-\d{2})T([01]?\d|2[0-3]):([0-5]\d)/);
  if (!m) return s;
  return `${m[1]}T${m[2].padStart(2, '0')}:${m[3]}`;
}

/** Body for create/update: working runnable apps only, runs/count clamped. */
export function scheduleBody(s: DatingSchedule) {
  const items = s.items
    .filter((i) => RUNNABLE_APPS.includes(i.app) && !isComingSoonApp(i.app))
    .map((i) => {
      const mode = hasRunMode(i.app)
        ? runModeFor(i.app, { [i.app]: i.mode || '' })
        : undefined;
      return {
        app: i.app,
        runs: clampRuns(i.runs),
        count: clampRunCount(i.app, i.count, mode),
        ...(mode ? { mode } : {}),
        ...(hasLikeCap(i.app, mode)
          ? {
              likes: Math.max(
                1,
                Math.min(LIKES_MAX, Math.floor(Number(i.likes) || DEFAULT_LIKES))
              ),
            }
          : {}),
      };
    });
  const runMode: WorkflowRunMode =
    s.run_mode === 'once'
      ? 'once'
      : s.run_mode === 'manual'
        ? 'manual'
        : 'schedule';
  const body: Record<string, unknown> = {
    name: s.name || undefined,
    enabled: s.enabled,
    items,
    run_mode: runMode,
    // Portal no longer offers dry-run — clear any saved dry_run=true.
    dry_run: false,
    device_id: s.device_id || undefined,
  };
  if (runMode === 'manual') {
    body.time = s.time?.trim() || '20:00';
    body.days = [];
  } else if (runMode === 'once') {
    body.run_at = s.run_at ? normalizeRunAt(s.run_at) : undefined;
    body.time = s.time?.trim() || undefined;
    body.days = [];
  } else {
    body.time = s.time.trim();
    body.days = s.days.length === 7 ? [] : [...s.days].sort();
  }
  return body;
}

/** Alias used by workflows UI. */
export const workflowBody = scheduleBody;

export function scheduleSummary(s: DatingSchedule, name: (pkg: string) => string): string {
  const parts = s.items.map(
    (i) =>
      `${name(i.app)}${i.mode ? ` ${i.mode}` : ''} ${i.runs > 1 ? `×${i.runs} ` : ''}(${i.count}/run${i.likes ? `, ${i.likes} likes` : ''})`
  );
  const when =
    s.run_mode === 'manual'
      ? 'not scheduled'
      : s.run_mode === 'once'
        ? s.run_at
          ? `Once ${normalizeRunAt(s.run_at)}`
          : 'Once'
        : `${s.time} ${daysLabel(s.days)}`;
  return `${parts.join(' → ')} · ${when}${s.dry_run ? ' · dry run' : ''}`;
}

/** Next line under a workflow card (no dashes). */
export function workflowNextLabel(s: DatingSchedule): string {
  if (s.run_mode === 'manual') return 'not scheduled';
  if (!s.enabled) return 'paused';
  return s.next_run_label || 'none';
}

export function workflowStepsLabel(
  s: DatingSchedule,
  name: (pkg: string) => string
): string {
  if (s.steps_label) return s.steps_label;
  return s.items
    .map((i) => {
      let bit = name(i.app);
      if (i.mode) bit = `${bit} ${i.mode}`;
      if (i.runs > 1) bit = `${bit} x${i.runs}`;
      return bit;
    })
    .join(' then ');
}
