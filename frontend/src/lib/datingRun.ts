/** Run page Start / per-app Run → POST /api/dating/start body. */

// Apps with a verified auto run on the phone (backend/dating_run.py RUN_APPS)
export const RUNNABLE_APPS = [
  'co.hinge.app',
  'com.hily.app',
  'com.facebook.katana',
  'co.yellw.yellowapp',
  'com.bumble.app',
  'com.badoo.mobile',
  'com.taggedapp',
  'com.takimi.android', // r50: Taimi auto like / message + like
  // r49: Mac — Tinder and BLK at the bottom of the list
  'com.affinityapps.blk',
  'com.tinder', // r49 (CA-24): fixed auto-swipe
  // r50: new apps at the very bottom
  'enterprises.dating.boo',
  'social.breeze.breeze_app',
  'com.getpure.pure',
  'com.threesome.swingers.threefun',
  'com.myyearbook.m', // MeetMe - Apps to come (no working driver yet)
];
// r50: new apps (Boo, Breeze, Pure, 3Fun) — below BLK and Tinder
export const NEW_APPS_R50 = [
  'enterprises.dating.boo',
  'social.breeze.breeze_app',
  'com.getpure.pure',
  'com.threesome.swingers.threefun',
];
export const MEETME_PKG = 'com.myyearbook.m';
export const TAIMI_PKG = 'com.takimi.android';
export const BOO_PKG = 'enterprises.dating.boo';
export const PURE_PKG = 'com.getpure.pure';

// r49: Mac (24 Nov) — "move Tinder and BLK to the bottom of the portal"
export const BOTTOM_APPS = ['com.affinityapps.blk', 'com.tinder'];
function bottomRank(pkg: string): number {
  const p = (pkg || '').toLowerCase();
  if (p.startsWith('com.tinder') || p.includes('tinder')) return 2;
  if (NEW_APPS_R50.includes(p)) return 3; // r50: new apps at the very bottom
  if (p === 'com.affinityapps.blk' || p.endsWith('.blk')) return 1;
  return 0;
}
/** Stable sort: every other app keeps its order; BLK then Tinder go last. */
export function sortDatingApps<T>(items: T[], pkgOf: (item: T) => string): T[] {
  return items
    .map((item, i) => ({ item, i, r: bottomRank(pkgOf(item)) }))
    .sort((a, b) => a.r - b.r || a.i - b.i)
    .map((x) => x.item);
}

/** Append any runnable app missing from a saved / API app list. */
export function ensureRunnableConfigApps<T extends { package_name: string }>(
  configApps: T[],
  seed: (pkg: string) => T
): T[] {
  const have = new Set((configApps || []).map((a) => a.package_name));
  const extra = RUNNABLE_APPS.filter((pkg) => !have.has(pkg)).map(seed);
  return [...(configApps || []), ...extra];
}

/**
 * Rows for the Apps for Start panel (enable toggle + Templates/AI).
 * Always seeds RUNNABLE_APPS so the expanded body is never empty when
 * /api/dating/config failed or has not loaded yet — same guarantee as
 * Working cards via cardsForDatingApps. Social packages are excluded.
 */
export function appsForStartRows<T extends { package_name: string }>(
  configApps: T[],
  seed: (pkg: string) => T,
  isSocial: (pkg: string) => boolean
): T[] {
  return sortDatingApps(
    ensureRunnableConfigApps(configApps, seed),
    (a) => a.package_name
  ).filter((app) => !isSocial(app.package_name));
}

/**
 * Show Apps for Start only on first run / when Working has nothing enabled
 * to run (avoids duplicating Working toggles after setup).
 */
export function shouldShowAppsForStart(
  configApps: { package_name: string; enabled?: boolean }[]
): boolean {
  return !(configApps || []).some(
    (a) =>
      !!a.enabled &&
      datingAppGroup(a.package_name) === 'works' &&
      canRunApp(a.package_name)
  );
}

