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
  stopped_reason?: string;
  soft_limit?: string;
  missing?: string[];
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

const SOFT_LIMIT_LABELS: Record<string, string> = {
  message_limit: 'message limit reached',
  daily_limit: 'daily limit reached',
  out_of_likes: 'out of likes',
  allowance_exhausted: 'allowance exhausted',
  swipes_exhausted: 'out of likes',
};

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
  // Em/en dashes → commas (card copy must stay dash-free)
  s = s.replace(/[—–]/g, ',').replace(/\s-\s/g, ', ');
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

/** Soft limit note from reason / stopped_reason (read-time friendly). */
export function extractSoftLimitNote(
  reason?: string | null,
  stopped?: string | null
): string | null {
  const key = String(stopped || '').toLowerCase().trim();
  if (key && SOFT_LIMIT_LABELS[key]) return SOFT_LIMIT_LABELS[key];
  const s = stripJobResultNoise(reason).toLowerCase();
  if (!s) return null;
  if (s.includes('message limit') || s.includes('switched to likes')) {
    return 'message limit reached';
  }
  if (s.includes('daily limit')) return 'daily limit reached';
  if (
    s.includes('out of likes') ||
    s.includes('like limits encourage') ||
    s.includes('get more likes')
  ) {
    return 'out of likes';
  }
  if (s.includes('allowance exhausted')) return 'allowance exhausted';
  return null;
}

function progressCount(p?: WorkflowLiveProgress | null): number {
  if (!p) return 0;
  return (
    Math.max(0, Number(p.messages_sent || 0) || 0) ||
    Math.max(0, Number(p.swipes || 0) || 0)
  );
}

function parseMsgRatio(reason: string): string | null {
  const m = reason.match(/\b(\d+)\s*\/\s*(\d+)\s+messages?\b/i);
  if (m) return `${m[1]}/${m[2]}`;
  const sent = reason.match(/\bsent\s+(\d+)\s*\/\s*(\d+)\b/i);
  if (sent) return `${sent[1]}/${sent[2]}`;
  return null;
}

function parseLikeCount(
  reason: string,
  progress?: WorkflowLiveProgress | null
): number | null {
  if (progress && progress.swipes != null && Number(progress.swipes) >= 0) {
    // Prefer structured progress when present (including 0 after a limit).
    if (
      Number(progress.swipes) > 0 ||
      /likes|daily limit|out of likes|message limit/i.test(reason)
    ) {
      return Number(progress.swipes);
    }
  }
  const finder = reason.match(/\b(\d+)\s*\/\s*\d+\s+finder\s+likes\b/i);
  if (finder) return Number(finder[1]);
  const slash = reason.match(/\b(\d+)\s*\/\s*\d+\s+likes\b/i);
  if (slash) return Number(slash[1]);
  // Bare ``N likes`` — never the denominator of ``0/20 likes``.
  const likes = reason.match(/(?<![/\d])\b(\d+)\s+likes\b/i);
  if (likes) return Number(likes[1]);
  return null;
}

function parseLikeRatio(reason: string): string | null {
  const m =
    reason.match(/\b(\d+)\s*\/\s*(\d+)\s+finder\s+likes\b/i) ||
    reason.match(/\b(\d+)\s*\/\s*(\d+)\s+likes\b/i);
  return m ? `${m[1]}/${m[2]}` : null;
}

/**
 * One short per-app line for workflow cards.
 * Soft limits show as done with counts + reason, e.g.
 * "Hily 0/5 messages, 12 likes, message limit reached".
 */
