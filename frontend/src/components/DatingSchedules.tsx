/** Dating workflows: multi-select apps, save as Run once or Schedule. */
import { useEffect, useRef, useState } from 'react';
import axios from 'axios';
import {
  CalendarClock,
  Pause,
  Pencil,
  Play,
  Plus,
  Trash2,
} from 'lucide-react';
import { getBackendUrl } from '../config';
import {
  RUNNABLE_APPS,
  parseCountInput,
  hasRunMode,
  parseRunCount,
  runCountFor,
  runCountHint,
  hasLikeCap,
  runModeFor,
  runModesOf,
  parseLikeCap,
  likeCapHint,
  DEFAULT_LIKES,
  isComingSoonApp,
  booMessagesLikesError,
  hilyMessagesLikesError,
  zeroMessagesWrongModeError,
  BOO_PKG,
  HILY_PKG,
} from '../lib/datingRun';
import {
  DAY_LABELS,
  DatingSchedule,
  MAX_RUNS_PER_APP,
  normalizeRunAt,
  scheduleBody,
  validRunAt,
  validTime,
  workflowNextLabel,
  workflowStepsLabel,
} from '../lib/datingSchedule';
import {
  formatWorkflowStatus,
  isWorkflowRunning,
  readWorkflowsCache,
  stripJobResultNoise,
  workflowsFromPayload,
  writeWorkflowsCache,
} from '../lib/workflowLive';

type Props = {
  authHeaders: () => Record<string, string>;
  deviceId: string;
  runCounts: Record<string, number>;
  appName: (pkg: string) => string;
  /** When true, show page-level heading (Workflows page). */
  pageMode?: boolean;
};

type SaveChoice = 'run' | 'schedule' | null;

const blankSelection = (): DatingSchedule => ({
  enabled: true,
  items: [],
  run_mode: 'schedule',
  time: '20:00',
  days: [],
  dry_run: false,
  device_id: '',
});

