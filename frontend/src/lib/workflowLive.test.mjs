/**
 * Run: node --experimental-strip-types src/lib/workflowLive.test.mjs
 */
import assert from 'node:assert/strict';
import {
  extractCountRatio,
  formatAppStatusLine,
  formatWorkflowStatus,
  isWorkflowRunning,
  progressLine,
  stripJobResultNoise,
  workflowLiveLabel,
  workflowsFromPayload,
} from './workflowLive.ts';

assert.equal(isWorkflowRunning({ status: 'running' }), true);
assert.equal(isWorkflowRunning({ status: 'completed' }), false);
assert.equal(isWorkflowRunning(null), false);

const messy =
  'Facebook Dating first-contact finished 10/10 (daily cap 50) (facebook_dating_fixed_first_contact_no_llm_handoff) · p50=2286ms p95=3219ms';

assert.equal(
  stripJobResultNoise(messy),
  'Facebook Dating first-contact finished 10/10'
);
assert.equal(extractCountRatio(messy), '10/10');
assert.equal(
  stripJobResultNoise('done · p50=100ms p95=200ms'),
  'done'
);
assert.equal(
  stripJobResultNoise('ok (daily cap 50) (yubo_fixed_first_contact_no_llm_handoff)'),
  'ok'
);

assert.equal(
  formatAppStatusLine({
    label: 'Facebook',
    status: 'completed',
    reason: messy,
  }),
  'Facebook 10/10 done'
);
assert.equal(
  formatAppStatusLine(
    {
      label: 'Yubo',
      status: 'running',
      progress: { messages_sent: 4 },
    },
    { target: 10 }
  ),
  'Yubo running 4/10'
);
assert.equal(
  formatAppStatusLine({ label: 'Badoo', status: 'failed', reason: 'phone offline' }),
  'Badoo phone offline'
);
assert.equal(
  formatAppStatusLine({
    label: 'Tagged',
    status: 'failed',
    reason: '13 messages, Tagged message did not send, still in the box',
    progress: { messages_sent: 13 },
  }),
  'Tagged 13 messages, Tagged message did not send, still in the box'
);
assert.equal(
  formatAppStatusLine({
    label: 'Yubo',
    status: 'stopped',
    reason: '7 messages, stopped from the portal',
    progress: { messages_sent: 7 },
  }),
  'Yubo 7 messages, stopped from the portal'
);
assert.equal(
  formatAppStatusLine(
    { label: 'Facebook', status: 'completed', reason: 'sent 5' },
    { target: 5 }
  ),
  'Facebook 5/5 done'
);
// e2e fixture: reason has finished 10/10 but item.count (target) is 5
assert.equal(
  formatAppStatusLine(
    {
      label: 'Facebook',
      status: 'completed',
      reason:
        'Facebook Dating first-contact finished 10/10 (daily cap 50) (facebook_dating_fixed_first_contact_no_llm_handoff) · p50=2286ms p95=3219ms',
      progress: { swipes: 0, messages_sent: 10, failed: 0 },
    },
    { target: 5 }
  ),
  'Facebook 10/10 done'
);

assert.equal(
  formatAppStatusLine(
    {
      label: 'Hily',
      status: 'completed',
      reason: '0/5 messages, 12 likes, message limit reached',
      progress: { messages_sent: 0, swipes: 12 },
      stopped_reason: 'message_limit',
    },
    { target: 5 }
  ),
  'Hily 0/5 messages, 12 likes, message limit reached'
);
assert.equal(
  formatAppStatusLine(
    {
      label: 'Hily',
      status: 'completed',
      reason:
        'Hily Message + likes finished - sent 0/5 — message limit reached, switched to likes, 12/25 Finder likes',
      progress: { messages_sent: 0, swipes: 12 },
    },
    { target: 5 }
  ),
  'Hily 0/5 messages, 12/25 likes, message limit reached'
);
assert.equal(
  formatAppStatusLine(
    {
      label: 'Bumble',
      status: 'failed',
      reason: 'Bumble fixed swipe aborted: paid wording (Get CTA)',
      progress: { swipes: 9 },
      stopped_reason: 'out_of_likes',
      soft_limit: 'out of likes',
    },
    { target: 30 }
  ),
  'Bumble 9 likes, out of likes'
);
assert.equal(
  formatAppStatusLine(
    {
      label: 'Boo',
      status: 'completed',
      reason: '0/4 likes, daily limit reached',
      progress: { swipes: 0, messages_sent: 0 },
      stopped_reason: 'daily_limit',
    },
    { target: 4 }
  ),
  'Boo 0/4 likes, daily limit reached'
);
// Live bug: ``0/20 likes`` must never display as ``20 likes`` (cap/denominator).
assert.equal(
  formatAppStatusLine(
    {
      label: 'Boo',
      status: 'completed',
      reason:
        'Boo message_likes: 0/20 likes, sent 0/1, daily limit reached',
      progress: { swipes: 0, messages_sent: 0 },
      stopped_reason: 'daily_limit',
    },
    { target: 1, likesTarget: 20 }
  ),
  'Boo 0/1 messages, 0/20 likes, daily limit reached'
);
assert.equal(
  formatAppStatusLine(
    {
      label: 'Boo',
      status: 'completed',
      reason: '0/1 messages, 0 likes, daily limit reached',
      progress: { swipes: 0, messages_sent: 0 },
      stopped_reason: 'daily_limit',
    },
    { target: 1, likesTarget: 20 }
  ),
  'Boo 0/1 messages, 0 likes, daily limit reached'
);
// Hily message_likes with messages=0: show 0/0 messages, not missing.
assert.equal(
  formatAppStatusLine(
    {
      label: 'Hily',
      status: 'completed',
      reason: 'Hily Message + likes finished - sent 0/0, 20/20 Finder likes',
      progress: { messages_sent: 0, swipes: 20 },
    },
    { target: 0, likesTarget: 20 }
  ),
  'Hily 0/0 messages, 20/20 likes'
);

