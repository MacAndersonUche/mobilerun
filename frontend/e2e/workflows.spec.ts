/**
 * Workflows page: list, save flow, Run / Schedule choice.
 * Captures Samsung-ish mobile screenshots for the PR.
 */
import { test, expect } from '@playwright/test';
import path from 'path';
import fs from 'fs';

const outDir = path.join('..', 'docs', 'ui-screenshots');

test.beforeAll(() => {
  fs.mkdirSync(outDir, { recursive: true });
  try {
    fs.mkdirSync('/opt/cursor/artifacts', { recursive: true });
  } catch {
    /* optional */
  }
});

async function auth(page: import('@playwright/test').Page) {
  await page.addInitScript(() => {
    localStorage.setItem('mobilerun_auth_token', 'visual-preview-token');
    localStorage.setItem('mobilerun_user_email', 'mac@macai.local');
    localStorage.setItem('mobilerun_backend_url', 'http://127.0.0.1:9');
  });
}

function freeAppsWorkflow(live?: Record<string, unknown>) {
  return {
    id: 'wf_free',
    name: 'Free Apps',
    enabled: false,
    run_mode: 'schedule',
    items: [
      { app: 'com.facebook.katana', runs: 1, count: 5 },
      { app: 'co.yellw.yellowapp', runs: 1, count: 5 },
      { app: 'com.badoo.mobile', runs: 1, count: 5 },
      { app: 'com.taggedapp', runs: 1, count: 5 },
    ],
    time: '20:00',
    days: [],
    dry_run: false,
    device_id: 'android_x',
    next_run_label: null,
    steps_label: 'Facebook then Yubo then Badoo then Tagged',
    last_result: 'run now: skipped: run already active (task_41d68f2ef4c4d808)',
    last_session_id: 'task_live1',
    live: live || {
      session_id: 'task_live1',
      status: 'running',
      current_app: 'co.yellw.yellowapp',
      current_app_label: 'Yubo',
      step_index: 2,
      step_total: 4,
      progress: { swipes: 0, messages_sent: 3, failed: 0 },
      apps: [
        {
          app: 'com.facebook.katana',
          label: 'Facebook',
          status: 'completed',
          reason: 'sent 5',
          progress: { swipes: 0, messages_sent: 5, failed: 0 },
        },
        {
          app: 'co.yellw.yellowapp',
          label: 'Yubo',
          status: 'running',
          reason: '',
          progress: { swipes: 0, messages_sent: 3, failed: 0 },
        },
        {
          app: 'com.badoo.mobile',
          label: 'Badoo',
          status: 'pending',
          reason: '',
          progress: { swipes: 0, messages_sent: 0, failed: 0 },
        },
        {
          app: 'com.taggedapp',
          label: 'Tagged',
          status: 'pending',
          reason: '',
          progress: { swipes: 0, messages_sent: 0, failed: 0 },
        },
      ],
      job_id: 'task_yubo',
      pending_run: false,
    },
  };
}

