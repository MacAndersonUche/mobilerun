/**
 * Run: node --experimental-strip-types src/lib/datingSchedule.test.mjs
 */
import assert from 'node:assert/strict';
import {
  clampRuns,
  daysLabel,
  normalizeRunAt,
  scheduleBody,
  scheduleSummary,
  validRunAt,
  validTime,
  workflowStepsLabel,
} from './datingSchedule.ts';

assert.equal(validTime('09:30'), true);
assert.equal(validTime('24:00'), false);
assert.equal(validRunAt('2026-11-28T20:15'), true);
assert.equal(validRunAt('nope'), false);
assert.equal(normalizeRunAt('2026-11-28 20:15'), '2026-11-28T20:15');
assert.equal(daysLabel([]), 'Every day');
assert.equal(daysLabel([4, 0]), 'Mon, Fri');
assert.equal(clampRuns(0), 1);
assert.equal(clampRuns(99), 10);

const body = scheduleBody({
  enabled: true,
  items: [
    { app: 'com.bumble.app', runs: 2, count: 20 },
    { app: 'com.facebook.katana', runs: 1, count: 90 },
    { app: 'com.whatsapp', runs: 1, count: 5 },
  ],
  time: ' 21:05 ',
  days: [0, 1, 2, 3, 4, 5, 6],
  dry_run: true,
  device_id: 'android_x',
  run_mode: 'schedule',
});
assert.deepEqual(body.items, [
  { app: 'com.bumble.app', runs: 2, count: 20 },
  { app: 'com.facebook.katana', runs: 1, count: 50 },
]);
assert.equal(body.time, '21:05');
assert.deepEqual(body.days, []);
assert.equal(body.dry_run, false);
assert.equal(body.run_mode, 'schedule');

// Coming soon apps (Dating page DATING_APP_GROUPS) are dropped from the body
const bodySoon = scheduleBody({
  enabled: true,
  items: [
    { app: 'com.bumble.app', runs: 1, count: 10 },
    { app: 'com.tinder', runs: 1, count: 5 },
    { app: 'com.affinityapps.blk', runs: 1, count: 5 },
  ],
  time: '20:00',
  days: [],
  dry_run: false,
  device_id: 'android_x',
  run_mode: 'schedule',
});
assert.deepEqual(bodySoon.items, [{ app: 'com.bumble.app', runs: 1, count: 10 }]);

const once = scheduleBody({
  enabled: true,
  items: [{ app: 'com.bumble.app', runs: 1, count: 10 }],
  time: '20:00',
  days: [],
  dry_run: false,
  device_id: 'android_x',
  run_mode: 'once',
  run_at: '2026-11-28 21:00',
});
assert.equal(once.run_mode, 'once');
assert.equal(once.run_at, '2026-11-28T21:00');

assert.equal(
  scheduleSummary(
    { enabled: true, items: body.items, time: '21:05', days: [], dry_run: false },
    (p) => (p === 'com.bumble.app' ? 'Bumble' : 'Facebook Dating')
  ),
  'Bumble ×2 (20/run) → Facebook Dating (50/run) · 21:05 Every day'
);

assert.equal(
  workflowStepsLabel(
    {
      enabled: true,
      items: [
        { app: 'com.bumble.app', runs: 2, count: 5 },
        { app: 'co.hinge.app', runs: 1, count: 3 },
      ],
      time: '20:00',
      days: [],
      dry_run: false,
    },
    (p) => (p === 'com.bumble.app' ? 'Bumble' : 'Hinge')
  ),
  'Bumble x2 then Hinge'
);

console.log('datingSchedule ok');
