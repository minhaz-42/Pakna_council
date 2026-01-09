const { chromium } = require('playwright');

(async () => {
  const browser = await chromium.launch({ headless: true });
  const page = await browser.newPage();

  page.on('console', (msg) => console.log('[PAGE LOG]', msg.text()));
  page.on('pageerror', (err) => console.log('[PAGE ERROR]', err.message));

  try {
    console.log('Navigating to http://127.0.0.1:8000/');
    await page.goto('http://127.0.0.1:8000/', { waitUntil: 'networkidle' });
    await page.waitForTimeout(2000);
    console.log('Capture completed.');
  } catch (e) {
    console.error('Navigation error:', e.message);
  } finally {
    await browser.close();
  }
})();