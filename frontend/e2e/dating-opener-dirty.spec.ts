import { test, expect } from '@playwright/test';
import path from 'path';
import fs from 'fs';

/**
 * Opener library edits must survive the Dating page's ~2.5s poll cycle
 * until Save library, and persist after reload.
 */
const outDir = path.join('..', 'docs', 'ui-screenshots');
const artDir = '/opt/cursor/artifacts';

const ORIGINAL = 'hey how are you';
const EDITED = 'edited opener text that must survive poll and reload';

type Template = {
  id: string;
  text: string;
  bucket: string;
  enabled: boolean;
};

async function mockDating(
  page: import('@playwright/test').Page,
  state: { templates: Template[] }
) {
  await page.route('**/api/**', async (route) => {
    const req = route.request();
    const url = req.url();
    const method = req.method();

    if (url.includes('/api/dating/openers') && method === 'POST') {
      const body = req.postDataJSON() as { templates?: Template[] };
      if (Array.isArray(body.templates)) {
        state.templates = body.templates.map((t) => ({ ...t }));
      }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          status: 'ok',
          library: { templates: state.templates },
          active_ok: true,
        }),
      });
      return;
    }

    if (url.includes('/api/dating/openers')) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          library: { templates: state.templates },
          bucket_now: 'morning',
          bucket_counts: { morning: 1, afternoon: 1, evening: 0, any: 1 },
        }),
      });
      return;
    }

    if (url.includes('/api/dating/config')) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          apps: [
            {
              name: 'Hinge',
              package_name: 'co.hinge.app',
              enabled: true,
              daily_swipe_cap: 50,
              opener_mode: 'templates',
            },
          ],
          persona_prompt: '',
          opener_mode: 'templates',
          speed_preset: 'balanced',
          min_total_messages_per_day: 100,
          max_total_messages_per_day: 500,
          date_flow: {
            reply_persona_prompt:
              'You are Mac. Keep replies warm and genuine. Get to know her.',
            contact_ask_whatsapp_text:
              'Would it be easier to chat on WhatsApp? Totally optional, no pressure either way.',
            contact_ask_snapchat_text:
              'No worries. Would Snapchat be easier instead? Totally optional, only if you like.',
            contact_ask_enabled: true,
            contact_ask_order: ['whatsapp', 'snapchat'],
          },
        }),
      });
      return;
    }

    if (url.includes('/api/dating/status')) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          running: false,
          paused: false,
          current_app: null,
        }),
      });
      return;
    }

    if (url.includes('/api/dating/stats')) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ apps: [], today: { swipes: 0, messages: 0 } }),
      });
      return;
    }

    if (url.includes('/api/dating/run-counts')) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ counts: {}, modes: {}, like_caps: {} }),
      });
      return;
    }

    if (url.includes('/api/devices')) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([]),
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

async function auth(page: import('@playwright/test').Page) {
  await page.addInitScript(() => {
    localStorage.setItem('mobilerun_auth_token', 'visual-preview-token');
    localStorage.setItem('mobilerun_user_email', 'mac@macai.local');
    localStorage.setItem('mobilerun_backend_url', 'http://127.0.0.1:9');
  });
}

async function openAdvanced(page: import('@playwright/test').Page) {
  const adv = page.getByTestId('dating-advanced');
  await expect(adv).toBeVisible({ timeout: 15000 });
  await adv.locator('summary').click();
}

test.describe('Dating opener dirty state', () => {
  test('edit survives poll, save, and reload', async ({ page }, testInfo) => {
    const state = {
      templates: [
        {
          id: 'n01',
          text: ORIGINAL,
          bucket: 'any',
          enabled: true,
        },
        {
          id: 'n02',
          text: 'hello pretty lady',
          bucket: 'any',
          enabled: true,
        },
      ] as Template[],
    };

    await auth(page);
    await mockDating(page, state);
    await page.goto('/dating');
    await expect(page.getByTestId('dating-status-refresh')).toBeVisible({
      timeout: 15000,
    });
    await openAdvanced(page);

    const editor = page.getByTestId('dating-opener-text-n01');
    await expect(editor).toBeVisible();
    await expect(editor).toHaveValue(ORIGINAL);

    await editor.fill(EDITED);
    await expect(editor).toHaveValue(EDITED);

    // Wait past one full poll cycle (page polls every 2.5s).
    await page.waitForTimeout(3500);
    await expect(editor).toHaveValue(EDITED);

    if (testInfo.project.name === 'mobile') {
      fs.mkdirSync(outDir, { recursive: true });
      fs.mkdirSync(artDir, { recursive: true });
      const shot = path.join(outDir, 'mobile-dating-opener-edit-persists.png');
      await page.screenshot({ path: shot, fullPage: true });
      fs.copyFileSync(
        shot,
        path.join(artDir, 'mobile_dating_opener_edit_persists.png')
      );
    }

    await page.getByTestId('dating-opener-save-library').click();
    await expect
      .poll(() => state.templates.find((t) => t.id === 'n01')?.text)
      .toBe(EDITED);

    await page.reload();
    await expect(page.getByTestId('dating-status-refresh')).toBeVisible({
      timeout: 15000,
    });
    await openAdvanced(page);
    await expect(page.getByTestId('dating-opener-text-n01')).toHaveValue(EDITED);

    // Dash-free date-flow wording after reload.
    const wa = page.getByLabel('WhatsApp ask wording');
    await expect(wa).toBeVisible();
    await expect(wa).toHaveValue(/Totally optional, no pressure either way/);
    await expect(wa).not.toHaveValue(/[\u2014\u2013]/);
    const snap = page.getByLabel('Snapchat ask wording');
    await expect(snap).toHaveValue(/No worries\. Would Snapchat/);
    await expect(snap).not.toHaveValue(/[\u2014\u2013]/);

    if (testInfo.project.name === 'mobile') {
      const shot = path.join(outDir, 'mobile-dating-date-flow-no-dashes.png');
      await wa.scrollIntoViewIfNeeded();
      await page.screenshot({ path: shot, fullPage: true });
      fs.copyFileSync(
        shot,
        path.join(artDir, 'mobile_dating_date_flow_no_dashes.png')
      );
    }
  });
});
