import { test, expect } from '@playwright/test';
import fs from 'fs';
import path from 'path';

// Perf test: captures average FPS reported by the in-page LandingThreeScene
test('capture three.js perf metrics (baseline)', async ({ page }) => {
  // Ensure clean state
  await page.goto('/');
  await page.evaluate(() => { localStorage.clear(); sessionStorage.clear(); });
  await page.reload();

  // Wait up to 12s for the in-page perf measurement to appear
  const perf = await page.waitForFunction(() => (window as any).__PAKNA_THREE_PERF ?? null, null, { timeout: 12000 });
  const perfValue = await perf.jsonValue();

  // Save artifact
  const outDir = path.resolve(process.cwd(), 'test-results', 'perf');
  try { fs.mkdirSync(outDir, { recursive: true }); } catch (e) {}
  const outPath = path.join(outDir, `baseline-${Date.now()}.json`);
  fs.writeFileSync(outPath, JSON.stringify(perfValue, null, 2));

  // Basic assertion that we captured metrics
  expect(perfValue).toBeTruthy();
  expect(typeof perfValue.avgFps).toBe('number');
});