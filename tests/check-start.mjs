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
  // A screen reader's link list and the visible labels must distinguish both starts.
  const workshop = async (view, level=60, goal=5, query='')=>{
    const rules = new RegExp('(?=.*\\b'+level+'%)(?=.*\\b'+goal+'\\s*星).*工坊');
    const link = view.getByRole('link',{name:rules});
    assert(await link.isVisible(),String(rules));
    assert.match((await link.innerText()).replace(/\s+/g,' '),rules);
    assert.equal(await link.getAttribute('href'),'Classroom/Lab.html'+query);
  };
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
    await workshop(page);
    await workshop(page,level,6,'?warmup='+level);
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
  // Reveal only the 83% button if necessary. A locator tap can auto-scroll
  // the result into view and conceal a broken first-screen layout.
  for (const viewport of [{width:390,height:730},{width:320,height:568}]) {
    await page.setViewportSize(viewport);
    await page.goto('about:blank');
    await page.goto(pathToFileURL(join(folder,'从这里开始.html')).href);
    const trial = page.locator('.levels button').filter({hasText:'83%'});
    const [x,y,top] = await trial.evaluate(e=>{
      if (e.getBoundingClientRect().bottom>innerHeight) e.scrollIntoView({block:'nearest',behavior:'instant'});
      const b = e.getBoundingClientRect();
      return [b.x+b.width/2,b.y+b.height/2,scrollY];
    });
    if(viewport.width===390)assert.equal(top,0,'The 83% control should fit the first phone viewport');
    await page.touchscreen.tap(x,y);
    assert.equal(await answer.textContent(),'83% · 第 26 秒集齐 6 星');
    assert.equal(await page.evaluate(()=>scrollY),top);
    const result = await answer.boundingBox(), button = await trial.boundingBox();
    assert(result.y>=0 && result.y+result.height<=button.y && button.y+button.height<=viewport.height,
      viewport.width+'px: expected visible result above button, got result at '+result.y+', button at '+button.y);
    if (viewport.width===390) assert(await answer.evaluate(e=>
      e.offsetHeight<1.5*parseFloat(getComputedStyle(e).lineHeight)), 'The 83% result should fit one line');
  }
  // The English guide must also work in a local viewer with scripts disabled.
  const plain = await browser.newPage({offline:true, javaScriptEnabled:false, colorScheme:'dark',
    viewport:{width:320,height:568}});
  await plain.goto(pathToFileURL(join(folder,'从这里开始.html')).href);
  await workshop(plain);
  assert.equal(await plain.getByRole('link',{name:/工坊/}).count(),1);
  const english = plain.locator('details[lang=en]>summary');
  assert.equal((await english.innerText()).trim(),'English');
  const top = (await plain.locator('.scene').boundingBox()).y;
  await english.press('Enter');
  assert(await plain.locator('details[lang=en][open]').isVisible());
  const answers = plain.locator('.answers');
  const hint = plain.locator('.guide noscript p');
  assert(await hint.isVisible());
  assert.match(await hint.innerText(),/Enable JavaScript/);
  assert(await answers.locator('ol').isHidden());
  assert(!/81%|84%|不能得星/.test(await plain.locator('.guide').innerText()));
  await plain.keyboard.press('Tab');
  assert(await answers.locator('summary:focus').count());
  await plain.keyboard.press('Enter');
  assert.equal(await answers.locator('li:visible').count(),3);
  assert.match(await answers.innerText(),/不能得星/);
  await plain.keyboard.press('Space');
  assert(await answers.locator('ol').isHidden());
  await plain.keyboard.press('Shift+Tab');
  assert(await plain.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await plain.keyboard.press('Space');
  assert.equal((await plain.locator('.scene').boundingBox()).y,top);
  // A copied start page should still explain what to unpack with English folded.
  const help = await plain.locator('#play').innerText();
  assert.match(help,/解压.*Classroom/);
  assert.match(help,/ZIP.*Classroom/i);
  // Simulate the header text enlarged independently of rem-based layout.
  await plain.locator('.brand small, .status, nav a, .quick-en>summary').evaluateAll(els=>{
    for (const el of els) el.style.fontSize='24px';
  });
  for (const width of [320,390,741,1280]) {
    await plain.setViewportSize({width,height:720});
    assert(await english.evaluate(el=>{
      const a=el.getBoundingClientRect();
      return [...document.querySelectorAll('.mark, .brand small, nav')].every(node=>{
        const b=node.getBoundingClientRect();
        return a.left>=b.right || a.right<=b.left || a.top>=b.bottom || a.bottom<=b.top;
      });
    }), width+'px: English must not cover the brand or navigation');
  }
  await plain.close();
  assert.deepEqual(errors,[]);
  console.log('Start navigation, history, trial and forced colors OK');
} finally {
  await browser.close();
}
