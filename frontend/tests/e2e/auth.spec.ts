import { test, expect } from '@playwright/test';

test.beforeEach(async ({ page }) => {
  // Clear persisted store before each test
  await page.goto('/');
  await page.evaluate(() => { localStorage.clear(); sessionStorage.clear(); });
  await page.reload();
});

test('sign up then sign in flow (client stub)', async ({ page }) => {
  // Register (hero CTA updated)
  const createBtn = page.locator('#hero').getByRole('button', { name: /start free trial/i });
  await expect(createBtn).toBeVisible({ timeout: 10000 });
  await createBtn.click({ force: true });
  await expect(page.getByRole('heading', { name: /create council/i })).toBeVisible({ timeout: 10000 });

  // Populate fields
  await page.locator('#register-username').fill('e2euser');
  await page.locator('#register-password').fill('GoodP@ss1');
  await page.locator('#register-confirm').fill('GoodP@ss1');

  // Wait for client-side validation (password match & strength) to enable the submit button
  await expect(page.getByText(/passwords match/i)).toBeVisible({ timeout: 5000 });
  await expect(page.getByText(/strong|very strong|good/i)).toBeVisible({ timeout: 5000 });

  await expect(page.getByRole('button', { name: /create council account/i })).toBeEnabled({ timeout: 10000 });
  await page.getByRole('button', { name: /create council account/i }).click();

  // After stub register, should see chat
  await expect(page.getByText(/send a message to start the council/i)).toBeVisible({ timeout: 10000 });

  // Navigate back to landing and sign in
  await page.goto('/');
  await page.getByRole('button', { name: /login/i }).click();
  await expect(page.getByRole('heading', { name: /welcome back/i })).toBeVisible();
  await page.getByPlaceholder('Username').fill('e2euser');
  await page.getByPlaceholder('Password').fill('GoodP@ss1');
  await page.getByRole('button', { name: /sign in/i }).click();

  await expect(page.getByText(/send a message to start the council/i)).toBeVisible();
});

test('session persists across reload and back button returns to landing', async ({ page }) => {
  // Sign in via the stub
  // Use the Login CTA to access the sign-in flow
  await page.goto('/');
  await page.getByRole('button', { name: /login/i }).click();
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
  await expect(page.getByRole('button', { name: /login|start free trial/i })).toBeVisible();
});
