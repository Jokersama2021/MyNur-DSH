// SPDX-License-Identifier: Apache-2.0
// node tests/check-start.mjs <directory containing 从这里开始.html> <Chrome executable>
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';

const {chromium} = createRequire(import.meta.url)('playwright-core');
const [folder, executablePath] = process.argv.slice(2);
assert(folder && executablePath, 'Supply the start directory and Chrome path');
const browser = await chromium.launch({executablePath, headless:true, chromiumSandbox:true});
try {
  const page = await browser.newPage({offline:true, reducedMotion:'reduce', hasTouch:true,
    viewport:{width:320,height:568}, forcedColors:'active'});
  page.setDefaultTimeout(4000);
  const errors = [];
  page.on('pageerror', e=>errors.push(e.message));
  page.on('request', r=>{ if (!/^(file|about|data):/.test(r.url())) errors.push('External request'); });
  await page.goto(pathToFileURL(join(folder,'从这里开始.html')).href);
  const key = k=>page.keyboard.press(k);
  const tab = id=>page.locator('nav a[href="#'+id+'"]');
  const check = async id=>{
    await page.waitForFunction(id=>document.querySelector('nav [aria-current=page]')?.hash==='#'+id,id);
    assert.deepEqual(await page.locator('main > section:visible').evaluateAll(es=>es.map(e=>e.id)),[id]);
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),id);
  };
  await check('play');
  assert(await page.evaluate(()=>matchMedia('(forced-colors:active)').matches));
  await key('Tab');
  for (const id of ['play','teach','tools']) {
    assert(await tab(id).evaluate(e=>e.matches(':focus-visible')),id);
    await key('Enter');
    await check(id);
    await key('Tab');
    if (id!=='play') assert(await page.locator('#'+id+' a:focus').count());
    if (id==='teach') await key('Shift+Tab');
  }
  const summary = page.locator('#tools summary').last();
  await summary.press('Space');
  assert(await summary.evaluate(e=>e.matches(':focus-visible') && e.parentElement.open));
  await check('tools');
  await page.reload();
  await check('tools');
  await page.goBack();
  await check('teach');
  await page.goForward();
  await check('tools');
  await tab('play').tap();
  await check('play');
  await page.waitForFunction(()=>scrollY===0);
  const historySize = await page.evaluate(()=>history.length);
  for (let n=0;n<2;n++) {
    assert(await page.evaluate(()=>{scrollTo(0,50); return scrollY>0;}));
    await tab('play').tap();
    await page.waitForFunction(()=>scrollY===0);
    assert.equal(await page.evaluate(()=>history.length),historySize);
  }
  const sample = page.locator('#sample');
  const checkSample = async (tick,score,hit)=>{
    assert.equal(await page.locator('.bars .marked').count(),1);
    const bar = page.locator('.bars i').nth(tick-1);
    assert(await bar.evaluate((e,hit)=>e.matches('.marked') && e.matches('.hit')===hit &&
      parseFloat(getComputedStyle(e,'::before').borderBottomWidth)>0,hit));
    assert((await sample.textContent()).includes('第 '+tick+' 秒 · '+score+'%'));
    assert.match(await sample.textContent(),hit?/第 6 星/:/未达标/);
    const b = await bar.boundingBox(), label = await sample.boundingBox();
    const caption = await page.locator('.try figcaption').boundingBox();
    assert(label.y>=b.y+b.height && label.y+label.height<=caption.y);
    assert(b.x+b.width/2>=label.x && b.x+b.width/2<=label.x+label.width);
  };
  const answer = page.locator('#answer[role=status][aria-atomic=true]');
  assert.equal(await answer.textContent(),'84% · 最多 5 星，还差 1 星');
  await answer.evaluate(e=>{
    window.updates = 0;
    new MutationObserver(records=>window.updates+=records.length).observe(e,{childList:true,subtree:true,characterData:true});
  });
  await page.locator('.levels button').last().focus();
  for (const [level,result,hits,tick,score] of [
    [84,'最多 5 星，还差 1 星',5,21,83.4],[83,'第 26 秒集齐 6 星',6,26,84],[81,'第 23 秒集齐 6 星',6,23,82.2]
  ]) {
    await key('Space');
    await key('Enter');
    const selected = page.locator('.levels button[aria-pressed=true]');
    assert.equal(await selected.textContent(),level+'%');
    assert(await selected.evaluate(e=>e.matches(':focus-visible') && parseFloat(getComputedStyle(e).outlineWidth)>=2));
    assert.equal(await answer.textContent(),level+'% · '+result);
    assert.equal(await page.locator('.stars .lit').count(),hits);
    assert.equal(await page.locator('.bars .hit').count(),hits);
    await checkSample(tick,score,hits===6);
    if (level!==81) await key('Shift+Tab');
  }
  assert.equal(await page.evaluate(()=>window.updates),2);
  await check('play');
  const large = await page.addStyleTag({content:'.try,.try *{font-size:max(24px,1em)!important}'});
  await page.locator('.levels button').last().click();
  await checkSample(21,83.4,false);
  await check('play');
  await large.evaluate(e=>e.remove());
  await page.setViewportSize({width:1366,height:768});
  await page.emulateMedia({forcedColors:'none'});
  await page.locator('.levels button').first().click();
  await checkSample(23,82.2,true);
  await check('play');
  assert.deepEqual(errors,[]);
  console.log('Start navigation, history, trial and forced colors OK');
} finally {
  await browser.close();
}