// Dating page groups: move an app between groups by moving its package
// between these two lists — nothing else needs to change.
// - works: apps that run all the time (top of the page)
// - coming-soon: no working driver yet (or not verified live) — cards show
//   as coming soon, no Run. Unknown packages fall back here too.
export type DatingAppGroupId = 'works' | 'coming-soon';
export interface DatingAppGroupDef {
  id: DatingAppGroupId;
  title: string;
  subtitle: string;
  packages: string[];
}
export const DATING_APP_GROUPS: DatingAppGroupDef[] = [
  {
    id: 'works',
    title: 'Working',
    subtitle: 'These run reliably - trigger them any time.',
    // Hily: verified live 5/5 via Activity > Likes sent (r53, 27 Nov 2026)
    // Yubo: verified live 5/5 Direct sends (r54, 27 Nov 2026)
    // Hinge: verified live 5/5 with r53n heart ladder (27 Nov 2026)
    // Tagged: Mac confirmed messages sending on phone (27 Nov 2026)
    // Facebook Dating: verified live 5/5 photo-comment first-contact (r63–r66, 27 Nov 2026)
    // Boo: r50, 28 Nov 2026 (accessibility + fractional coords, FLAG_SECURE)
    packages: [
      'com.badoo.mobile',
      'com.bumble.app',
      'enterprises.dating.boo',
      'com.hily.app',
      'co.yellw.yellowapp',
      'co.hinge.app',
      'com.taggedapp',
      'com.facebook.katana',
    ],
  },
  {
    id: 'coming-soon',
    title: 'Apps to come',
    subtitle: 'No working driver yet - coming soon, cannot run.',
    packages: [
      'com.tinder',
      'social.breeze.breeze_app',
      'com.getpure.pure',
      'com.threesome.swingers.threefun',
      'com.myyearbook.m',
      // Mac (27 Nov): move BLK out of Still needs fixing into Apps to come
      'com.affinityapps.blk',
      // Mac (t370u): Taimi into Apps to come; drop Still needs fixing
      'com.takimi.android',
    ],
  },
];

export function datingAppGroup(pkg: string): DatingAppGroupId | null {
  const hit = DATING_APP_GROUPS.find((g) => g.packages.includes(pkg));
  return hit ? hit.id : null;
}

/** True when the Dating page marks this package as coming soon. */
export function isComingSoonApp(pkg: string): boolean {
  return datingAppGroup(pkg) === 'coming-soon';
}

/**
 * Legacy localStorage key from #94. Collapsible sections now always start
 * collapsed on every page load — never restore expanded from storage.
 */
export const APPS_TO_COME_EXPANDED_KEY = 'dating_apps_to_come_expanded';

/** Drop any remembered expanded preference so reloads stay collapsed. */
export function clearCollapsibleExpandedPrefs(
  storage: Pick<Storage, 'removeItem'> | null | undefined = globalThis.localStorage
): void {
  try {
    storage?.removeItem(APPS_TO_COME_EXPANDED_KEY);
  } catch {
    /* private mode / unavailable */
  }
}

/** Taimi is blocked: FLAG_SECURE makes its screenshots black, so the bot cannot see the screen. */
export const TAIMI_BLOCKED_NOTE =
  'Blocked - screenshots come out black (FLAG_SECURE), so the bot cannot see the screen.';
export function isBlockedApp(pkg: string): boolean {
  return pkg === TAIMI_PKG;
}

/** Whether this app's card gets working Run / count / mode controls. */
export function canRunFromCard(pkg: string): boolean {
  if (!canRunApp(pkg)) return false;
  if (isBlockedApp(pkg)) return false;
  if (datingAppGroup(pkg) === 'coming-soon') return false;
  return true;
}

/** Split cards into page groups, in group order; within a group cards follow
 * the group's package list. A card in no group (e.g. a new app the backend
 * adds later) falls into "Apps to come" so it never vanishes from the page. */
export function groupDatingCards<T extends { package: string }>(
  cards: T[]
): { group: DatingAppGroupDef; apps: T[] }[] {
  const byPkg = new Map(cards.map((c) => [c.package, c]));
  const out = DATING_APP_GROUPS.map((group) => ({
    group,
    apps: group.packages
      .map((pkg) => byPkg.get(pkg))
      .filter((c): c is T => Boolean(c)),
  }));
  const grouped = new Set(DATING_APP_GROUPS.flatMap((g) => g.packages));
  const ungrouped = cards.filter((c) => !grouped.has(c.package));
  if (ungrouped.length) {
    out.find((g) => g.group.id === 'coming-soon')?.apps.push(...ungrouped);
  }
  return out.filter((g) => g.apps.length > 0);
}