export default function DatingSchedules(props: Props) {
  const { authHeaders, appName, pageMode } = props;
  const [list, setList] = useState<DatingSchedule[]>(() =>
    readWorkflowsCache<DatingSchedule>()
  );
  const [selection, setSelection] = useState<DatingSchedule>(blankSelection());
  const [edit, setEdit] = useState<DatingSchedule | null>(null);
  const [saveOpen, setSaveOpen] = useState(false);
  const [saveChoice, setSaveChoice] = useState<SaveChoice>(null);
  const [workflowName, setWorkflowName] = useState('');
  const [runWhen, setRunWhen] = useState<'now' | 'later'>('now');
  const [runAt, setRunAt] = useState('');
  const [err, setErr] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const listRef = useRef(list);
  listRef.current = list;

  const url = `${getBackendUrl()}/api/dating/workflows`;

  const applyList = (workflows: DatingSchedule[]) => {
    // Never filter by device: saved workflows always list, even when Devices
    // is flaky or deviceId is empty.
    setList(workflows);
    writeWorkflowsCache(workflows);
    setLoadError(null);
  };

  const load = async (opts?: { quiet?: boolean }) => {
    try {
      const r = await axios.get(url, { headers: authHeaders() });
      const parsed = workflowsFromPayload(r.data);
      if (parsed === null) {
        // Bad payload: keep cache, surface error
        if (!opts?.quiet) {
          setLoadError('Could not read workflows. Showing last saved list.');
        }
        return listRef.current;
      }
      const workflows = parsed as DatingSchedule[];
      applyList(workflows);
      for (const s of workflows) {
        if (!s.id || !s.dry_run) continue;
        try {
          await axios.put(
            `${url}/${s.id}`,
            scheduleBody({ ...s, dry_run: false }),
            { headers: authHeaders() }
          );
        } catch {
          /* ignore one-off migrate failures */
        }
      }
      if (workflows.some((s) => s.dry_run)) {
        const again = await axios.get(url, { headers: authHeaders() });
        const againParsed = workflowsFromPayload(again.data);
        if (againParsed) applyList(againParsed as DatingSchedule[]);
      }
      return workflows;
    } catch {
      // Failed fetch must NOT blank the list. Keep cache / previous rows.
      if (!opts?.quiet) {
        setLoadError(
          listRef.current.length
            ? 'Could not refresh workflows. Showing last saved list.'
            : 'Could not load workflows. Retry in a moment.'
        );
      }
      return listRef.current;
    }
  };
  useEffect(() => {
    load();
  }, []);

  // Poll while any workflow session is running or pending
  useEffect(() => {
    const needsPoll = list.some(
      (s) => isWorkflowRunning(s.live) || s.pending_run || s.live?.pending_run
    );
    if (!needsPoll) return;
    const t = setInterval(() => {
      load({ quiet: true });
    }, 2500);
    return () => clearInterval(t);
  }, [list]);

  const call = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setErr(null);
    setNotice(null);
    try {
      await fn();
      await load();
      return true;
    } catch (e) {
      setErr(
        axios.isAxiosError(e)
          ? String(e.response?.data?.detail || e.message)
          : 'Could not save workflow'
      );
      return false;
    } finally {
      setBusy(false);
    }
  };

  const runNow = async (s: DatingSchedule) => {
    if (!s.id) return;
    setBusy(true);
    setErr(null);
    setNotice(null);
    try {
      const r = await axios.post(
        `${url}/${s.id}/run`,
        {},
        { headers: authHeaders() }
      );
      const status = String(r.data?.status || r.data?.result || '');
      if (r.data?.pending || /waiting for active run/i.test(status)) {
        setNotice(
          `Run now queued. Waiting for the active run (${r.data?.active_job_id || 'on this phone'}) to finish.`
        );
      } else if (r.data?.skipped || /^skipped:/i.test(status)) {
        setNotice(
          status.startsWith('skipped:')
            ? `Run now skipped: ${status.replace(/^skipped:\s*/i, '')}`
            : `Run now skipped: ${status || 'a run is already active'}`
        );
      } else if (status === 'queued' || r.data?.job_id) {
        setNotice('Run now started.');
      } else if (status) {
        setNotice(`Run now: ${status}`);
      }
      await load();
    } catch (e) {
      setErr(
        axios.isAxiosError(e)
          ? String(e.response?.data?.detail || e.message)
          : 'Could not run workflow'
      );
    } finally {
      setBusy(false);
    }
  };

  const resumeFailed = async (s: DatingSchedule) => {
    if (!s.id) return;
    setBusy(true);
    setErr(null);
    setNotice(null);
    try {
      const r = await axios.post(
        `${url}/${s.id}/resume`,
        {},
        { headers: authHeaders() }
      );
      const status = String(r.data?.status || r.data?.result || '');
      if (r.data?.pending || /waiting for active run/i.test(status)) {
        setNotice(
          `Resume queued. Waiting for the active run (${r.data?.active_job_id || 'on this phone'}) to finish.`
        );
      } else if (r.data?.skipped || /^skipped:/i.test(status)) {
        setNotice(
          status.startsWith('skipped:')
            ? `Resume skipped: ${status.replace(/^skipped:\s*/i, '')}`
            : `Resume skipped: ${status || 'resume could not start'}`
        );
      } else if (status === 'queued' || r.data?.job_id) {
        setNotice('Resume started.');
      } else if (status) {
        setNotice(`Resume: ${status}`);
      }
      await load();
    } catch (e) {
      setErr(
        axios.isAxiosError(e)
          ? String(e.response?.data?.detail || e.message)
          : 'Could not resume workflow'
      );
    } finally {
      setBusy(false);
    }
  };

  const validateItems = (src: DatingSchedule) => {
    const errs: string[] = [];
    const items = src.items.map((i) => {
      const name = appName(i.app);
      const rr = parseCountInput(
        drafts[`${i.app}:runs`] ?? String(i.runs),
        MAX_RUNS_PER_APP,
        `${name} runs`
      );
      const mode = runModeFor(i.app, { [i.app]: i.mode || '' });
      const countRaw = drafts[`${i.app}:count`] ?? String(i.count);
      const rc = parseRunCount(i.app, countRaw, `${name} per run`, mode);
      if (!rr.ok) errs.push(rr.error);
      if (!rc.ok) {
        // Explicit Auto like / Likes only + 0: point to message + like mode.
        if (
          (i.app === BOO_PKG || i.app === HILY_PKG) &&
          mode === 'likes' &&
          String(countRaw).trim() === '0'
        ) {
          errs.push(zeroMessagesWrongModeError(i.app, name));
        } else {
          errs.push(rc.error);
        }
      }
      let likes = i.likes;
      if (hasLikeCap(i.app, mode)) {
        const rl = parseLikeCap(
          drafts[`${i.app}:likes`] ?? String(i.likes ?? DEFAULT_LIKES)
        );
        if (!rl.ok) errs.push(`${name} ${rl.error}`);
        else likes = rl.n;
      }
      if (mode === 'message_likes' && rc.ok) {
        if (i.app === BOO_PKG) {
          const cross = booMessagesLikesError(rc.n, likes ?? DEFAULT_LIKES);
          if (cross) errs.push(cross);
        } else if (i.app === HILY_PKG) {
          const cross = hilyMessagesLikesError(rc.n, likes ?? DEFAULT_LIKES);
          if (cross) errs.push(cross);
        }
      }
      return {
        ...i,
        runs: rr.ok ? rr.n : i.runs,
        count: rc.ok ? rc.n : i.count,
        likes,
      };
    });
    return { errs, items };
  };

  const openSaveAs = () => {
    setErr(null);
    if (!selection.items.length) {
      setErr('Pick at least one dating app');
      return;
    }
    const { errs } = validateItems(selection);
    if (errs.length) {
      setErr(errs.join(' · '));
      return;
    }
    setWorkflowName(selection.name || '');
    setSaveChoice(null);
    setRunWhen('now');
    setRunAt('');
    setSaveOpen(true);
  };

  const startEdit = (s: DatingSchedule) => {
    setDrafts({});
    setErr(null);
    setSaveOpen(false);
    setEdit({
      ...s,
      run_mode:
        s.run_mode === 'once'
          ? 'once'
          : s.run_mode === 'manual'
            ? 'manual'
            : 'schedule',
      days: s.days || [],
      time: s.time || '20:00',
    });
  };

  const cancelPanels = () => {
    setEdit(null);
    setSaveOpen(false);
    setSaveChoice(null);
    setErr(null);
  };

  const resolveDeviceId = (src: DatingSchedule) =>
    src.device_id ||
    props.deviceId ||
    listRef.current.find((s) => s.device_id)?.device_id ||
    '';

  const persistWorkflow = async (src: DatingSchedule, thenRun: boolean) => {
    const { errs, items } = validateItems(src);
    if (errs.length) {
      setErr(errs.join(' · '));
      return false;
    }
    if (!items.length) {
      setErr('Pick at least one dating app');
      return false;
    }
    const device_id = resolveDeviceId(src);
    if (!device_id) {
      setErr('Pick your phone first');
      return false;
    }
    const runMode =
      src.run_mode === 'once'
        ? 'once'
        : src.run_mode === 'manual'
          ? 'manual'
          : 'schedule';
    if (runMode === 'schedule' && !validTime(src.time)) {
      setErr('Time must be HH:MM');
      return false;
    }
    if (runMode === 'once' && src.run_at && !validRunAt(src.run_at)) {
      setErr('Pick a valid date and time');
      return false;
    }
    const body = scheduleBody({
      ...src,
      items,
      name: (src.name || workflowName || '').trim() || undefined,
      device_id,
      run_mode: runMode,
      run_at:
        runMode === 'once'
          ? src.run_at
            ? normalizeRunAt(src.run_at)
            : undefined
          : undefined,
    });
    const ok = await call(async () => {
      let id = src.id;
      if (id) {
        await axios.put(`${url}/${id}`, body, { headers: authHeaders() });
      } else {
        const created = await axios.post(url, body, { headers: authHeaders() });
        id =
          created.data.workflow?.id ||
          created.data.schedule?.id ||
          undefined;
      }
      if (thenRun && id) {
        await axios.post(`${url}/${id}/run`, {}, { headers: authHeaders() });
      }
    });
    if (ok) {
      setSelection(blankSelection());
      setDrafts({});
      cancelPanels();
    }
    return ok;
  };

  const saveFromSaveAs = async () => {
    const runMode =
      saveChoice === 'run'
        ? 'once'
        : saveChoice === 'schedule'
          ? 'schedule'
          : 'manual';
    const next: DatingSchedule = {
      ...selection,
      name: workflowName.trim(),
      run_mode: runMode,
      device_id: resolveDeviceId(selection),
      enabled: true,
    };
    if (runMode === 'once') {
      if (runWhen === 'later') {
        if (!validRunAt(runAt)) {
          setErr('Pick a date and time');
          return;
        }
        next.run_at = normalizeRunAt(runAt);
      } else {
        next.run_at = undefined;
      }
    }
    await persistWorkflow(next, runMode === 'once' && runWhen === 'now');
  };

  const saveEdit = async () => {
    if (!edit) return;
    await persistWorkflow(
      {
        ...edit,
        device_id: edit.device_id || props.deviceId,
      },
      false
    );
  };

  const toggleItem = (pkg: string, target: DatingSchedule, setTarget: (s: DatingSchedule) => void) => {
    if (isComingSoonApp(pkg)) return;
    const has = target.items.some((i) => i.app === pkg);
    if (has) {
      setTarget({
        ...target,
        items: target.items.filter((i) => i.app !== pkg),
      });
      return;
    }
    // Re-adding Boo / Hily defaults to message_likes with Max likes (0 messages ok).
    const mode = hasRunMode(pkg) ? runModeFor(pkg, {}) : undefined;
    const next: (typeof target.items)[number] = {
      app: pkg,
      runs: 1,
      count: runCountFor(pkg, props.runCounts, mode),
    };
    if (mode) next.mode = mode;
    if (hasLikeCap(pkg, mode)) next.likes = DEFAULT_LIKES;
    setTarget({
      ...target,
      items: [...target.items, next],
    });
  };

  const setDraft = (pkg: string, key: 'runs' | 'count' | 'likes', v: string) =>
    setDrafts((prev) => ({ ...prev, [`${pkg}:${key}`]: v }));

  const setWorking = (next: DatingSchedule) => {
    if (edit) setEdit(next);
    else setSelection(next);
  };

  const renderAppPicker = (src: DatingSchedule) => (
    <div className="space-y-1">
      <div className="text-xs text-mute">
        Dating apps. Pick one or several. Runs is how many times the app runs;
        per run is swipes or messages each time.
      </div>
      {RUNNABLE_APPS.filter((pkg) => !isComingSoonApp(pkg)).map((pkg) => {
        const it = src.items.find((i) => i.app === pkg);
        return (
          <div key={pkg} className="flex flex-wrap items-center gap-2">
            <label className="flex w-40 items-center gap-2 text-white">
              <input
                type="checkbox"
                checked={!!it}
                onChange={() => toggleItem(pkg, src, setWorking)}
                data-testid={`workflow-app-${pkg}`}
              />
              {appName(pkg)}
            </label>
            {it && (
              <>
                <label className="flex items-center gap-1 text-xs text-mute">
                  Runs
                  <input
                    type="text"
                    inputMode="numeric"
                    value={drafts[`${pkg}:runs`] ?? String(it.runs)}
                    onChange={(e) => setDraft(pkg, 'runs', e.target.value)}
                    className="mr-input w-16 text-sm"
                    title={`Max ${MAX_RUNS_PER_APP} runs`}
                    data-testid={`workflow-runs-${pkg}`}
                  />
                </label>
                <label className="flex items-center gap-1 text-xs text-mute">
                  Per run
                  <input
                    type="text"
                    inputMode="numeric"
                    value={drafts[`${pkg}:count`] ?? String(it.count)}
                    onChange={(e) => setDraft(pkg, 'count', e.target.value)}
                    className="mr-input w-20 text-sm"
                    title={runCountHint(pkg)}
                    data-testid={`workflow-count-${pkg}`}
                  />
                </label>
                {hasRunMode(pkg) && (
                  <select
                    value={runModeFor(pkg, { [pkg]: it.mode || '' })}
                    onChange={(e) =>
                      setWorking({
                        ...src,
                        items: src.items.map((i) =>
                          i.app === pkg
                            ? {
                                ...i,
                                mode: runModeFor(pkg, {
                                  [pkg]: e.target.value,
                                }),
                              }
                            : i
                        ),
                      })
                    }
                    className="mr-input text-xs"
                    data-testid={`workflow-mode-${pkg}`}
                    aria-label={`${appName(pkg)} mode`}
                  >
                    {runModesOf(pkg).map((m) => (
                      <option key={m.value} value={m.value}>
                        {m.label}
                      </option>
                    ))}
                  </select>
                )}
                {hasLikeCap(pkg, runModeFor(pkg, { [pkg]: it.mode || '' })) && (
                  <label className="flex items-center gap-1 text-xs text-mute">
                    Max likes
                    <input
                      type="text"
                      inputMode="numeric"
                      value={
                        drafts[`${pkg}:likes`] ??
                        String(it.likes ?? DEFAULT_LIKES)
                      }
                      onChange={(e) => setDraft(pkg, 'likes', e.target.value)}
                      className="mr-input w-20 text-sm"
                      title={likeCapHint(
                        pkg,
                        runModeFor(pkg, { [pkg]: it.mode || '' })
                      )}
                      data-testid={`workflow-likes-${pkg}`}
                    />
                  </label>
                )}
              </>
            )}
          </div>
        );
      })}
    </div>
  );

  const renderScheduleFields = (src: DatingSchedule) => (
    <div className="flex flex-wrap items-center gap-3">
      <label className="flex items-center gap-1 text-xs text-mute">
        Time
        <input
          type="time"
          value={src.time}
          onChange={(e) => setWorking({ ...src, time: e.target.value })}
          className="mr-input text-sm"
          data-testid="workflow-time"
        />
      </label>
      <div className="flex flex-wrap gap-1">
        {DAY_LABELS.map((d, i) => {
          const on = src.days.includes(i);
          return (
            <button
              key={d}
              type="button"
              onClick={() =>
                setWorking({
                  ...src,
                  days: on
                    ? src.days.filter((x) => x !== i)
                    : [...src.days, i],
                })
              }
              className={`rounded px-2 py-0.5 text-xs ${on ? 'bg-rose-700 text-white' : 'bg-surface text-mute'}`}
              data-testid={`workflow-day-${i}`}
            >
              {d}
            </button>
          );
        })}
        <span className="self-center text-xs text-mute">(none = every day)</span>
      </div>
    </div>
  );

  return (
    <div
      className="space-y-3 rounded-lg border border-line bg-surface p-4"
      data-testid="dating-workflows"
    >
      <div
        className={`flex items-center gap-2 ${pageMode ? 'justify-end' : 'justify-between'}`}
      >
        {!pageMode && (
          <h2 className="flex items-center gap-2 text-lg font-semibold text-white">
            <CalendarClock size={18} /> Workflows
          </h2>
        )}
        {!edit && !saveOpen && (
          <button
            type="button"
            disabled={busy}
            onClick={() => {
              setSelection(blankSelection());
              setDrafts({});
              setErr(null);
            }}
            className="flex items-center gap-1 rounded-lg bg-rose-600 px-3 py-1 text-sm text-white hover:bg-rose-500 disabled:opacity-50"
            data-testid="workflow-new"
          >
            <Plus size={14} /> New
          </button>
        )}
      </div>
      <p className="text-xs text-mute">
        London time. Dating apps run one after another, like Start. If a run is
        already going, Run now is queued until the phone is free.
      </p>
      {err && (
        <div className="text-sm text-red-300" data-testid="workflow-error">
          {err}
        </div>
      )}
      {notice && (
        <div
          className="text-sm text-amber-100/95"
          data-testid="workflow-notice"
          role="status"
        >
          {notice}
        </div>
      )}
      {loadError && (
        <div
          className="text-sm text-amber-200/90"
          data-testid="workflow-load-error"
        >
          {loadError}
        </div>
      )}

      {list.length === 0 && !edit && !saveOpen && !loadError && (
        <p className="text-sm text-mute" data-testid="workflow-empty">
          No workflows yet.
        </p>
      )}
      {list.map((s) => (
        <div
          key={s.id}
          className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line bg-canvas-elev px-3 py-2 text-sm"
          data-testid={`workflow-row-${s.id}`}
        >
          <div className="min-w-0">
            <div className="font-medium text-white">{s.name}</div>
            <div className="text-xs text-mute">
              Steps: {workflowStepsLabel(s, appName) || 'none'}
            </div>
            {(() => {
              const targets: Record<string, number> = {};
              for (const it of s.items || []) {
                if (it.app && it.count > 0) targets[it.app] = it.count;
              }
              if (isWorkflowRunning(s.live)) {
                const view = formatWorkflowStatus(s.live, null, targets);
                return (
                  <div
                    className="text-xs text-emerald-300"
                    data-testid={`workflow-live-${s.id}`}
                  >
                    <div>{view.overall}</div>
                    {view.lines.length > 0 ? (
                      <ul
                        className="mt-1 space-y-0.5 text-mute"
                        data-testid={`workflow-apps-${s.id}`}
                      >
                        {view.lines.map((line, i) => (
                          <li key={`${line}-${i}`}>{line}</li>
                        ))}
                      </ul>
                    ) : null}
                  </div>
                );
              }
              if (s.pending_run || s.live?.pending_run) {
                return (
                  <div
                    className="text-xs text-amber-200"
                    data-testid={`workflow-pending-${s.id}`}
                  >
                    Queued: waiting for the active run to finish
                  </div>
                );
              }
              if (
                s.live &&
                ['completed', 'failed'].includes(
                  String(s.live.status || '').toLowerCase()
                )
              ) {
                const view = formatWorkflowStatus(
                  s.live,
                  s.last_result,
                  targets
                );
                return (
                  <div
                    className="text-xs text-mute"
                    data-testid={`workflow-live-${s.id}`}
                  >
                    <div>{view.overall}</div>
                    {view.lines.length > 0 ? (
                      <ul
                        className="mt-1 space-y-0.5"
                        data-testid={`workflow-apps-${s.id}`}
                      >
                        {view.lines.map((line, i) => (
                          <li key={`${line}-${i}`}>{line}</li>
                        ))}
                      </ul>
                    ) : null}
                  </div>
                );
              }
              const last = stripJobResultNoise(s.last_result);
              return (
                <div className="text-xs text-mute">
                  Next: {workflowNextLabel(s)}
                  {last ? ` · Last: ${last}` : ''}
                </div>
              );
            })()}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {['failed', 'stopped', 'cancelled'].includes(
              String(s.live?.status || '').toLowerCase()
            ) ? (
              <button
                type="button"
                title="Resume run"
                disabled={busy}
                className="tap-target inline-flex items-center gap-1 rounded-lg bg-amber-600 px-2 py-1 text-xs text-white hover:bg-amber-500 disabled:opacity-50"
                data-testid={`workflow-resume-${s.id}`}
                onClick={() => resumeFailed(s)}
              >
                <Play size={12} /> Resume run
              </button>
            ) : null}
            <button
              type="button"
              title="Run now"
              disabled={busy}
              className="tap-target inline-flex items-center gap-1 rounded-lg bg-rose-600 px-2 py-1 text-xs text-white hover:bg-rose-500 disabled:opacity-50"
              data-testid={`workflow-run-${s.id}`}
              onClick={() => runNow(s)}
            >
              <Play size={12} /> Run now
            </button>
            {s.run_mode !== 'manual' ? (
              <button
                type="button"
                title={s.enabled ? 'Pause' : 'Resume'}
                disabled={busy}
                className="tap-target inline-flex items-center gap-1 rounded-lg bg-surface px-2 py-1 text-xs text-mute hover:text-white disabled:opacity-50"
                data-testid={`workflow-pause-${s.id}`}
                onClick={() =>
                  call(() =>
                    axios.put(
                      `${url}/${s.id}`,
                      { enabled: !s.enabled },
                      { headers: authHeaders() }
                    )
                  )
                }
              >
                {s.enabled ? <Pause size={12} /> : <Play size={12} />}
                {s.enabled ? 'Pause' : 'Resume'}
              </button>
            ) : null}
            <button
              type="button"
              title="Edit"
              onClick={() => startEdit({ ...s })}
              data-testid={`workflow-edit-${s.id}`}
            >
              <Pencil size={14} />
            </button>
            <button
              type="button"
              title="Delete"
              disabled={busy}
              data-testid={`workflow-delete-${s.id}`}
              onClick={() =>
                window.confirm(`Delete workflow "${s.name}"?`) &&
                call(() =>
                  axios.delete(`${url}/${s.id}`, { headers: authHeaders() })
                )
              }
            >
              <Trash2 size={14} />
            </button>
          </div>
        </div>
      ))}

      {!edit && !saveOpen && (
        <div
          className="space-y-3 rounded-xl border border-line bg-canvas-elev p-3 text-sm"
          data-testid="workflow-picker"
        >
          <div className="text-sm font-medium text-white">Pick dating apps</div>
          {renderAppPicker(selection)}
          {selection.items.length > 0 && (
            <button
              type="button"
              disabled={busy}
              onClick={openSaveAs}
              className="tap-target rounded-lg bg-rose-600 px-3 py-2 text-sm text-white hover:bg-rose-500 disabled:opacity-50"
              data-testid="workflow-save-as"
            >
              Save as workflow
            </button>
          )}
        </div>
      )}

      {saveOpen && (
        <div
          className="space-y-3 rounded-xl border border-rose-700 bg-canvas-elev p-3 text-sm"
          data-testid="workflow-save-flow"
        >
          <div className="font-medium text-white">Save as workflow</div>
          <input
            className="mr-input w-full text-sm"
            placeholder="Workflow name"
            value={workflowName}
            onChange={(e) => setWorkflowName(e.target.value)}
            data-testid="workflow-name"
          />
          <p className="text-xs text-mute" data-testid="workflow-save-hint">
            Optional: pick Run or Schedule. Otherwise Save keeps it for later.
          </p>
          <div
            className="flex flex-wrap gap-2"
            role="group"
            aria-label="Optional Run or Schedule"
          >
            <button
              type="button"
              onClick={() => {
                setSaveChoice((prev) => (prev === 'run' ? null : 'run'));
                setErr(null);
              }}
              aria-pressed={saveChoice === 'run'}
              className={`tap-target rounded-lg border px-3 py-2 text-sm ${
                saveChoice === 'run'
                  ? 'border-rose-400 bg-rose-600 font-semibold text-white ring-2 ring-rose-300/80'
                  : 'border-line bg-surface text-mute hover:text-white'
              }`}
              data-testid="workflow-choice-run"
            >
              Run
            </button>
            <button
              type="button"
              onClick={() => {
                setSaveChoice((prev) =>
                  prev === 'schedule' ? null : 'schedule'
                );
                setErr(null);
              }}
              aria-pressed={saveChoice === 'schedule'}
              className={`tap-target rounded-lg border px-3 py-2 text-sm ${
                saveChoice === 'schedule'
                  ? 'border-rose-400 bg-rose-600 font-semibold text-white ring-2 ring-rose-300/80'
                  : 'border-line bg-surface text-mute hover:text-white'
              }`}
              data-testid="workflow-choice-schedule"
            >
              Schedule
            </button>
          </div>
          {saveChoice === 'run' ? (
            <p
              className="text-xs text-emerald-200/90"
              data-testid="workflow-choice-selected"
            >
              Selected: Run once
            </p>
          ) : saveChoice === 'schedule' ? (
            <p
              className="text-xs text-emerald-200/90"
              data-testid="workflow-choice-selected"
            >
              Selected: Schedule
            </p>
          ) : (
            <p
              className="text-xs text-mute"
              data-testid="workflow-choice-selected"
            >
              Selected: save only (not scheduled)
            </p>
          )}
          {saveChoice === 'run' && (
            <div className="space-y-2" data-testid="workflow-run-options">
              <p className="text-xs text-mute">
                Run once, now or at a chosen date and time (London).
              </p>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => setRunWhen('now')}
                  className={`rounded-lg px-3 py-1 text-xs ${
                    runWhen === 'now'
                      ? 'bg-rose-700 text-white'
                      : 'bg-surface text-mute'
                  }`}
                  data-testid="workflow-run-now"
                >
                  Now
                </button>
                <button
                  type="button"
                  onClick={() => setRunWhen('later')}
                  className={`rounded-lg px-3 py-1 text-xs ${
                    runWhen === 'later'
                      ? 'bg-rose-700 text-white'
                      : 'bg-surface text-mute'
                  }`}
                  data-testid="workflow-run-later"
                >
                  At date and time
                </button>
              </div>
              {runWhen === 'later' && (
                <input
                  type="datetime-local"
                  value={runAt}
                  onChange={(e) => setRunAt(e.target.value)}
                  className="mr-input w-full text-sm"
                  data-testid="workflow-run-at"
                />
              )}
            </div>
          )}
          {saveChoice === 'schedule' && (
            <div className="space-y-2" data-testid="workflow-schedule-options">
              <p className="text-xs text-mute">
                Repeat on a schedule, for example daily at a time, or chosen
                weekdays at a time. London time.
              </p>
              {renderScheduleFields(selection)}
            </div>
          )}
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={saveFromSaveAs}
              className="tap-target rounded bg-rose-600 px-3 py-2 text-white hover:bg-rose-500 disabled:opacity-50"
              data-testid="workflow-save"
            >
              {saveChoice === 'run' && runWhen === 'now'
                ? 'Save and run'
                : 'Save workflow'}
            </button>
            <button
              type="button"
              onClick={cancelPanels}
              className="tap-target rounded bg-surface px-3 py-2"
            >
              Cancel
            </button>
          </div>
          {err && (
            <div
              className="text-sm text-red-300"
              data-testid="workflow-save-error"
              role="alert"
            >
              {err}
            </div>
          )}
        </div>
      )}

      {edit && (
        <div
          className="space-y-3 rounded-xl border border-rose-700 bg-canvas-elev p-3 text-sm"
          data-testid="workflow-edit"
        >
          <input
            className="mr-input w-full text-sm"
            placeholder="Workflow name"
            value={edit.name || ''}
            onChange={(e) => setEdit({ ...edit, name: e.target.value })}
            data-testid="workflow-edit-name"
          />
          {renderAppPicker(edit)}
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => setEdit({ ...edit, run_mode: 'manual' })}
              className={`rounded-lg px-3 py-1 text-xs ${
                edit.run_mode === 'manual'
                  ? 'bg-rose-700 text-white'
                  : 'bg-surface text-mute'
              }`}
              data-testid="workflow-edit-manual"
            >
              Save only
            </button>
            <button
              type="button"
              onClick={() => setEdit({ ...edit, run_mode: 'once' })}
              className={`rounded-lg px-3 py-1 text-xs ${
                edit.run_mode === 'once'
                  ? 'bg-rose-700 text-white'
                  : 'bg-surface text-mute'
              }`}
            >
              Run once
            </button>
            <button
              type="button"
              onClick={() => setEdit({ ...edit, run_mode: 'schedule' })}
              className={`rounded-lg px-3 py-1 text-xs ${
                edit.run_mode === 'schedule'
                  ? 'bg-rose-700 text-white'
                  : 'bg-surface text-mute'
              }`}
            >
              Schedule
            </button>
          </div>
          {edit.run_mode === 'once' ? (
            <label className="flex flex-col gap-1 text-xs text-mute">
              Date and time (London)
              <input
                type="datetime-local"
                value={(edit.run_at || '').replace(' ', 'T').slice(0, 16)}
                onChange={(e) =>
                  setEdit({ ...edit, run_at: e.target.value })
                }
                className="mr-input text-sm"
                data-testid="workflow-edit-run-at"
              />
            </label>
          ) : edit.run_mode === 'schedule' ? (
            renderScheduleFields(edit)
          ) : (
            <p className="text-xs text-mute">
              Saved only. Not scheduled. Use Run now when you want it.
            </p>
          )}
          <div className="flex gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={saveEdit}
              className="rounded bg-rose-600 px-3 py-1 text-white hover:bg-rose-500 disabled:opacity-50"
              data-testid="workflow-edit-save"
            >
              Save workflow
            </button>
            <button
              type="button"
              onClick={cancelPanels}
              className="rounded bg-surface px-3 py-1"
            >
              Cancel
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