async function mockApis(
  page: import('@playwright/test').Page,
  opts?: { devicesFail?: boolean; workflows?: unknown[] }
) {
  const workflows: Record<string, unknown>[] = (
    opts?.workflows || [
      {
        id: 'wf_demo1',
        name: 'Evening Bumble',
        enabled: true,
        run_mode: 'schedule',
        items: [{ app: 'com.bumble.app', runs: 1, count: 20 }],
        time: '20:00',
        days: [],
        dry_run: false,
        device_id: 'android_x',
        next_run_label: 'Sat 28 Nov 20:00 London',
        steps_label: 'Bumble',
        live: { status: 'idle', step_index: 0, step_total: 1, apps: [] },
      },
    ]
  ).map((w) => ({ ...(w as Record<string, unknown>) }));
  let createSeq = 0;

  await page.route('**/api/**', async (route) => {
    const url = route.request().url();
    const method = route.request().method();
    if (url.includes('/api/dating/workflows') || url.includes('/api/dating/schedules')) {
      if (method === 'GET' && !/\/(workflows|schedules)\/[^/]+/.test(url)) {
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            workflows,
            schedules: workflows,
            timezone: 'Europe/London',
          }),
        });
        return;
      }
      if (method === 'POST' && /\/run\/?$/.test(url)) {
        const idMatch = url.match(/\/(workflows|schedules)\/([^/]+)\/run/);
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            status: 'queued',
            result: 'queued',
            pending: false,
            job_id: 'task_newrun',
            id: idMatch?.[2] || workflows[0]?.id,
          }),
        });
        return;
      }
      if (method === 'POST' && /\/(workflows|schedules)\/?$/.test(url)) {
        createSeq += 1;
        let body: Record<string, unknown> = {};
        try {
          body = route.request().postDataJSON() as Record<string, unknown>;
        } catch {
          body = {};
        }
        const created = {
          id: `wf_created_${createSeq}`,
          name: body.name || `Workflow ${createSeq}`,
          enabled: body.enabled !== false,
          run_mode: body.run_mode || 'schedule',
          items: body.items || [],
          time: body.time || '20:00',
          days: body.days || [],
          run_at: body.run_at || null,
          dry_run: false,
          device_id: body.device_id || 'android_x',
          next_run_label:
            body.run_mode === 'manual' || body.run_mode === 'once'
              ? null
              : 'Tomorrow 20:00 London',
          steps_label: 'Saved',
          live: { status: 'idle', step_index: 0, step_total: 1, apps: [] },
        };
        workflows.push(created);
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            status: 'ok',
            workflow: created,
            schedule: created,
          }),
        });
        return;
      }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          status: 'ok',
          workflow: workflows[0],
          schedule: workflows[0],
        }),
      });
      return;
    }
    if (url.includes('/api/devices')) {
      if (opts?.devicesFail) {
        await route.fulfill({
          status: 503,
          contentType: 'application/json',
          body: JSON.stringify({ detail: 'devices unavailable' }),
        });
        return;
      }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([
          { device_id: 'android_x', name: 'S21', connected: true },
        ]),
      });
      return;
    }
    if (url.includes('/api/dating/run-counts')) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ counts: { 'com.bumble.app': 20 }, modes: {}, like_caps: {} }),
      });
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ status: 'ok' }),
    });
  });
}

async function shot(page: import('@playwright/test').Page, name: string) {
  const project = test.info().project.name;
  const file = path.join(outDir, `${project}-workflows-${name}.png`);
  await page.screenshot({ path: file, fullPage: true });
  try {
    const art = path.join(
      '/opt/cursor/artifacts',
      `${project}-workflows-${name}.png`
    );
    await page.screenshot({ path: art, fullPage: true });
  } catch {
    /* optional */
  }
}

