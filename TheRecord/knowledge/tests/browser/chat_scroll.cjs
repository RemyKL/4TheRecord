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
    const before = await page.locator('.composer').boundingBox();
    for(let i=0;i<9;i++) {
      await input.fill(`Question ${i+1}`);
      await send.click();
      await page.waitForFunction(n => document.querySelectorAll('[data-turn-id]').length === n,i+1);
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
    await log.evaluate(el => {el.scrollTop=0;});
    release();
    await page.waitForFunction(() => document.querySelectorAll('[data-turn-id]').length===10);
    assert.ok(await log.evaluate(el => el.scrollTop) <= 3,'incoming reply preserves older-message reading position within pixel rounding');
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
      assert.equal(await page.getByRole('heading',{name:'A question at a time.',exact:true}).count(),1,'compact layout preserves screen-reader heading navigation');
      assert.equal(await log.evaluate(el => el.clientHeight>30),true,'log remains usable in a short viewport');
      assert.equal(await send.evaluate(el => {const r=el.getBoundingClientRect();return r.top>=0 && r.bottom<=innerHeight;}),true,'Send stays visible');
    }
    console.log('Fixed chat checks passed: bounded log, stable composer, reading position, reduced motion, mobile/short viewport.');
  } finally {await browser.close();}
})().catch(error => {console.error(error);process.exitCode=1;});
