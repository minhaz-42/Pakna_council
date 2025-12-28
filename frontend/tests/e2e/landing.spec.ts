import { test, expect } from '@playwright/test';

test.beforeEach(async ({ page }) => {
  // Clear persisted store to ensure a fresh view each run
  await page.goto('/');
  await page.evaluate(() => { localStorage.clear(); sessionStorage.clear(); });
  await page.reload();
});

test('landing page has hero and CTAs', async ({ page }) => {
  await expect(page.getByRole('heading', { name: /pakna council/i })).toBeVisible({ timeout: 10000 });
  await expect(page.getByRole('button', { name: /start.*session/i })).toBeVisible({ timeout: 10000 });
  await expect(page.getByRole('button', { name: /create.*account/i })).toBeVisible({ timeout: 10000 });
});

test('can navigate to register and create account flow', async ({ page }) => {
  const createBtn = page.getByRole('button', { name: /create.*account/i });
  await expect(createBtn).toBeVisible({ timeout: 10000 });
  await createBtn.click({ force: true });
  await expect(page.getByRole('heading', { name: /create council/i })).toBeVisible({ timeout: 10000 });

  // Fill register (use DOM fallback to avoid animation/overlay flakiness)
  await page.waitForSelector('#register-confirm', { timeout: 10000 });
  const didSet = await page.evaluate(({ username, password }) => {
    const u = document.querySelector('#register-username') as HTMLInputElement | null;
    const p = document.querySelector('#register-password') as HTMLInputElement | null;
    const c = document.querySelector('#register-confirm') as HTMLInputElement | null;
    if (!u && !p && !c) return false;
    if (u) { u.value = username; u.dispatchEvent(new Event('input', { bubbles: true })); }
    if (p) { p.value = password; p.dispatchEvent(new Event('input', { bubbles: true })); }
    if (c) { c.value = password; c.dispatchEvent(new Event('input', { bubbles: true })); }
    return true;
  }, { username: 'testuser', password: 'Str0ng!Pass' });

  if (!didSet) {
    // Best-effort fallback to visible fills (will surface errors if inputs are truly missing)
    await page.locator('#register-username').fill('testuser');
    await page.locator('#register-password').fill('Str0ng!Pass');
    await page.locator('#register-confirm').fill('Str0ng!Pass');
  }

  // Submit and expect to land in chat (view changes to chat page)
  await page.getByRole('button', { name: /create council account|create council/i }).click();

  // Since our register is client-side stub, it should redirect to chat view. Check that Send a message block is present
  await expect(page.getByText(/send a message to start the council/i)).toBeVisible();
});
