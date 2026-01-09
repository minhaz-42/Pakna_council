import { test, expect } from '@playwright/test';

test('VLM flow: upload image and show SSE tokens', async ({ page }) => {
  // Intercept upload and start endpoints
  await page.route('**/api/vision-council/upload/', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ image_id: 'img-1', url: '/media/test.jpg', is_xray: false, is_dicom: false }),
    });
  });

  await page.route('**/api/vision-council/stream/start/', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ session_id: 's-1', status: 'running' }),
    });
  });

  // Enable the VisionCouncil test hook to simulate SSE events
  await page.addInitScript(() => {
    try {
      // @ts-ignore
      window.__PAKNA_TEST_FAKE_SSE = true;
    } catch {}
  });

  // Visit app
  await page.goto('/app');

  // Click VLM (opens vision view)
  await page.click('button:has-text("VLM")');
  await expect(page).toHaveURL(/\/app/);

  // Upload a file via file input in VisionCouncil
  // Use setInputFiles to avoid filechooser timing issues in some browsers/IDEs
  await page.setInputFiles('input[type="file"]', {
    name: 'test.jpg',
    mimeType: 'image/jpeg',
    buffer: Buffer.from('fakeimg'),
  });

  // Type prompt
  await page.fill('input[placeholder="Enter prompt..."]', 'What is in this image?');
  // wait for UI updates from the simulated SSE events
  await page.waitForFunction(() => {
    // @ts-ignore
    return Array.isArray(window.__PAKNA_TEST_FAKE_SSE) || window.__PAKNA_TEST_FAKE_SSE === true || (window as any).__PAKNA_TEST_FAKE_SSE;
  }, null, { timeout: 5000 });

  // Also assert UI shows tokens in the LLaVA panel
  const llavaStream = page.locator('h4:has-text("LLaVA 7B")').locator('xpath=..').locator('.vision-council-stream');
  await expect(llavaStream).toContainText('foo', { timeout: 2000 });
  await expect(llavaStream).toContainText('bar');

  // Check final synthesis panel
  await expect(page.locator('h4:has-text("Final Synthesis")').locator('..')).toContainText('final');
});
