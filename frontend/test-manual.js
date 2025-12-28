const { test, expect } = require('@playwright/test');

test('manual test', async ({ page, browser }) => {
  await page.goto('http://localhost:4173/');
  
  // Wait for landing to load
  await page.waitForTimeout(2000);
  
  // Get all buttons
  const buttons = await page.getByRole('button').all();
  console.log(`Found ${buttons.count()} buttons`);
  
  for (let btn of buttons) {
    const text = await btn.textContent();
    const enabled = await btn.isEnabled();
    console.log(`Button: "${text.trim()}" - Enabled: ${enabled}`);
  }
  
  // Try to find and click start session
  const startBtn = page.getByRole('button', { name: /start session/i });
  const visible = await startBtn.isVisible().catch(() => false);
  console.log(`Start Session button visible: ${visible}`);
  
  if (visible) {
    await startBtn.click().catch(e => console.log(`Click failed: ${e.message}`));
  }
});
