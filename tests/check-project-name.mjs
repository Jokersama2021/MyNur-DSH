// SPDX-License-Identifier: Apache-2.0
// node tests/check-project-name.mjs <unpacked offline directory> <Chrome executable>
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';

const {chromium} = createRequire(import.meta.url)('playwright-core');
const [folder, executablePath] = process.argv.slice(2);
const browser = await chromium.launch({executablePath, headless:true, chromiumSandbox:true});
try {
  const page = await browser.newPage({offline:true, hasTouch:true, viewport:{width:320,height:568}, reducedMotion:'reduce'});
  page.setDefaultTimeout(4000);
  const errors = [];
  page.on('pageerror',e=>errors.push(e.message));
  await page.addInitScript(()=>{
    document.execCommand = ()=>false;
    window.addEventListener('copy',e=>e.preventDefault(),true);
    window.writes = [];
    Object.defineProperty(Navigator.prototype,'clipboard',{value:{writeText(text){
      writes.push(text);
      if (window.deferNext) return new Promise((resolve,reject)=>{
        window.deferNext = false;
        window.finish = ok=>ok ? resolve() : reject(new DOMException('Denied','NotAllowedError'));
      });
      return Promise.resolve();
    }}});
  });
  await page.goto(pathToFileURL(join(folder,'从这里开始.html')).href+'#tools');
  const field = page.locator('#project-name'), copy = id=>page.locator('.copy[aria-controls="'+id+'"]');
  const group = id=>page.locator('#tools details:has(#'+id+')');
  const toggle = id=>group(id).locator('summary').press('Enter');
  const open = async id=>{ if (!await group(id).evaluate(e=>e.open)) await toggle(id); };
  const texts = ()=>Promise.all(['create','request','verify','inspect'].map(id=>page.textContent('#'+id)));
  const writes = ()=>page.evaluate(()=>window.writes);
  assert.equal(await field.count(),1,'Rebuild with the project name field');
  await open('create');
  assert.equal(await page.getByRole('button',{name:/复制命令.*自检/}).count(),1);
  assert.equal(await page.getByRole('button',{name:/复制命令.*创建游戏/}).count(),1);
  const original = await texts();
  assert.equal(await field.inputValue(),'harbor6');
  const check = async name=>{
    assert.equal(await field.inputValue(),name);
    assert.deepEqual(await texts(),original.map(s=>s.replaceAll('harbor6',name)));
    assert((await group('create').innerText()).includes('我的 作品\\'+name+'\\index.html'));
  };
  // A completed write for an old name must not describe or select the new command.
  for (const [name,ok] of [['harbor7',true],['harbor_7-b',false]]) {
    await page.evaluate(()=>{ window.deferNext = true; });
    await copy('create').press('Enter');
    await field.fill(name);
    await page.evaluate(ok=>finish(ok),ok);
    await check(name);
    assert.equal(await group('create').locator('.copy-row [role=status]').textContent(),'');
    assert(await field.evaluate(e=>e===document.activeElement));
  }
  await page.locator('nav a[href="#teach"]').press('Enter');
  await page.locator('#teach').waitFor();
  await page.goBack();
  await page.locator('#tools').waitFor();
  await open('create');
  await check('harbor_7-b');
  await toggle('create');
  await open('create');
  await copy('create').press('Enter');
  await open('request');
  await copy('request').press('Space');
  const expected = [original[0],original[0].replaceAll('harbor6','harbor7'),
    await page.textContent('#create'),await page.textContent('#request')];
  assert.deepEqual(await writes(),expected);
  for (const valid of ['a'.repeat(40),'com10']) {
    await field.fill(valid);
    await check(valid);
    assert(await copy('create').isEnabled() && await copy('request').isEnabled());
  }
  for (const invalid of ['', 'con', '../harbor6', 'A', 'aux', 'com0', 'a'.repeat(41), 'demo\\index.html']) {
    await field.fill(invalid);
    for (const id of ['create','request']) {
      assert(await copy(id).isHidden() || await copy(id).isDisabled(),id+' '+invalid);
      assert.equal((await page.textContent('#'+id)).trim(),'');
    }
    assert.deepEqual(await writes(),expected);
  }
  await page.locator('#reset-project').press('Enter');
  await check('harbor6');
  assert.deepEqual(await writes(),expected);
  await field.fill('tide8');
  await check('tide8');
  await copy('create').press('Enter');
  assert.deepEqual(await writes(),[...expected,await page.textContent('#create')]);
  // Opening a file can rebuild the document (and its clipboard mock).
  const activate = (locator,touch)=>touch ? locator.tap() : locator.press('Enter');
  for (const touch of [true,false]) {
    for (const name of ['tide_7','../tide']) {
      await field.fill(name);
      const file = touch ? 'SHA256SUMS.txt' : 'Classroom/Teacher.txt';
      if (!touch) await page.locator('nav a[href="#teach"]').press('Enter');
      await activate(page.locator('a[href="'+file+'"]'),touch);
      await page.waitForURL('**/'+file);
      await page.goBack();
      if (!touch) {
        await page.locator('#teach').waitFor();
        await page.goBack();
      }
      await page.locator('#tools').waitFor();
      if (name==='tide_7') {
        await check(name);
        const prior = await writes();
        await activate(copy('request'),touch);
        assert.deepEqual(await writes(),[...prior,original[1].replaceAll('harbor6',name)]);
        assert.match(await group('request').locator('.copy-row [role=status]').innerText(),/已复制/);
      } else {
        assert.equal(await field.inputValue(),'');
        for (const id of ['create','request']) {
          assert(await copy(id).isDisabled());
          assert.equal(await page.textContent('#'+id),'');
        }
      }
    }
  }
  // Go back to an older tools entry and reload before any delayed save can fire.
  const clock = new Date('2026-01-01T00:00:00Z');
  await page.clock.install({time:clock});
  await page.clock.pauseAt(new Date(+clock+1000));
  for (const latest of ['tide_8','../tide']) {
    await field.fill('tide_7');
    for (const tab of ['teach','tools']) {
      await page.locator('nav a[href="#'+tab+'"]').press('Enter');
      await page.locator('#'+tab).waitFor();
    }
    await field.fill(latest);
    for (const tab of ['teach','tools']) {
      await page.goBack();
      await page.locator('#'+tab).waitFor();
    }
    assert.equal(await field.inputValue(),latest);
    await page.reload();
    if (latest==='tide_8') await check(latest);
    else {
      assert.equal(await field.inputValue(),'');
      assert(await copy('create').isDisabled() && await copy('request').isDisabled());
    }
  }
  // Refresh while the input still owns focus and its delayed save is pending.
  for (const name of ['tide9','../tide']) {
    await field.fill(name);
    await page.reload();
    if (name==='tide9') await check(name);
    else {
      assert.equal(await field.inputValue(),'');
      assert(await copy('create').isDisabled() && await copy('request').isDisabled());
    }
  }
  // Narrow, large-text keyboard flow. Enter from the preceding download link.
  await page.clock.resume();
  await page.emulateMedia({forcedColors:'active'});
  const cdp = await page.context().newCDPSession(page);
  await cdp.send('Page.setFontSizes',{fontSizes:{standard:32,fixed:32}});
  await page.goto(pathToFileURL(join(folder,'从这里开始.html')).href+'?contrast#tools');
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await page.locator('#tools .actions a').last().press('Tab');
  assert(await field.evaluate(el=>el.matches(':focus-visible') && el.scrollWidth<=el.clientWidth+1));
  await page.keyboard.press('Control+a');
  await page.keyboard.type('../tide');
  assert(await page.locator('#project-error').evaluate(el=>{
    const r = el.getBoundingClientRect();
    return el.textContent && r.top>=0 && r.bottom<=innerHeight+1;
  }));
  await page.keyboard.press('Tab');
  await page.keyboard.press('Enter');
  assert(await field.evaluate(el=>el.matches(':focus') && el.value===el.defaultValue));
  assert.equal(new Set(await page.locator('#tools .copy').allTextContents()).size,4);
  await page.locator('nav a[href="#play"]').press('Enter');
  await page.locator('#play').waitFor();
  for (const width of [320,768]) {
    await page.setViewportSize({width,height:568});
    assert(await page.evaluate(()=>{
      const rect = selector=>document.querySelector(selector).getBoundingClientRect();
      const logo = rect('.mark'), guide = rect('.quick-en > summary');
      return logo.right<=guide.left && rect('nav').top>=guide.bottom &&
        document.documentElement.scrollWidth<=innerWidth;
    }),'Header collision at '+width);
  }
  assert.deepEqual(errors,[]);
  console.log('Project rename, history, stale clipboard results and invalid names passed.');
} finally {
  await browser.close();
}
