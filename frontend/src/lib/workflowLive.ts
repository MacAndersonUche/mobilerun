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

const CACHE_KEY = 'mobilerun_workflows_cache_v1';

export function isWorkflowRunning(live?: WorkflowLive | null): boolean {
  return String(live?.status || '').toLowerCase() === 'running';
}

export function workflowLiveLabel(
  live?: WorkflowLive | null,
  fallbackLast?: string | null
): string {
  if (!live) return fallbackLast || '';
  const st = String(live.status || '').toLowerCase();
  if (st === 'running') {
    const app = live.current_app_label || live.current_app || 'app';
    const step =
      live.step_total && live.step_index
        ? ` (step ${live.step_index} of ${live.step_total})`
        : '';
    const p = live.progress || {};
    const bits: string[] = [];
    if (p.swipes) bits.push(`${p.swipes} swipes`);
    if (p.messages_sent) bits.push(`${p.messages_sent} messages sent`);
    if (p.failed) bits.push(`${p.failed} failed`);
    const prog = bits.length ? ` · ${bits.join(', ')}` : '';
    return `Running · ${app}${step}${prog}`;
  }
  if (live.pending_run) {
    return 'Queued · waiting for the active run to finish';
  }
  if (st === 'completed' || st === 'failed') {
    const parts = (live.apps || []).map((a) => {
      const label = a.label || a.app || 'app';
      const reason = a.reason ? `: ${a.reason}` : '';
      return `${label} ${a.status || ''}${reason}`.trim();
    });
    if (parts.length) return `${st === 'failed' ? 'Failed' : 'Completed'} · ${parts.join('; ')}`;
    return st === 'failed' ? 'Failed' : 'Completed';
  }
  return fallbackLast || '';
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
