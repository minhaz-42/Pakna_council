import { chromium } from 'playwright';

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage();

  page.on('console', msg => {
    console.log(`[page console] ${msg.type()}: ${msg.text()}`);
  });

  page.on('pageerror', err => {
    console.error('[page error]', err);
  });

  try {
    const url = process.argv[2] || 'http://localhost:8000';
    await page.goto(url, { waitUntil: 'networkidle' });
    // wait a bit for any runtime errors
    await page.waitForTimeout(2000);
  } catch (e) {
    console.error('[goto error]', e);
  }

  await browser.close();
})();
