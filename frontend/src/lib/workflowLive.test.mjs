/**
 * Run: node --experimental-strip-types src/lib/workflowLive.test.mjs
 */
import assert from 'node:assert/strict';
import {
  isWorkflowRunning,
  progressLine,
  workflowLiveLabel,
  workflowsFromPayload,
} from './workflowLive.ts';

assert.equal(isWorkflowRunning({ status: 'running' }), true);
assert.equal(isWorkflowRunning({ status: 'completed' }), false);
assert.equal(isWorkflowRunning(null), false);

assert.equal(
  workflowLiveLabel({
    status: 'running',
    current_app_label: 'Yubo',
    step_index: 2,
    step_total: 4,
    progress: { swipes: 0, messages_sent: 3, failed: 0 },
  }),
  'Running · Yubo (step 2 of 4) · 3 messages sent'
);

assert.equal(
  workflowLiveLabel({ pending_run: true, status: 'idle' }),
  'Queued · waiting for the active run to finish'
);

assert.equal(
  workflowLiveLabel({
    status: 'completed',
    apps: [
      { label: 'Facebook', status: 'completed', reason: 'done' },
      { label: 'Yubo', status: 'completed' },
    ],
  }),
  'Completed · Facebook completed: done; Yubo completed'
);

assert.equal(progressLine({ swipes: 5, messages_sent: 2, failed: 1 }), '5 swipes, 2 messages sent, 1 failed');

assert.deepEqual(workflowsFromPayload({ workflows: [{ id: 'a' }] }), [{ id: 'a' }]);
assert.deepEqual(workflowsFromPayload({ schedules: [{ id: 'b' }] }), [{ id: 'b' }]);
assert.equal(workflowsFromPayload(null), null);
assert.equal(workflowsFromPayload({}), null);
// Empty array is a valid successful payload (truly no workflows)
assert.deepEqual(workflowsFromPayload({ workflows: [] }), []);

console.log('workflowLive ok');
