import { test, expect } from '@playwright/test';

test.beforeEach(async ({ page }) => {
  // Clear persisted store to ensure a fresh view each run
  await page.goto('/');
  await page.evaluate(() => { localStorage.clear(); sessionStorage.clear(); });
  await page.reload();
});

test('landing page has hero and CTAs', async ({ page }) => {
  await expect(page.locator('#hero h1')).toBeVisible({ timeout: 10000 });
  await expect(page.locator('#hero').getByRole('button', { name: /start free trial/i })).toBeVisible({ timeout: 10000 });
  await expect(page.locator('#hero').getByRole('button', { name: /view live demo/i })).toBeVisible({ timeout: 10000 });
});

test('can navigate to register and create account flow', async ({ page }) => {
  const createBtn = page.locator('#hero').getByRole('button', { name: /start free trial/i });
  await expect(createBtn).toBeVisible({ timeout: 10000 });
  await createBtn.click({ force: true });
  await expect(page.getByRole('heading', { name: /create council/i })).toBeVisible({ timeout: 10000 });

  // Fill register with unique username
  await page.waitForSelector('#register-confirm', { timeout: 10000 });
  const uniqueUsername = `e2e_${Date.now()}`;
  await page.locator('#register-username').fill(uniqueUsername);
  await page.locator('#register-password').fill('Str0ng!Pass');
  await page.locator('#register-confirm').fill('Str0ng!Pass');

  // Submit and expect to land in chat (view changes to chat page)
  await expect(page.getByText(/passwords match/i)).toBeVisible({ timeout: 5000 });
  await expect(page.getByText(/strong|very strong|good/i)).toBeVisible({ timeout: 5000 });

  await expect(page.getByRole('button', { name: /create council account|create council/i })).toBeEnabled({ timeout: 10000 });
  await page.getByRole('button', { name: /create council account|create council/i }).click();

  // Since our register is client-side stub, it should redirect to chat view. Check that Send a message block is present
  await expect(page.getByText(/send a message to start the council/i)).toBeVisible({ timeout: 10000 });
});
