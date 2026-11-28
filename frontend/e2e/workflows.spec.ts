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
});

async function auth(page: import('@playwright/test').Page) {
  await page.addInitScript(() => {
    localStorage.setItem('mobilerun_auth_token', 'visual-preview-token');
    localStorage.setItem('mobilerun_user_email', 'mac@macai.local');
    localStorage.setItem('mobilerun_backend_url', 'http://127.0.0.1:9');
  });
}

async function mockApis(page: import('@playwright/test').Page) {
  const workflows = [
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
    },
  ];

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

    await page.getByTestId('workflow-choice-run').click();
    await expect(page.getByTestId('workflow-run-options')).toBeVisible();
    await expect(page.getByTestId('workflow-run-now')).toBeVisible();
    await expect(page.getByTestId('workflow-run-later')).toBeVisible();
    await shot(page, '03-run-choice');

    await page.getByTestId('workflow-choice-schedule').click();
    await expect(page.getByTestId('workflow-schedule-options')).toBeVisible();
    await expect(page.getByTestId('workflow-time')).toBeVisible();
    await shot(page, '04-schedule-choice');
  });
});
