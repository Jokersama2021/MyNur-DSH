// SPDX-License-Identifier: Apache-2.0
// node tests/check-copy.mjs <directory containing 从这里开始.html> <Chrome executable>
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';

const {chromium} = createRequire(import.meta.url)('playwright-core');
const [folder, executablePath] = process.argv.slice(2);
assert(folder && executablePath, 'Supply the start directory and Chrome path');
const browser = await chromium.launch({executablePath, headless:true, chromiumSandbox:true});
try {
  const errors = [];
  const url = pathToFileURL(join(folder,'从这里开始.html')).href+'#tools';
  const open = async mode=>{
    const page = await browser.newPage({offline:true, javaScriptEnabled:mode!=='off',
      viewport:{width:320,height:568}, reducedMotion:'reduce', forcedColors:'active'});
    page.setDefaultTimeout(4000);
    page.on('pageerror', e=>errors.push(e.message));
    page.on('request', r=>{ if (!/^(file|about|data):/.test(r.url())) errors.push('External request'); });
    await page.addInitScript(mode=>{
      // Never exercise the OS clipboard, including legacy fallbacks.
      document.execCommand = ()=>false;
      window.addEventListener('copy',e=>e.preventDefault(),true);
      window.writes = [];
      const writeText = async text=>{
        writes.push(text);
        if (mode==='reject') throw new DOMException('Denied','NotAllowedError');
        if (mode==='late' && writes.length===1) await new Promise((_,reject)=>{
          window.deny = ()=>reject(new DOMException('Late','NotAllowedError'));
        });
      };
      Object.defineProperty(Navigator.prototype,'clipboard',{value:mode==='missing'?undefined:{writeText}});
    },mode);
    const session = await page.context().newCDPSession(page);
    await session.send('Page.setFontSizes',{fontSizes:{standard:24,fixed:24}});
    await page.goto(url);
    assert.equal(await page.locator('#tools pre').count(),4);
    assert.equal(await page.locator('.copy').count(),mode==='off'?0:4);
    if (mode!=='off') assert.deepEqual(await page.evaluate(()=>window.writes),[]);
    return page;
  };

  const page = await open('success');
  const expected = await page.locator('#tools pre').allTextContents();
  const writes = [];
  for (const [i,group] of (await page.locator('#tools details').all()).entries()) {
    const summary = group.locator('summary');
    await summary.focus();
    if (!await group.evaluate(e=>e.open)) await page.keyboard.press('Space');
    await page.keyboard.press('Tab');
    const button = group.locator('button.copy');
    assert(await button.evaluate(e=>e.matches(':focus-visible') &&
      document.getElementById(e.getAttribute('aria-controls'))===e.closest('details').querySelector('pre')));
    assert.match(await button.innerText(),expected[i].startsWith('python ')?/复制命令/:/复制请求/);
    for (const key of ['Enter','Space']) {
      await page.keyboard.press(key);
      writes.push(expected[i]);
      assert.deepEqual(await page.evaluate(()=>window.writes),writes);
      assert(await button.evaluate(e=>e===document.activeElement));
    }
    assert.match(await page.locator('#tools').innerText(),/已复制/);
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  }
  await page.close();


  for (const mode of ['reject','missing']) {
    const p = await open(mode);
    await p.locator('#tools summary').first().focus();
    for (const [i,group] of (await p.locator('#tools details').all()).entries()) {
      if (i) {
        await p.keyboard.press('Tab');
        await p.keyboard.press('Space');
      }
      await p.keyboard.press('Tab');
      await p.keyboard.press('Enter');
      assert.deepEqual(await p.evaluate(()=>window.writes),mode==='reject'?expected.slice(0,i+1):[]);
      assert.equal(await p.evaluate(()=>String(getSelection())),expected[i]);
      assert(await group.locator('button.copy').evaluate(e=>document.activeElement===e));
      const feedback = group.locator('[role=status]');
      assert.match(await feedback.innerText(),/已选中/);
      assert(await feedback.evaluate(e=>{
        const r = e.getBoundingClientRect();
        return r.top>=-1 && r.bottom<=innerHeight+1;
      }),mode+' feedback '+i);
    }
    await p.close();
  }

  for (const action of ['another','select','close','switch','pending','reopen']) {
    const p = await open('late');
    const group = p.locator('#tools details').first();
    await group.locator('.copy').press('Enter');
    if (action==='another') {
      await p.locator('#tools summary').nth(1).press('Space');
      await p.locator('button.copy').nth(1).press('Enter');
    } else if (action==='select') {
      await group.locator('p').first().evaluate(e=>getSelection().selectAllChildren(e));
    } else if (action==='close') {
      await group.locator('summary').press('Space');
    } else if (action==='reopen') {
      await group.evaluate(el=>{el.open=false;el.open=true});
    } else if (action==='pending') {
      // Settle the request between popstate and the later hashchange.
      await p.evaluate(()=>{
        history.pushState(null,'','#teach');
        dispatchEvent(new PopStateEvent('popstate'));
      });
      assert(await p.locator('#teach').isVisible());
    } else {
      await p.locator('nav a[href="#teach"]').press('Enter');
      await p.locator('#teach').waitFor();
    }
    const selection = await p.evaluate(()=>String(getSelection()));
    if (action==='select') assert(selection);
    await p.evaluate(()=>window.deny());
    assert.equal(await p.evaluate(()=>String(getSelection())),selection);
    if (action==='another') {
      assert.deepEqual(await p.evaluate(()=>window.writes),expected.slice(0,2));
      assert(await p.locator('button.copy').nth(1).evaluate(e=>document.activeElement===e));
      assert.match(await p.locator('#tools').innerText(),/已复制/);
    }
    if (action!=='select') assert.equal(await group.locator('[role=status]').textContent(),'',action);
    await p.close();
  }
  await open('off');
  assert.deepEqual(errors,[]);
  console.log('Offline command and request copying OK');
} finally {
  await browser.close();
}