// r45: Tagged runs as auto swipe (free like) or auto message
export const TAGGED_PKG = 'com.taggedapp';
// r46: Hily runs as "Likes only" or "Message + likes"
export const HILY_PKG = 'com.hily.app';
export type RunMode = 'swipe' | 'message' | 'likes' | 'message_likes';
const LIKE_MSG_MODES: { value: RunMode; label: string }[] = [
  { value: 'likes', label: 'Auto like' },
  { value: 'message_likes', label: 'Auto message + like' },
];
export const RUN_MODES: Record<string, { value: RunMode; label: string }[]> = {
  [TAGGED_PKG]: [
    { value: 'swipe', label: 'Auto swipe' },
    { value: 'message', label: 'Auto message' },
  ],
  [HILY_PKG]: [
    { value: 'likes', label: 'Likes only' },
    { value: 'message_likes', label: 'Message + likes' },
  ],
  // r50
  [TAIMI_PKG]: LIKE_MSG_MODES,
  [BOO_PKG]: LIKE_MSG_MODES,
  [PURE_PKG]: [
    { value: 'likes', label: 'Auto tap' },
    { value: 'message', label: 'Auto message' },
  ],
};
export function hasRunMode(pkg: string): boolean {
  return pkg in RUN_MODES;
}
export function runModesOf(pkg: string): { value: RunMode; label: string }[] {
  return RUN_MODES[pkg] || [];
}
export function runModeFor(pkg: string, modes: Record<string, string>): RunMode {
  const opts = runModesOf(pkg);
  const hit = opts.find((o) => o.value === modes[pkg]);
  if (hit) return hit.value;
  // Boo / Hily with no mode → message_likes (0 messages + Max likes allowed)
  if (pkg === HILY_PKG || pkg === BOO_PKG) return 'message_likes';
  if (opts.length) return opts[0].value; // r50: Taimi / Pure → first mode
  return 'swipe';
}

// r46: max likes per Hily mode, saved as "<pkg>:<mode>"
export const DEFAULT_LIKES = 30;
export const LIKES_MAX = 500;
export const HILY_MESSAGES_MAX = 5;
export function hasLikeCap(pkg: string, mode?: string): boolean {
  if (pkg === HILY_PKG) return true;
  // r50: Taimi / Boo — Max likes only in "Auto message + like"
  if (pkg === TAIMI_PKG || pkg === BOO_PKG) return mode === undefined || mode === 'message_likes';
  return false;
}
export function likeCapKey(pkg: string, mode: string): string {
  return `${pkg}:${mode}`;
}
export function likeCapFor(pkg: string, mode: string, caps: Record<string, number>): number {
  const v = Math.floor(Number(caps[likeCapKey(pkg, mode)] ?? DEFAULT_LIKES));
  if (!Number.isFinite(v) || v < 1) return DEFAULT_LIKES;
  return Math.min(LIKES_MAX, v);
}
export function parseLikeCap(raw: unknown): CountParse {
  return parseCountInput(raw, LIKES_MAX, 'Max likes');
}
export function likeCapHint(pkg: string, mode: string): string {
  if (pkg === TAIMI_PKG || pkg === BOO_PKG)
    return `Max ${LIKES_MAX} · likes after messages (or likes only when messages is 0)`;
  if (pkg !== HILY_PKG) return '';
  return mode === 'likes'
    ? `Max ${LIKES_MAX} · free hearts from Finder`
    : `Max ${LIKES_MAX} · messages from Likes sent, then free hearts for the rest (0 messages = Finder likes only)`;
}
/** Hily in Likes only sends no messages, so its message box is hidden. */
export function showsCount(pkg: string, modes: Record<string, string>): boolean {
  return !(pkg === HILY_PKG && runModeFor(pkg, modes) === 'likes');
}

export function canRunApp(pkg: string): boolean {
  return RUNNABLE_APPS.includes(pkg);
}

// Default per-run number for each app card (Hily: likes after its 5 messages)
export const DEFAULT_RUN_COUNT = 5;
export const RUN_COUNT_MAX = 500;

/** Per-app caps that stay fixed whatever the card says. */
export function runCountCap(pkg: string): number {
  if (pkg === 'com.facebook.katana') return 50;
  if (pkg === HILY_PKG) return HILY_MESSAGES_MAX;
  return RUN_COUNT_MAX;
}

