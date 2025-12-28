import { chromium } from 'playwright';
import fs from 'fs';
import path from 'path';

const url = process.argv[2] || 'http://localhost:5173/';
console.log('Measuring FPS for', url);

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage();
  await page.goto(url, { waitUntil: 'domcontentloaded' });
  // ensure canvas or page is ready
  try {
    await page.waitForSelector('canvas', { timeout: 10000 });
  } catch (e) {
    console.log('No canvas found, still proceeding with fallback measurement');
  }

  // run measurement for 6s
  const perfValue = await page.evaluate(async () => {
    const durationMs = 6000;
    let frames = 0;
    const start = performance.now();
    const endAt = start + durationMs;
    await new Promise((resolve) => {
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
    return { avgFps, frames, durationMs };
  });

  const outDir = path.resolve(process.cwd(), 'frontend', 'test-results', 'perf');
  try { fs.mkdirSync(outDir, { recursive: true }); } catch (e) {}
  const outPath = path.join(outDir, `baseline-main-${Date.now()}.json`);
  fs.writeFileSync(outPath, JSON.stringify(perfValue, null, 2));
  console.log('Captured perf:', perfValue, 'saved to', outPath);
  await browser.close();
})();