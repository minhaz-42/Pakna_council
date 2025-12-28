import { test, expect } from '@playwright/test';

test.beforeEach(async ({ page }) => {
  // Clear persisted store before each test
  await page.goto('/');
  await page.evaluate(() => { localStorage.clear(); sessionStorage.clear(); });
  await page.reload();
});

test('sign up then sign in flow (client stub)', async ({ page }) => {
  // Register
  const createBtn = page.getByRole('button', { name: /create.*account/i });
  await expect(createBtn).toBeVisible({ timeout: 10000 });
  await createBtn.click({ force: true });
  await expect(page.getByRole('heading', { name: /create council/i })).toBeVisible({ timeout: 10000 });

  // Populate fields; use DOM-set fallback to avoid flakiness from animations/overlays
  const didSet = await page.evaluate(({ username, password }) => {
    const u = document.querySelector('#register-username') as HTMLInputElement | null;
    const p = document.querySelector('#register-password') as HTMLInputElement | null;
    const c = document.querySelector('#register-confirm') as HTMLInputElement | null;
    if (!u && !p && !c) return false;
    if (u) { u.value = username; u.dispatchEvent(new Event('input', { bubbles: true })); }
    if (p) { p.value = password; p.dispatchEvent(new Event('input', { bubbles: true })); }
    if (c) { c.value = password; c.dispatchEvent(new Event('input', { bubbles: true })); }
    return true;
  }, { username: 'e2euser', password: 'GoodP@ss1' });

  if (!didSet) {
    await page.locator('#register-username').fill('e2euser');
    await page.locator('#register-password').fill('GoodP@ss1');
    await page.locator('#register-confirm').fill('GoodP@ss1');
  }

  await page.getByRole('button', { name: /create council account/i }).click();

  // After stub register, should see chat
  await expect(page.getByText(/send a message to start the council/i)).toBeVisible();

  // Navigate back to landing and sign in
  await page.goto('/');
  await page.getByRole('button', { name: /start session/i }).click();
  await expect(page.getByRole('heading', { name: /welcome back/i })).toBeVisible();
  await page.getByPlaceholder('Username').fill('e2euser');
  await page.getByPlaceholder('Password').fill('GoodP@ss1');
  await page.getByRole('button', { name: /sign in/i }).click();

  await expect(page.getByText(/send a message to start the council/i)).toBeVisible();
});

test('session persists across reload and back button returns to landing', async ({ page }) => {
  // Sign in via the stub
  await page.goto('/');
  await page.getByRole('button', { name: /start session/i }).click();
  await expect(page.getByRole('heading', { name: /welcome back/i })).toBeVisible();
  await page.getByPlaceholder('Username').fill('persistuser');
  await page.getByPlaceholder('Password').fill('GoodP@ss1');
  await page.getByRole('button', { name: /sign in/i }).click();

  // Ensure chat is visible
  await expect(page.getByText(/send a message to start the council/i)).toBeVisible();

  // Reload page, session should persist and remain on chat
  await page.reload();
  await expect(page.getByText(/send a message to start the council/i)).toBeVisible();

  // Back button should be present and navigates to landing
  const backBtn = page.getByRole('button', { name: /back to landing|← back/i });
  await expect(backBtn).toBeVisible();
  await backBtn.click();
  await expect(page.getByRole('button', { name: /start session/i })).toBeVisible();
});