/** What the number on each app card means. */
export function runCountLabel(pkg: string): string {
  if (pkg === 'com.bumble.app' || pkg === 'com.badoo.mobile') return 'Swipes per run';
  if (pkg === 'com.hily.app') return 'Messages per run (max 5)';
  if (pkg === 'com.facebook.katana') return 'Messages per run (max 50)';
  if (pkg === TAGGED_PKG) return 'Swipes / messages per run';
  if (pkg === 'com.tinder') return 'Swipes per run';
  if (pkg === 'social.breeze.breeze_app' || pkg === 'com.threesome.swingers.threefun')
    return 'Likes per run';
  if (pkg === TAIMI_PKG || pkg === BOO_PKG || pkg === PURE_PKG)
    return 'Likes / messages per run';
  return 'Messages per run';
}

/** Which today counters to show on app cards (portal display only). */
export type TodayCounterKind = 'swipes' | 'messages' | 'both';

export function todayCounterKind(pkg: string): TodayCounterKind {
  if (pkg === 'com.bumble.app' || pkg === 'com.badoo.mobile') return 'swipes';
  if (
    pkg === 'co.hinge.app' ||
    pkg === 'co.yellw.yellowapp' ||
    pkg === 'com.facebook.katana'
  )
    return 'messages';
  return 'both';
}

/** Portal "Today: …" line for an app card. */
export function formatTodayCounters(
  pkg: string,
  today: { swipes?: number; openers?: number } | null | undefined
): string {
  const swipes = today?.swipes ?? 0;
  const messages = today?.openers ?? 0;
  switch (todayCounterKind(pkg)) {
    case 'swipes':
      return `Today: ${swipes} swipes`;
    case 'messages':
      return `Today: ${messages} messages`;
    default:
      return `Today: ${swipes} swipes · ${messages} messages`;
  }
}

/** Small note under the Today line (e.g. Facebook Dating daily cap). */
export function todayCounterNote(pkg: string): string | null {
  if (pkg === 'com.facebook.katana') return 'Max 50 a day';
  return null;
}

/**
 * Sum today's swipes/messages for Working apps, respecting per-app rules
 * (swipes-only / messages-only / both). Used in the Working section header.
 */
export function sumWorkingTodayCounters(
  apps: Array<{
    package: string;
    today?: { swipes?: number; openers?: number } | null;
  }>
): { swipes: number; messages: number } {
  let swipes = 0;
  let messages = 0;
  for (const app of apps || []) {
    const kind = todayCounterKind(app.package);
    const s = app.today?.swipes ?? 0;
    const m = app.today?.openers ?? 0;
    if (kind === 'swipes' || kind === 'both') swipes += s;
    if (kind === 'messages' || kind === 'both') messages += m;
  }
  return { swipes, messages };
}

/** Header line next to "Working" (no em dashes). */
export function formatWorkingTodayTotals(totals: {
  swipes: number;
  messages: number;
}): string {
  return `${totals.swipes} swipes · ${totals.messages} messages`;
}

/** Hint shown under a count box: the real cap only (no minimum clamp). */
export function runCountHint(pkg: string): string {
  if (pkg === 'com.facebook.katana') return 'Max 50 (Facebook Dating limit)';
  if (pkg === HILY_PKG)
    return `Max ${HILY_MESSAGES_MAX} · 0 messages ok when Max likes is set`;
  if (pkg === BOO_PKG)
    return `Max ${RUN_COUNT_MAX} · 0 messages ok when Max likes is set`;
  return `Max ${RUN_COUNT_MAX}`;
}

export type CountParse = { ok: true; n: number } | { ok: false; error: string };

/**
 * r45: validate a typed count on submit. The box itself accepts anything
 * (it can be cleared while typing); only Start/Save checks it.
 * ``min`` defaults to 1; Boo messages may use 0 when likes cover the run.
 */
export function parseCountInput(
  raw: unknown,
  cap: number,
  label = 'Number',
  min = 1
): CountParse {
  const t = String(raw ?? '').trim();
  if (t === '') return { ok: false, error: `${label}: enter a number` };
  if (!/^\d+$/.test(t)) return { ok: false, error: `${label}: whole numbers only` };
  const n = Number(t);
  if (n < min)
    return {
      ok: false,
      error:
        min <= 0 ? `${label}: must be 0 or more` : `${label}: must be 1 or more`,
    };
  if (n > cap) return { ok: false, error: `${label}: max is ${cap}` };
  return { ok: true, n };
}

