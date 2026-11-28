/** Live status helpers for dating workflows (status layer only). */

export type WorkflowLiveProgress = {
  swipes?: number;
  messages_sent?: number;
  failed?: number;
};

export type WorkflowLiveApp = {
  app?: string;
  label?: string;
  status?: string;
  reason?: string;
  progress?: WorkflowLiveProgress;
  job_id?: string | null;
};

export type WorkflowLive = {
  session_id?: string | null;
  status?: string;
  current_app?: string | null;
  current_app_label?: string | null;
  step_index?: number;
  step_total?: number;
  progress?: WorkflowLiveProgress;
  apps?: WorkflowLiveApp[];
  job_id?: string | null;
  pending_run?: boolean;
};

/** Structured card status: overall state + short per-app lines. */
export type WorkflowStatusView = {
  overall: string;
  lines: string[];
};

const CACHE_KEY = 'mobilerun_workflows_cache_v1';

/** Strip latency, daily-cap, and internal planner/runner ids from job text. */
export function stripJobResultNoise(raw?: string | null): string {
  if (!raw) return '';
  let s = String(raw);
  // p50/p95 latency tails (with or without middle-dot / dash separators)
  s = s.replace(
    /\s*[·•|,;:-]?\s*p50\s*=\s*[\d.]+\s*ms(?:\s+p95\s*=\s*[\d.]+\s*ms)?/gi,
    ''
  );
  s = s.replace(/\s*[·•|,;:-]?\s*p95\s*=\s*[\d.]+\s*ms/gi, '');
  // daily cap notes
  s = s.replace(/\s*\(\s*daily\s+cap\s+\d+\s*\)/gi, '');
  // Internal snake_case runner / planner ids in brackets
  s = s.replace(/\s*\([a-z][a-z0-9]*(?:_[a-z0-9]+)+\)/gi, '');
  // Collapse leftover separators and whitespace
  s = s.replace(/\s*[·•]\s*/g, ' ');
  s = s.replace(/\s{2,}/g, ' ').trim();
  // Trailing punctuation from stripped tails
  s = s.replace(/[\s:;,.]+$/g, '').trim();
  return s;
}

/** Pull a done/target ratio like 10/10 from messy reason text. */
export function extractCountRatio(raw?: string | null): string | null {
  const s = stripJobResultNoise(raw);
  if (!s) return null;
  const m =
    s.match(
      /\b(?:finished|sent|swiped|done|completed|likes?)\s+(\d+)\s*\/\s*(\d+)\b/i
    ) || s.match(/\b(\d+)\s*\/\s*(\d+)\b/);
  if (!m) return null;
  return `${m[1]}/${m[2]}`;
}

function progressCount(p?: WorkflowLiveProgress | null): number {
  if (!p) return 0;
  return Math.max(0, Number(p.messages_sent || 0) || 0) ||
    Math.max(0, Number(p.swipes || 0) || 0);
}

/**
 * One short per-app line for workflow cards.
 * Examples: "Facebook 10/10 done", "Yubo running 4/10", "Badoo failed".
 */
export function formatAppStatusLine(
  app: WorkflowLiveApp,
  opts?: { target?: number | null }
): string {
  const label = (app.label || app.app || 'app').trim() || 'app';
  const st = String(app.status || '').toLowerCase();
  const reason = stripJobResultNoise(app.reason);
  let ratio = extractCountRatio(reason);
  const done = progressCount(app.progress);
  const target = opts?.target != null && opts.target > 0 ? opts.target : null;
  if (!ratio && target != null && (done > 0 || st === 'running' || st === 'completed')) {
    ratio = `${done || (st === 'completed' ? target : 0)}/${target}`;
  } else if (!ratio && st === 'completed') {
    const alone = reason.match(/\b(?:sent|swiped|finished|done)\s+(\d+)\b/i);
    if (alone) ratio = target ? `${alone[1]}/${target}` : null;
  }

  if (st === 'failed') return `${label} failed`;
  if (st === 'pending' || st === 'queued') return `${label} waiting`;
  if (st === 'running') {
    return ratio ? `${label} running ${ratio}` : `${label} running`;
  }
  if (st === 'completed') {
    return ratio ? `${label} ${ratio} done` : `${label} done`;
  }
  if (st) return ratio ? `${label} ${st} ${ratio}` : `${label} ${st}`;
  return label;
}

export function formatWorkflowStatus(
  live?: WorkflowLive | null,
  fallbackLast?: string | null,
  targets?: Record<string, number>
): WorkflowStatusView {
  if (!live) {
    const cleaned = stripJobResultNoise(fallbackLast);
    return cleaned ? { overall: cleaned, lines: [] } : { overall: '', lines: [] };
  }
  const st = String(live.status || '').toLowerCase();
  if (live.pending_run) {
    return {
      overall: 'Queued: waiting for the active run to finish',
      lines: [],
    };
  }
  if (st === 'running') {
    const app = live.current_app_label || live.current_app || 'app';
    const step =
      live.step_total && live.step_index
        ? ` (step ${live.step_index} of ${live.step_total})`
        : '';
    const lines = (live.apps || []).map((a) =>
      formatAppStatusLine(a, {
        target: a.app && targets ? targets[a.app] : null,
      })
    );
    return {
      overall: `Running: ${app}${step}`,
      lines,
    };
  }
  if (st === 'completed' || st === 'failed') {
    const lines = (live.apps || []).map((a) =>
      formatAppStatusLine(a, {
        target: a.app && targets ? targets[a.app] : null,
      })
    );
    return {
      overall: st === 'failed' ? 'Failed' : 'Completed',
      lines,
    };
  }
  const cleaned = stripJobResultNoise(fallbackLast);
  return cleaned ? { overall: cleaned, lines: [] } : { overall: '', lines: [] };
}

export function isWorkflowRunning(live?: WorkflowLive | null): boolean {
  return String(live?.status || '').toLowerCase() === 'running';
}

/** Single-string summary (tests / callers that still want one line). */
export function workflowLiveLabel(
  live?: WorkflowLive | null,
  fallbackLast?: string | null,
  targets?: Record<string, number>
): string {
  const view = formatWorkflowStatus(live, fallbackLast, targets);
  if (!view.overall && !view.lines.length) return '';
  if (!view.lines.length) return view.overall;
  return `${view.overall}: ${view.lines.join('; ')}`;
}

export function progressLine(p?: WorkflowLiveProgress | null): string {
  if (!p) return '';
  const bits: string[] = [];
  if (p.swipes) bits.push(`${p.swipes} swipes`);
  if (p.messages_sent) bits.push(`${p.messages_sent} messages sent`);
  if (p.failed) bits.push(`${p.failed} failed`);
  return bits.join(', ');
}

/** Keep a local cache so a flaky workflows GET never blanks the saved list. */
export function readWorkflowsCache<T>(): T[] {
  try {
    const raw = localStorage.getItem(CACHE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? (parsed as T[]) : [];
  } catch {
    return [];
  }
}

export function writeWorkflowsCache(list: unknown[]): void {
  try {
    localStorage.setItem(CACHE_KEY, JSON.stringify(list || []));
  } catch {
    /* quota / private mode */
  }
}

/** Normalize list API payloads; never treat a failed fetch as an empty list. */
export function workflowsFromPayload(data: unknown): unknown[] | null {
  if (!data || typeof data !== 'object') return null;
  const d = data as { workflows?: unknown; schedules?: unknown };
  if (Array.isArray(d.workflows)) return d.workflows;
  if (Array.isArray(d.schedules)) return d.schedules;
  return null;
}
