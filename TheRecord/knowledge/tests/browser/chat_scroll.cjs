const assert = require('node:assert/strict');
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
(async () => {
  const browser = await chromium.launch({headless:true, ...(process.env.CHAT_BROWSER_CHANNEL ? {channel:process.env.CHAT_BROWSER_CHANNEL} : {})});
  try {
    const context = await browser.newContext({viewport:{width:1100,height:720}});
    await context.addCookies([{name:'sessionid',value:process.env.CHAT_TEST_SESSION,url:new URL('/',process.env.CHAT_TEST_URL).href}]);
    const page = await context.newPage();
    await page.goto(process.env.CHAT_TEST_URL);
    const input = page.getByLabel('Your question',{exact:true});
    const send = page.getByRole('button',{name:'Send question',exact:true});
    const log = page.locator('.conversation');
    await input.focus();
    assert.equal(await input.evaluate(el => getComputedStyle(el).outlineStyle), 'none', 'focus uses the outer composer');
    await page.waitForFunction(() => getComputedStyle(document.querySelector('.composer')).boxShadow.includes('2px'));
    assert.ok(await page.getByText('Your question', {exact:true}).isVisible(), 'composer has a persistent label');
    let before;
    for(let i=0;i<9;i++) {
      await input.fill(`Question ${i+1}`);
      await send.click();
      await page.waitForFunction(n => document.querySelectorAll('[data-turn-id]').length === n,i+1);
      if (i === 0) before = await page.locator('.composer').boundingBox();
    }
    assert.equal(await page.locator('.turn').last().locator('.answer').evaluate(el => getComputedStyle(el).animationName),'message-enter','new replies have a subtle entrance animation');
    const after = await page.locator('.composer').boundingBox();
    assert.ok(Math.abs(before.y-after.y)<2,'composer stays in place as history grows');
    const dimensions = await page.evaluate(() => ({height:innerHeight, doc:document.documentElement.scrollHeight, body:document.body.getBoundingClientRect().toJSON(), shell:document.querySelector('.shell').getBoundingClientRect().toJSON(), main:document.querySelector('main').getBoundingClientRect().toJSON(), log:document.querySelector('.conversation').getBoundingClientRect().toJSON(), y:scrollY}));
    assert.ok(dimensions.doc <= dimensions.height,`history does not grow document: ${JSON.stringify(dimensions)}`);
    assert.equal(await log.evaluate(el => el.scrollHeight > el.clientHeight),true,'conversation has its own overflow');
    assert.equal(await log.getAttribute('tabindex'),'0','scrollable log can be reached by keyboard');
    let release;
    const gate = new Promise(resolve => {release=resolve;});
    await page.route('**/care-profiles/*/chat/',async route => {if(route.request().method()==='POST') await gate; await route.continue();});
    await input.fill('Delayed response');
    await send.click();
    await page.waitForSelector('[data-pending-turn]');
    const beforeReply = await log.evaluate(async el => {
      el.scrollTo({top:0, behavior:'instant'});
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      return el.scrollTop;
    });
    release();
    await page.waitForFunction(() => document.querySelectorAll('[data-turn-id]').length===10);
    const readingPosition = await log.evaluate(el => el.scrollTop);
    assert.ok(beforeReply < 32, 'the test is reading near the top of the conversation');
    assert.ok(Math.abs(beforeReply - readingPosition) <= 3, `incoming reply preserves older-message reading position (scrollTop: ${beforeReply} → ${readingPosition})`);
    await page.unroute('**/care-profiles/*/chat/');
    await page.emulateMedia({reducedMotion:'reduce'});
    await input.fill('Reduced motion');
    await send.click();
    await page.waitForFunction(() => document.querySelectorAll('[data-turn-id]').length===11);
    assert.equal(await page.locator('.turn').last().locator('.answer').evaluate(el => getComputedStyle(el).animationName),'none','reduced-motion disables reply animation');
    await page.screenshot({path:'/tmp/4therecord-fixed-chat.png',fullPage:false});
    for(const viewport of [{width:320,height:560},{width:700,height:400}]) {
      await page.setViewportSize(viewport);
      assert.equal(await page.evaluate(() => document.documentElement.scrollHeight <= innerHeight && document.documentElement.scrollWidth <= innerWidth),true,'small viewport does not scroll the whole document');
      assert.equal(await page.getByRole('heading',{name:'[DEMO] Scrolling',exact:true}).count(),1,'compact layout preserves screen-reader heading navigation');
      assert.equal(await log.evaluate(el => el.clientHeight>30),true,'log remains usable in a short viewport');
      assert.equal(await send.evaluate(el => {const r=el.getBoundingClientRect();return r.top>=0 && r.bottom<=innerHeight;}),true,'Send stays visible');
    }
    await page.setViewportSize({width:320,height:560});
    await page.locator('.profile-name').evaluate(el => {el.textContent = 'W'.repeat(255);});
    assert.equal(await send.evaluate(el => el.getBoundingClientRect().bottom <= innerHeight),true,'a long profile name leaves Send visible');
    console.log('Fixed chat checks passed: bounded log, stable composer, reading position, reduced motion, mobile/short viewport.');
  } finally {await browser.close();}
})().catch(error => {console.error(error);process.exitCode=1;});