test.describe('Workflows', () => {
  test('list, save flow, run or schedule choice', async ({ page }) => {
    await auth(page);
    await mockApis(page);

    await page.goto('/schedules');
    await expect(page).toHaveURL(/\/workflows/);

    await expect(page.getByTestId('workflows-page')).toBeVisible({ timeout: 15000 });
    await expect(page.getByTestId('workflows-page').getByRole('heading', { name: 'Workflows', exact: true })).toBeVisible();
    await expect(page.getByTestId('dating-workflows')).toBeVisible();
    await expect(page.getByText('Evening Bumble')).toBeVisible();
    await expect(page.getByText(/Steps:/)).toBeVisible();
    await expect(page.getByText(/Next:/)).toBeVisible();
    await shot(page, '01-list');

    // Coming soon apps are hidden (same DATING_APP_GROUPS source as Dating page)
    await expect(page.getByTestId('workflow-app-com.bumble.app')).toBeVisible();
    await expect(page.getByTestId('workflow-app-enterprises.dating.boo')).toBeVisible();
    await expect(page.getByTestId('workflow-app-com.tinder')).toHaveCount(0);
    await expect(page.getByTestId('workflow-app-com.affinityapps.blk')).toHaveCount(0);
    await expect(page.getByTestId('workflow-app-com.takimi.android')).toHaveCount(0);
    await expect(page.getByTestId('workflow-app-social.breeze.breeze_app')).toHaveCount(0);
    await expect(page.getByText('Coming soon')).toHaveCount(0);
    await shot(page, '05-supported-apps-only');

    await page.getByTestId('workflow-app-com.bumble.app').check();
    await expect(page.getByTestId('workflow-save-as')).toBeVisible();
    await page.getByTestId('workflow-save-as').click();
    await expect(page.getByTestId('workflow-save-flow')).toBeVisible();
    await page.getByTestId('workflow-name').fill('Morning likes');
    await shot(page, '02-save-flow');

    await expect(page.getByTestId('workflow-save')).toBeEnabled();
    await expect(page.getByTestId('workflow-save-hint')).toContainText(
      'Optional: pick Run or Schedule'
    );
    await expect(page.getByTestId('workflow-choice-selected')).toContainText(
      'save only'
    );

    await page.getByTestId('workflow-choice-run').click();
    await expect(page.getByTestId('workflow-choice-run')).toHaveAttribute(
      'aria-pressed',
      'true'
    );
    await expect(page.getByTestId('workflow-choice-selected')).toContainText(
      'Selected: Run once'
    );
    await expect(page.getByTestId('workflow-run-options')).toBeVisible();
    await expect(page.getByTestId('workflow-run-now')).toBeVisible();
    await expect(page.getByTestId('workflow-run-later')).toBeVisible();
    await shot(page, '03-run-choice');

    await page.getByTestId('workflow-choice-schedule').click();
    await expect(page.getByTestId('workflow-choice-schedule')).toHaveAttribute(
      'aria-pressed',
      'true'
    );
    await expect(page.getByTestId('workflow-choice-selected')).toContainText(
      'Selected: Schedule'
    );
    await expect(page.getByTestId('workflow-schedule-options')).toBeVisible();
    await expect(page.getByTestId('workflow-time')).toBeVisible();
    await shot(page, '04-schedule-choice');
  });

  test('can save a second workflow with neither Run nor Schedule', async ({
    page,
  }) => {
    let runPosted = false;
    await auth(page);
    await mockApis(page, {
      workflows: [
        {
          id: 'wf_free',
          name: 'Free Apps',
          enabled: true,
          run_mode: 'schedule',
          items: [
            { app: 'com.facebook.katana', runs: 1, count: 5 },
            { app: 'co.yellw.yellowapp', runs: 1, count: 5 },
          ],
          time: '20:00',
          days: [],
          dry_run: false,
          device_id: 'android_x',
          next_run_label: 'Tonight 20:00 London',
          steps_label: 'Facebook then Yubo',
          live: { status: 'idle', step_index: 0, step_total: 2, apps: [] },
        },
      ],
    });
    await page.route('**/api/dating/workflows/**/run', async (route) => {
      runPosted = true;
      await route.fulfill({
        status: 500,
        contentType: 'application/json',
        body: JSON.stringify({ detail: 'should not run' }),
      });
    });

    await page.goto('/workflows');
    await expect(page.getByTestId('workflows-page')).toBeVisible({
      timeout: 15000,
    });
    await expect(page.getByText('Free Apps')).toBeVisible();
    await expect(page.getByTestId('workflow-picker')).toBeVisible();

    await page.getByTestId('workflow-app-com.bumble.app').check();
    await page.getByTestId('workflow-app-com.badoo.mobile').check();
    await page.getByTestId('workflow-save-as').click();
    await expect(page.getByTestId('workflow-save-flow')).toBeVisible();
    await page.getByTestId('workflow-name').fill('Best Apps');
    await expect(page.getByTestId('workflow-save')).toBeEnabled();
    await expect(page.getByTestId('workflow-choice-run')).toHaveAttribute(
      'aria-pressed',
      'false'
    );
    await expect(page.getByTestId('workflow-choice-schedule')).toHaveAttribute(
      'aria-pressed',
      'false'
    );
    await expect(page.getByTestId('workflow-choice-selected')).toContainText(
      'save only'
    );
    await page.getByTestId('workflow-save').click();

    await expect(page.getByTestId('workflow-save-flow')).toHaveCount(0);
    await expect(page.getByTestId('workflow-error')).toHaveCount(0);
    await expect(page.getByText('Free Apps')).toBeVisible();
    await expect(page.getByText('Best Apps')).toBeVisible();
    await expect(page.getByTestId('workflow-row-wf_created_1')).toContainText(
      'Next: not scheduled'
    );
    expect(runPosted).toBe(false);
    await expect(page.getByTestId('workflow-picker')).toBeVisible();
    await shot(page, '09-second-save');
  });

  test('live running card shows current app and progress', async ({ page }) => {
    await auth(page);
    await mockApis(page, { workflows: [freeAppsWorkflow()] });

    await page.goto('/workflows');
    await expect(page.getByTestId('workflows-page')).toBeVisible({ timeout: 15000 });
    await expect(page.getByText('Free Apps')).toBeVisible();
    const live = page.getByTestId('workflow-live-wf_free');
    await expect(live).toBeVisible();
    await expect(live).toContainText('Running');
    await expect(live).toContainText('Yubo');
    await expect(live).toContainText('step 2 of 4');
    const apps = page.getByTestId('workflow-apps-wf_free');
    await expect(apps).toContainText('Facebook 5/5 done');
    await expect(apps).toContainText('Yubo running 3/5');
    await expect(apps).toContainText('Badoo waiting');
    await expect(apps).not.toContainText('p50');
    await expect(apps).not.toContainText('daily cap');
    await shot(page, '06-live-running');
  });

  test('completed card shows short per-app lines without noise', async ({ page }) => {
    const messyFb =
      'Facebook Dating first-contact finished 10/10 (daily cap 50) (facebook_dating_fixed_first_contact_no_llm_handoff) · p50=2286ms p95=3219ms';
    const messyYubo =
      'Yubo first-contact finished 5/5 (daily cap 50) (yubo_fixed_first_contact_no_llm_handoff) · p50=900ms p95=1100ms';
    await auth(page);
    await mockApis(page, {
      workflows: [
        freeAppsWorkflow({
          session_id: 'task_done1',
          status: 'completed',
          current_app: null,
          current_app_label: null,
          step_index: 4,
          step_total: 4,
          progress: { swipes: 0, messages_sent: 20, failed: 0 },
          apps: [
            {
              app: 'com.facebook.katana',
              label: 'Facebook',
              status: 'completed',
              reason: messyFb,
              progress: { swipes: 0, messages_sent: 10, failed: 0 },
            },
            {
              app: 'co.yellw.yellowapp',
              label: 'Yubo',
              status: 'completed',
              reason: messyYubo,
              progress: { swipes: 0, messages_sent: 5, failed: 0 },
            },
            {
              app: 'com.badoo.mobile',
              label: 'Badoo',
              status: 'failed',
              reason: 'phone offline mid run',
              progress: { swipes: 0, messages_sent: 0, failed: 0 },
            },
            {
              app: 'com.taggedapp',
              label: 'Tagged',
              status: 'completed',
              reason: 'sent 5',
              progress: { swipes: 0, messages_sent: 5, failed: 0 },
            },
          ],
          job_id: null,
          pending_run: false,
        }),
      ],
    });

    await page.goto('/workflows');
    await expect(page.getByTestId('workflows-page')).toBeVisible({ timeout: 15000 });
    const live = page.getByTestId('workflow-live-wf_free');
    await expect(live).toBeVisible();
    await expect(live).toContainText('Completed');
    const apps = page.getByTestId('workflow-apps-wf_free');
    await expect(apps).toContainText('Facebook 10/10 done');
    await expect(apps).toContainText('Yubo 5/5 done');
    await expect(apps).toContainText('Badoo phone offline mid run');
    await expect(apps).toContainText('Tagged 5/5 done');
    await expect(live).not.toContainText('p50');
    await expect(live).not.toContainText('p95');
    await expect(live).not.toContainText('daily cap');
    await expect(live).not.toContainText('no_llm_handoff');
    await expect(live).not.toContainText('facebook_dating_fixed');
    await shot(page, '08-completed-clean');
  });

  test('saved list stays visible when devices fetch fails', async ({ page }) => {
    await auth(page);
    await mockApis(page, {
      devicesFail: true,
      workflows: [freeAppsWorkflow({ status: 'idle', step_index: 0, step_total: 4, apps: [] })],
    });

    await page.goto('/workflows');
    await expect(page.getByTestId('workflows-page')).toBeVisible({ timeout: 15000 });
    await expect(page.getByText('Free Apps')).toBeVisible();
    await expect(page.getByTestId('workflow-empty')).toHaveCount(0);
    await expect(page.getByTestId('workflows-device-hint')).toBeVisible();
    await expect(page.getByTestId('workflows-device-hint')).toContainText(
      'Saved workflows still show'
    );
    await shot(page, '07-list-devices-fail');
  });
});