export function formatAppStatusLine(
  app: WorkflowLiveApp,
  opts?: { target?: number | null; likesTarget?: number | null }
): string {
  const label = (app.label || app.app || 'app').trim() || 'app';
  let st = String(app.status || '').toLowerCase();
  const reason = stripJobResultNoise(app.reason);
  const soft =
    extractSoftLimitNote(reason, app.stopped_reason) ||
    extractSoftLimitNote(app.soft_limit || '', '') ||
    null;
  // Soft-limit ends are done, even if a past job was stored as failed.
  if (soft && (st === 'failed' || st === 'stopped' || st === 'completed')) {
    st = 'completed';
  }

  let msgs = Math.max(0, Number(app.progress?.messages_sent || 0) || 0);
  const sentBits = reason.match(/\bsent\s+(\d+)(?:\s*\/\s*(\d+))?/i);
  if (sentBits) msgs = Math.max(msgs, Number(sentBits[1]));
  const likes = parseLikeCount(reason, app.progress);
  const likeRatio = parseLikeRatio(reason);
  const wantsMessages =
    msgs > 0 ||
    soft === 'message limit reached' ||
    soft === 'allowance exhausted' ||
    /\bmessages?\b/i.test(reason) ||
    Boolean(sentBits);
  // Prefer message/finished ratios from the job reason over inventing
  // msgs/scheduleTarget (item.count can be a daily cap, not the run total).
  // Do not treat a likes-only "0/4 likes" ratio as messages.
  const finishedMsgRatio =
    /\b(?:finished|sent|done|completed)\s+\d+\s*\/\s*\d+/i.test(reason) ||
    /\bmessages?\b/i.test(reason)
      ? extractCountRatio(reason)
      : null;
  const msgRatio =
    parseMsgRatio(reason) ||
    (sentBits && sentBits[2] ? `${sentBits[1]}/${sentBits[2]}` : null) ||
    finishedMsgRatio ||
    (opts?.target != null && opts.target > 0 && wantsMessages
      ? `${msgs}/${opts.target}`
      : null);

  if (st === 'failed' || st === 'stopped' || st === 'cancelled') {
    if (reason && /\bmessages?\b|\blikes?\b/i.test(reason)) {
      return `${label} ${reason}`;
    }
    const bits: string[] = [];
    if (msgRatio) bits.push(`${msgRatio} messages`);
    else if (msgs > 0 && opts?.target) bits.push(`${msgs}/${opts.target} messages`);
    else if (msgs > 0) bits.push(`${msgs} messages`);
    if (likeRatio) bits.push(`${likeRatio} likes`);
    else if (likes != null && likes > 0) bits.push(`${likes} likes`);
    if (reason) bits.push(reason);
    if (bits.length) return `${label} ${bits.join(', ')}`;
    return `${label} ${st}`;
  }
  if (st === 'pending' || st === 'queued') return `${label} waiting`;
  if (st === 'running') {
    let ratio = extractCountRatio(reason);
    const done = progressCount(app.progress);
    const target = opts?.target != null && opts.target > 0 ? opts.target : null;
    if (!ratio && target != null && (done > 0 || st === 'running')) {
      ratio = `${done}/${target}`;
    }
    return ratio ? `${label} running ${ratio}` : `${label} running`;
  }
  if (st === 'completed') {
    const rich =
      Boolean(soft) ||
      (likes != null && likes > 0) ||
      Boolean(likeRatio) ||
      /\bmessages?\b|finder\s+likes|switched to likes/i.test(reason);
    if (rich) {
      const bits: string[] = [];
      if (msgRatio) bits.push(`${msgRatio} messages`);
      else if (msgs > 0 && opts?.target) bits.push(`${msgs}/${opts.target} messages`);
      else if (msgs > 0) bits.push(`${msgs} messages`);
      // Prefer N/M likes (including 0/20) over a bare count / schedule cap.
      if (likeRatio) bits.push(`${likeRatio} likes`);
      else if (likes != null && (likes > 0 || soft)) bits.push(`${likes} likes`);
      if (soft) bits.push(soft);
      if (bits.length) return `${label} ${bits.join(', ')}`;
    }
    let ratio = extractCountRatio(reason) || msgRatio;
    if (!ratio && opts?.target != null && opts.target > 0) {
      const alone = reason.match(/\b(?:sent|swiped|finished|done)\s+(\d+)\b/i);
      if (alone) ratio = `${alone[1]}/${opts.target}`;
      else if (progressCount(app.progress) > 0) {
        ratio = `${progressCount(app.progress)}/${opts.target}`;
      } else if (msgs > 0) {
        ratio = `${msgs}/${opts.target}`;
      }
    }
    return ratio ? `${label} ${ratio} done` : `${label} done`;
  }
  if (st) {
    const ratio = extractCountRatio(reason);
    return ratio ? `${label} ${st} ${ratio}` : `${label} ${st}`;
  }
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
    // Soft-limit fails (out of likes / daily limit) still show Completed.
    const anyHardFail = (live.apps || []).some((a) => {
      const ast = String(a.status || '').toLowerCase();
      if (ast !== 'failed') return false;
      return !extractSoftLimitNote(a.reason, a.stopped_reason || a.soft_limit);
    });
    const overall = st === 'failed' && anyHardFail ? 'Failed' : 'Completed';
    return { overall, lines };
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
