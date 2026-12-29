// SPDX-License-Identifier: Apache-2.0
// node tests/check-start-history.mjs <unpacked offline directory> <Chrome executable>
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';

const {chromium} = createRequire(import.meta.url)('playwright-core');
const [folder, executablePath] = process.argv.slice(2);
assert(folder && executablePath, 'Supply the unpacked offline folder and Chrome path');
const home = pathToFileURL(join(folder,'从这里开始.html')).href;
const browser = await chromium.launch({executablePath, headless:true, chromiumSandbox:true,
  ignoreDefaultArgs:['--disable-back-forward-cache','--disable-ipc-flooding-protection']});
try {
  const context = await browser.newContext({offline:true, reducedMotion:'reduce', viewport:{width:320,height:568}});
  const errors = [];
  context.on('request', r=>{ if (!r.url().startsWith('file:')) errors.push(r.url()); });
  // A pointer visit leaves scroll restoration to the browser even if
  // the page recreates the focused link on a shorter screen.
  const pointer = await context.newPage();
  await pointer.setViewportSize({width:390,height:844});
  await pointer.goto(home);
  await pointer.locator('a[href="Classroom/Lab.html"]').click();
  await pointer.waitForURL('**/Classroom/Lab.html');
  await pointer.setViewportSize({width:844,height:390});
  await pointer.goBack();
  await pointer.waitForURL(home);
  assert.equal(await pointer.evaluate(()=>new Promise(resolve=>
    requestAnimationFrame(()=>requestAnimationFrame(()=>resolve(scrollY))))),0);
  await pointer.close();
  const page = await context.newPage();
  page.setDefaultTimeout(4000);
  page.on('pageerror', e=>errors.push(e.message));
  const key = k=>page.keyboard.press(k);
  const active = async hash=>{
    await page.locator('nav [aria-current=page][href="#'+hash+'"]').waitFor();
    assert.equal(page.url(),home+'#'+hash);
    assert(await page.isVisible('#'+hash));
  };
  const teach = '#teach summary', step = '#tools details:nth-of-type(2) summary';
  const reach = async (selector, backwards=false)=>{
    for (let i=0; i<20; i++) {
      if (await page.locator(selector+':focus').count()) return;
      await key(backwards?'Shift+Tab':'Tab');
    }
    assert.fail('Cannot reach '+selector);
  };
  const restored = async (hash, summary, focus)=>{
    await active(hash);
    assert(await page.locator(summary).evaluate(el=>el.parentElement.open));
    await page.locator(focus+':focus').waitFor();
    await page.waitForFunction(selector=>{
      const r = document.querySelector(selector).getBoundingClientRect();
      return r.top>=0 && r.bottom<=innerHeight;
    },focus);
  };
  await page.goto(home);
  const level = page.locator('.levels button').filter({hasText:'83%'});
  const checkLevel = async ()=>{
    assert.equal(await level.getAttribute('aria-pressed'),'true');
    assert.match(await page.innerText('#answer'),/83%.*26.*6/);
    assert.match(await page.innerText('#sample'),/26.*84%.*6/);
    assert(await page.locator('.bars i:nth-child(26).marked').count());
  };
  const english = page.locator('.quick-en>summary');
  const answers = page.locator('.answers>summary');
  await english.press('Enter');
  await key('Tab');
  assert(await answers.evaluate(el=>el.matches(':focus')));
  await key('Enter');
  await page.reload();
  assert(await answers.evaluate(el=>el.matches(':focus') && el.parentElement.open));
  await key('Shift+Tab');
  await key('Enter');
  await page.reload();
  assert(await english.evaluate(el=>el.matches(':focus') && !el.parentElement.open));
  await key('Enter');
  assert(await page.locator('.answers ol').isHidden(), 'Reopening English should start in practice mode');
  await key('Enter');
  await level.press('Enter');
  await page.reload(); // No intervening focus change after selecting the level.
  await checkLevel();
  await page.locator('a[href="Classroom/00-Start.html"]').press('Enter');
  await page.locator('#minus').press('Enter');
  await page.locator('a[href="Replay.html"]').press('Enter');
  await page.locator('#return-lesson').press('Enter');
  assert.equal(await page.innerText('#threshold'),'84%');
  await page.goBack();
  await page.locator('a[href="Classroom/00-Start.html"]:focus').waitFor();
  await checkLevel();
  // Rotate while away. Returning must reveal the restored keyboard focus.
  const replay = 'a[href="Classroom/Replay.html"]';
  await reach(replay);
  await key('Enter');
  await page.waitForURL('**/Classroom/Replay.html');
  await page.setViewportSize({width:568,height:320});
  await page.goBack();
  await page.waitForFunction(selector=>{
    const a=document.querySelector(selector);
    const r=a.getBoundingClientRect();
    return a===document.activeElement && r.top>=0 && r.bottom<=innerHeight;
  },replay);
  await page.setViewportSize({width:320,height:568});
  await checkLevel();
  await reach('nav a[href="#teach"]',true);
  await key('Enter');
  await active('teach');
  // Refresh the new fragment before the reader focuses anything in its panel.
  await page.reload();
  await active('teach');
  assert.equal(await page.textContent('.levels [aria-pressed=true]'),'83%');
  await reach(teach);
  await key('Enter');
  await reach('nav a[href="#tools"]',true);
  await key('Enter');
  await active('tools');
  await reach(step);
  await key('Enter');
  await page.goBack();
  await active('teach');
  await page.goForward();
  await restored('tools',step,step);
  await key('Tab');
  assert(await page.locator('#tools details:nth-of-type(2) button:focus').count());

  const sums = 'a[href="SHA256SUMS.txt"]';
  await reach(sums);
  await Promise.all([page.waitForURL('**/SHA256SUMS.txt'), key('Enter')]);
  await page.goBack();
  await restored('tools',step,sums);
  await page.reload();
  await restored('tools',step,sums);
  assert.equal(await page.textContent('.levels [aria-pressed=true]'),'83%');
  await reach('nav a[href="#teach"]',true);
  await key('Enter');
  await active('teach');
  const guide = 'a[href="Classroom/Teacher.txt"]';
  await reach(teach);
  if (!await page.locator('#teach details[open]').count()) await key('Enter');
  await reach(guide,true);
  await Promise.all([page.waitForURL('**/Teacher.txt'), key('Enter')]);
  await page.goBack();
  await restored('teach',teach,guide);

  // A cached page may already have received focus before pageshow.
  assert(await page.evaluate(()=>{
    const old = history.state;
    const target = document.querySelector('nav a[href="#tools"]');
    target.focus();
    history.replaceState(old,'');
    window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true}));
    return document.activeElement===target;
  }));

  const openTools = async ()=>{
    // Check the interval before hashchange even when the browser dispatches it immediately.
    await page.evaluate(()=>window.addEventListener('popstate',()=>{
      window.toolsReady = !document.querySelector('#tools').hidden;
    },{once:true}));
    await page.locator('nav a[href="#tools"]').press('Enter');
    await key('Tab');
    assert(await page.evaluate(()=>window.toolsReady));
    assert(await page.locator('#tools a:focus').count());
  };
  // Rapid keyboard review must leave enough navigation quota to change panels.
  await page.evaluate(()=>{
    const replace = history.replaceState.bind(history);
    window.writes = 0;
    history.replaceState = (...args)=>{ window.writes++; return replace(...args); };
  });
  for (let i=0; i<220; i++) await key(i%2 ? 'Shift+Tab' : 'Tab');
  assert(await page.evaluate(()=>window.writes < 100));
  await openTools();
  await active('tools');

  // A viewer may restrict access to history while still supporting local links.
  await page.addInitScript(()=>{
    const denied = ()=>{ throw new DOMException('Unavailable','SecurityError'); };
    Object.defineProperty(history,'state',{get:denied});
    history.replaceState = denied;
  });
  await page.goto(home+'?isolated');
  await openTools();
  await page.locator('nav [aria-current=page][href="#tools"]').waitFor();
  assert.equal(page.url(),home+'?isolated#tools');
  await page.locator(step).press('Enter');
  assert(await page.locator(step).evaluate(el=>el.parentElement.open));
  assert.deepEqual(errors,[]);
  console.log('Offline sections, keyboard focus and local file returns passed.');
} finally {
  await browser.close();
}
