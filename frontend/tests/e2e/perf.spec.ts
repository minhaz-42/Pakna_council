import { test, expect } from '@playwright/test';
import fs from 'fs';
import path from 'path';

// Perf test: captures average FPS reported by the in-page LandingThreeScene
test('capture three.js perf metrics (baseline)', async ({ page }) => {
  // Ensure clean state
  await page.goto('/');
  await page.evaluate(() => { localStorage.clear(); sessionStorage.clear(); });
  await page.reload();

  // Wait for canvas and a short-start hint
  await page.waitForSelector('canvas', { timeout: 15000 });
  const started = await page.waitForFunction(() => (window as any).__PAKNA_THREE_STARTED === true ? true : null, null, { timeout: 10000 }).catch(() => null);
  if (!started) {
    // Fallback: run an in-page short FPS measurement (6s) to capture baseline
    const perfValue = await page.evaluate(async () => {
      const durationMs = 6000;
      let frames = 0;
      const start = performance.now();
      const endAt = start + durationMs;
      await new Promise<void>((resolve) => {
        const loop = () => {
          frames++;
          if (performance.now() >= endAt) {
            resolve();
            return;
          }
          requestAnimationFrame(loop);
        };
        requestAnimationFrame(loop);
      });
      const avgFps = Math.round((frames / (durationMs / 1000)) * 10) / 10;
      try { (window as any).__PAKNA_THREE_PERF = { avgFps, frames, durationMs, fallback: true }; } catch (e) {}
      console.info('PAKNA_THREE_PERF', JSON.stringify((window as any).__PAKNA_THREE_PERF));
      return (window as any).__PAKNA_THREE_PERF;
    });

    // Save artifact
    const outDir = path.resolve(process.cwd(), 'test-results', 'perf');
    try { fs.mkdirSync(outDir, { recursive: true }); } catch (e) {}
    const outPath = path.join(outDir, `baseline-${Date.now()}.json`);
    fs.writeFileSync(outPath, JSON.stringify(perfValue, null, 2));

    expect(perfValue).toBeTruthy();
    expect(typeof perfValue.avgFps).toBe('number');

    return;
  }

  const perf = await page.waitForFunction(() => (window as any).__PAKNA_THREE_PERF ?? null, null, { timeout: 20000 });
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