/**
 * Boo / Hily message_likes may set messages per run to 0 when Max likes > 0.
 * Likes-only modes use the same box for likes (Boo) or hide it (Hily), so 0
 * is never allowed there.
 */
export function allowsZeroRunCount(pkg: string, mode?: string): boolean {
  return (pkg === BOO_PKG || pkg === HILY_PKG) && mode === 'message_likes';
}

/** Clear error when Auto like / Likes only is set with 0 messages. */
export function zeroMessagesWrongModeError(pkg: string, appLabel?: string): string {
  const name = (appLabel || (pkg === HILY_PKG ? 'Hily' : pkg === BOO_PKG ? 'Boo' : 'App')).trim();
  if (pkg === HILY_PKG) return `${name}: choose Message + likes to use 0 messages`;
  return `${name}: choose Auto message + like to use 0 messages`;
}

export function parseRunCount(
  pkg: string,
  raw: unknown,
  label?: string,
  mode?: string
): CountParse {
  const min = allowsZeroRunCount(pkg, mode) ? 0 : 1;
  return parseCountInput(raw, runCountCap(pkg), label || runCountLabel(pkg), min);
}

export function clampRunCount(pkg: string, n: unknown, mode?: string): number {
  const v = Math.floor(Number(n));
  if (allowsZeroRunCount(pkg, mode) && v === 0) return 0;
  if (!Number.isFinite(v) || v < 1) return 1;
  return Math.min(runCountCap(pkg), v);
}

/**
 * Cross-check message_likes: messages may be 0 only when likes > 0.
 * Returns an error string, or null when ok.
 */
export function messagesLikesError(
  appLabel: string,
  messages: number,
  likes: number
): string | null {
  const label = (appLabel || 'App').trim() || 'App';
  const m = Math.floor(Number(messages));
  const l = Math.floor(Number(likes));
  if (!Number.isFinite(m) || !Number.isFinite(l))
    return `${label}: enter messages and likes`;
  if (m < 0 || l < 0) return `${label}: messages and likes must be 0 or more`;
  if (m + l <= 0)
    return `${label}: set messages or Max likes (total must be more than 0)`;
  if (m === 0 && l < 1) return `${label}: set Max likes when messages is 0`;
  return null;
}

export function booMessagesLikesError(
  messages: number,
  likes: number
): string | null {
  return messagesLikesError('Boo', messages, likes);
}

export function hilyMessagesLikesError(
  messages: number,
  likes: number
): string | null {
  return messagesLikesError('Hily', messages, likes);
}

/** The card's own number, else the default. */
export function runCountFor(
  pkg: string,
  counts: Record<string, number>,
  mode?: string
): number {
  return clampRunCount(pkg, counts[pkg] ?? DEFAULT_RUN_COUNT, mode);
}

export function datingStartBody(opts: {
  deviceId: string;
  /** Ignored — Start always runs live (dry_run=false). Kept for call-site compat. */
  dryRun?: boolean;
  contactScope: string;
  counts: Record<string, number>;
  apps: string[];
  modes?: Record<string, string>;
  likeCaps?: Record<string, number>;
}) {
  const apps = opts.apps.filter(canRunApp);
  const counts: Record<string, number> = {};
  const modes: Record<string, RunMode> = {};
  const like_caps: Record<string, number> = {};
  apps.forEach((a) => {
    if (hasRunMode(a)) modes[a] = runModeFor(a, opts.modes || {});
    counts[a] = runCountFor(a, opts.counts, modes[a]);
    if (hasLikeCap(a)) {
      runModesOf(a).forEach((m) => {
        like_caps[likeCapKey(a, m.value)] = likeCapFor(a, m.value, opts.likeCaps || {});
      });
    }
  });
  return {
    device_id: opts.deviceId || undefined,
    // Portal no longer offers dry-run — always live likes/messages.
    dry_run: false,
    contact_scope: opts.contactScope,
    // Each app's own per-run number (saved per app on the server)
    counts,
    // r45: per-app run mode (Tagged swipe / message)
    modes,
    // r46: max likes per Hily mode
    like_caps,
    // Real apps only — never the mock stand-in, never WhatsApp
    apps,
  };
}
