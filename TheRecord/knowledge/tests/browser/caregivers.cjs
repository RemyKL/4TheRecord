// Optional browser integration check, invoked by accounts/tests/test_caregiver_browser.py.
const assert = require('node:assert/strict');
const path = require('node:path');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');

const base = process.env.BASE_URL;
const password = 'a-Long-synthetic-passphrase-91';
const shot = async (page, name) => (await page.waitForTimeout(400), page.screenshot({path: path.join(process.env.SCREENSHOT_DIR, `${name}.png`), fullPage: true}));

async function register(browser, username, name, kind) {
  const context = await browser.newContext({viewport: {width: 1100, height: 900}});
  const page = await context.newPage();
  await page.goto(`${base}/`);
  await page.getByRole('link', {name: 'Create account'}).first().click();
  await page.getByRole('link', {name: `Sign up as a ${kind}`}).click();
  if (kind === 'patient') await page.getByLabel('Your name').fill(name);
  await page.getByLabel('Username').fill(username);
  await page.getByLabel(/^Password:?$/).fill(password);
  await page.getByLabel('Password confirmation').fill(password);
  await page.getByRole('button', {name: 'Create account'}).click();
  await page.waitForURL(`${base}/`);
  if (kind === 'patient') {
    assert.equal(await page.locator('.home-profile').textContent(), name, `${username} sees own profile`);
  } else {
    assert.ok(await page.getByText('No one has shared a care profile with you yet.').isVisible(), `${username} has no profile`);
    assert.equal(await page.getByRole('link', {name: 'Caregivers'}).count(), 0, 'caregiver nav has no Caregivers link');
  }
  return page;
}

(async () => {
  const browser = await chromium.launch({headless: true, ...(process.env.CHAT_BROWSER_CHANNEL ? {channel: process.env.CHAT_BROWSER_CHANNEL} : {})});
  try {
    const owner = await register(browser, 'rosa-owner', 'Rosa Synthetic', 'patient');
    const carer = await register(browser, 'carl-carer', null, 'caregiver');
    const ownerChat = await owner.getByRole('link', {name: /Ask a question/}).getAttribute('href');

    // Before a grant, the caregiver is refused.
    let response = await carer.goto(base + ownerChat);
    assert.equal(response.status(), 403, 'caregiver refused before grant');
    assert.equal(await carer.getByText('Rosa Synthetic').count(), 0, 'no profile name leaked');

    // Owner grants access from the Caregivers page.
    await owner.getByRole('link', {name: 'Caregivers'}).click();
    await owner.getByLabel("Caregiver's username").fill('nobody-here');
    await owner.getByRole('button', {name: 'Give access'}).click();
    assert.ok(await owner.getByText('No registered user has that username').isVisible(), 'unknown user rejected');
    await owner.getByLabel("Caregiver's username").fill('carl-carer');
    await owner.getByRole('button', {name: 'Give access'}).click();
    assert.ok(await owner.getByText('carl-carer can now use your care profile.').isVisible());
    assert.ok(await owner.getByRole('button', {name: 'Remove access for carl-carer'}).isVisible());
    await shot(owner, '1-owner-granted');

    // Caregiver finds the shared profile on their home page and chats with the (stubbed) chatbot.
    await carer.goto(`${base}/`);
    assert.ok(await carer.locator('#main').getByText('Rosa Synthetic', {exact: true}).isVisible(), 'shared profile listed');
    assert.ok(await carer.getByRole('region', {name: 'Selected patient'}).getByText('Rosa Synthetic').isVisible(), 'only shared patient is selected');
    await shot(carer, '2-caregiver-shared-with-you');
    await carer.getByRole('link', {name: /Ask a question.*Rosa Synthetic/}).click();
    await carer.waitForURL(base + ownerChat);
    await carer.getByLabel('Your question').fill('When is the follow-up?');
    await carer.getByRole('button', {name: 'Send question'}).click();
    await carer.locator('article.turn[data-success="true"]').waitFor();
    assert.ok(await carer.getByText('The follow-up is November 18 at 10 AM.').isVisible(), 'chat answer shown');
    await shot(carer, '3-caregiver-chat');

    // Caregiver uploads to the shared profile and sees the preview.
    await carer.goto(`${base}/documents/`);
    assert.ok(await carer.getByText('Uploading to Rosa Synthetic').isVisible(), 'upload names the selected patient');
    await carer.getByLabel('PDF document').setInputFiles(process.env.UPLOAD_PDF);
    await carer.getByRole('button', {name: 'Upload'}).click();
    await carer.getByText('Uploaded "visit-note" to Rosa Synthetic.').waitFor();
    assert.ok(await carer.getByText(/November 18 at 10 AM/).first().isVisible(), 'upload preview shown');
    await shot(carer, '4-caregiver-upload-preview');

    // Caregiver goes back to the open chat; owner revokes meanwhile.
    await carer.goto(base + ownerChat);
    await owner.reload();
    await owner.getByRole('button', {name: 'Remove access for carl-carer'}).click();
    assert.ok(await owner.getByText('carl-carer no longer has access to your care profile.').isVisible());
    assert.ok(await owner.getByText('No one else has access to your care profile.').isVisible());
    await shot(owner, '5-owner-revoked');

    // The caregiver's very next request (from the already-open chat page) is refused in the conversation.
    await carer.getByLabel('Your question').fill('Any update?');
    await carer.getByRole('button', {name: 'Send question'}).click();
    await carer.locator('article.turn[data-success="false"]').waitFor();
    assert.ok(await carer.getByText('You no longer have access to this care profile.').isVisible(), 'revocation explained in chat');
    await shot(carer, '6-caregiver-chat-after-revoke');

    response = await carer.reload();
    assert.equal(response.status(), 403, 'chat page refused after revoke');
    await shot(carer, '7-caregiver-reload-after-revoke');

    await carer.goto(`${base}/documents/`);
    assert.equal(await carer.getByText(/November 18 at 10 AM/).count(), 0, 'upload preview hidden after revoke');
    assert.equal(await carer.getByText(/Uploading to/).count(), 0, 'no profile offered for upload after revoke');
    assert.ok(await carer.getByText(/No one has shared a care profile with you, so/).isVisible());
    await carer.goto(`${base}/`);
    assert.ok(await carer.getByText('No one has shared a care profile with you yet.').isVisible());

    // Owner still has their chatbot.
    await owner.goto(base + ownerChat);
    assert.ok(await owner.locator('.profile-name').getByText('Rosa Synthetic').isVisible(), 'owner keeps access');

    // 320px reflow on the caregivers page.
    await owner.setViewportSize({width: 320, height: 800});
    await owner.goto(`${base}/accounts/caregivers/`);
    const overflow = await owner.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    assert.ok(overflow <= 0, `no horizontal scroll at 320px (overflow ${overflow}px)`);
    await shot(owner, '8-owner-caregivers-320px');
    console.log('caregiver browser flow passed');
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exit(1); });