const completedView = formatWorkflowStatus(
  {
    status: 'completed',
    apps: [
      {
        app: 'com.facebook.katana',
        label: 'Facebook',
        status: 'completed',
        reason: messy,
      },
      {
        app: 'co.yellw.yellowapp',
        label: 'Yubo',
        status: 'completed',
        reason:
          'Yubo first-contact finished 5/5 (daily cap 50) (yubo_fixed_first_contact_no_llm_handoff) · p50=900ms p95=1100ms',
      },
      {
        app: 'com.badoo.mobile',
        label: 'Badoo',
        status: 'failed',
        reason: 'phone offline mid run',
      },
    ],
  },
  null,
  {
    'com.facebook.katana': 10,
    'co.yellw.yellowapp': 5,
    'com.badoo.mobile': 5,
  }
);
assert.equal(completedView.overall, 'Completed');
assert.deepEqual(completedView.lines, [
  'Facebook 10/10 done',
  'Yubo 5/5 done',
  'Badoo phone offline mid run',
]);
assert.ok(!completedView.lines.join(' ').includes('p50'));
assert.ok(!completedView.lines.join(' ').includes('daily cap'));
assert.ok(!completedView.lines.join(' ').includes('no_llm_handoff'));
assert.ok(!/—|–/.test(completedView.overall + completedView.lines.join('')));

const bestAppsView = formatWorkflowStatus(
  {
    status: 'failed', // overall was Failed before soft-limit remap
    apps: [
      {
        app: 'co.hinge.app',
        label: 'Hinge',
        status: 'completed',
        reason: 'finished 2/2',
        progress: { messages_sent: 2 },
      },
      {
        app: 'com.hily.app',
        label: 'Hily',
        status: 'completed',
        reason: '0/5 messages, 12 likes, message limit reached',
        progress: { messages_sent: 0, swipes: 12 },
        stopped_reason: 'message_limit',
      },
      {
        app: 'enterprises.dating.boo',
        label: 'Boo',
        status: 'completed',
        reason: '0/4 likes, daily limit reached',
        progress: { swipes: 0, messages_sent: 0 },
        stopped_reason: 'daily_limit',
      },
      {
        app: 'com.bumble.app',
        label: 'Bumble',
        status: 'failed',
        reason: '9 likes, out of likes',
        progress: { swipes: 9 },
        stopped_reason: 'out_of_likes',
      },
    ],
  },
  null,
  {
    'co.hinge.app': 2,
    'com.hily.app': 5,
    'enterprises.dating.boo': 4,
    'com.bumble.app': 30,
  }
);
assert.equal(bestAppsView.overall, 'Completed');
assert.deepEqual(bestAppsView.lines, [
  'Hinge 2/2 done',
  'Hily 0/5 messages, 12 likes, message limit reached',
  'Boo 0/4 likes, daily limit reached',
  'Bumble 9 likes, out of likes',
]);
// Note: when reason only has ``12 likes`` (no N/M), bare count is kept.
assert.ok(!/—|–/.test(bestAppsView.lines.join(' ')));

assert.equal(
  workflowLiveLabel({
    status: 'running',
    current_app_label: 'Yubo',
    step_index: 2,
    step_total: 4,
    progress: { swipes: 0, messages_sent: 3, failed: 0 },
    apps: [
      { label: 'Facebook', status: 'completed', reason: 'sent 5', app: 'com.facebook.katana' },
      {
        label: 'Yubo',
        status: 'running',
        progress: { messages_sent: 3 },
        app: 'co.yellw.yellowapp',
      },
    ],
  }, null, { 'com.facebook.katana': 5, 'co.yellw.yellowapp': 5 }),
  'Running: Yubo (step 2 of 4): Facebook 5/5 done; Yubo running 3/5'
);

assert.equal(
  workflowLiveLabel({ pending_run: true, status: 'idle' }),
  'Queued: waiting for the active run to finish'
);

assert.equal(
  workflowLiveLabel({
    status: 'completed',
    apps: [
      { label: 'Facebook', status: 'completed', reason: 'done' },
      { label: 'Yubo', status: 'completed' },
    ],
  }),
  'Completed: Facebook done; Yubo done'
);

assert.equal(progressLine({ swipes: 5, messages_sent: 2, failed: 1 }), '5 swipes, 2 messages sent, 1 failed');

assert.deepEqual(workflowsFromPayload({ workflows: [{ id: 'a' }] }), [{ id: 'a' }]);
assert.deepEqual(workflowsFromPayload({ schedules: [{ id: 'b' }] }), [{ id: 'b' }]);
assert.equal(workflowsFromPayload(null), null);
assert.equal(workflowsFromPayload({}), null);
// Empty array is a valid successful payload (truly no workflows)
assert.deepEqual(workflowsFromPayload({ workflows: [] }), []);

console.log('workflowLive ok');
