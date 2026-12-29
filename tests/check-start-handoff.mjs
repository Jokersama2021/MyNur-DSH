// SPDX-License-Identifier: Apache-2.0
// node tests/check-start-handoff.mjs <unpacked offline directory> <Chrome executable>
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';

const {chromium} = createRequire(import.meta.url)('playwright-core');
const [folder, executablePath] = process.argv.slice(2);
assert(folder && executablePath, 'Supply the unpacked offline folder and Chrome path');
const home = pathToFileURL(join(folder,'从这里开始.html')).href;
const lab = pathToFileURL(join(folder,'Classroom','Lab.html')).href;
const browser = await chromium.launch({executablePath, headless:true, chromiumSandbox:true,
  ignoreDefaultArgs:['--disable-back-forward-cache','--disable-ipc-flooding-protection']});
try {
  const context = await browser.newContext({offline:true, viewport:{width:390,height:730}, reducedMotion:'reduce'});
  context.setDefaultTimeout(5000);
  const errors = [];
  context.on('page', page=>page.on('pageerror', e=>errors.push(e.message)));
  await context.route('**/*', route=>{
    if (/^(file|about|data|blob):/.test(route.request().url())) return route.continue();
    errors.push('external request');
    return route.abort();
  });
  const back = '#return-lesson';
  async function checkReturn(page) {
    const supported = await page.evaluate(()=>Boolean(globalThis.navigation?.entries &&
      navigation.updateCurrentEntry && globalThis.NavigateEvent && 'sourceElement' in NavigateEvent.prototype &&
      navigation.entries()[navigation.currentEntry.index-1]?.url));
    assert.equal(await page.isVisible(back),supported);
    if (supported) assert.equal(await page.getAttribute(back,'aria-label'),'返回首页');
    return supported;
  }
  async function anchors(page, target, visible) {
    for (const hash of ['#edit','#play']) {
      await page.locator('a[href="'+hash+'"]').press('Enter');
      await page.waitForURL(target+hash);
      assert.equal(await page.isVisible(back),visible);
    }
  }
  const checkRules = async (page, percent, goal)=>{
    assert.equal(await page.inputValue('#threshold'),String(percent));
    assert.equal(await page.textContent('#goal'),goal+' 星');
    assert.equal(await page.locator('[data-changed]').count(),0);
  };
  async function openTrial(page, percent, hash='') {
    await page.goto(home+hash);
    const link = page.locator('#takeTrial');
    assert.equal(await link.count(),1,'Rebuild the offline bundle with the warmup handoff');
    await page.locator('.levels button').filter({hasText:percent+'%'}).press('Enter');
    await page.reload();
    const target = lab+'?warmup='+percent;
    assert.equal(await link.evaluate(a=>a.href),target);
    const result = await page.innerText('#answer');
    await link.press('Enter');
    await page.waitForURL(target);
    await checkRules(page,percent,6);
    return result;
  }

  for (const percent of [81,83,84]) {
    const page = await context.newPage();
    const hash = percent===83 ? '#play' : '';
    const result = await openTrial(page,percent,hash);
    const supported = await checkReturn(page);
    await page.locator('[data-game="racer"]').press('Enter');
    await checkRules(page,percent,6);
    if (!supported) {
      await page.goBack();
    } else {
      if (percent===83) {
        await page.reload();
        await checkRules(page,percent,6);
        await page.locator('a[href="#edit"]').press('Enter');
        await page.waitForURL(lab+'?warmup=83#edit');
        await page.fill('#title','尚未下载的练习');
        await page.locator('#back').press('Enter');
        await page.waitForURL(lab+'?warmup=83#play');
        // A pending sandbox frame swap can cancel Chrome's native leave prompt.
        await page.frameLocator('#game[title*="尚未下载的练习"]').locator('#target').waitFor({state:'attached'});
        const prompts = [];
        const leave = accept=>Promise.all([
          page.waitForEvent('dialog').then(d=>{
            prompts.push(d.type());
            return accept ? d.accept() : d.dismiss();
          }),
          page.locator(back).press('Enter')
        ]);
        await leave(false);
        assert.deepEqual(prompts,['beforeunload']);
        assert.equal(page.url(),lab+'?warmup=83#play');
        assert.equal(await page.inputValue('#title'),'尚未下载的练习');
        await leave(true);
        await page.waitForURL(home+hash);
        assert.deepEqual(prompts,['beforeunload','beforeunload']);
      } else await page.locator(back).press('Enter');
    }
    await page.waitForURL(home+hash);
    assert.equal(await page.innerText('#answer'),result);
    assert.equal(await page.textContent('.levels [aria-pressed=true]'),percent+'%');
    await page.close();
  }

  // The regular workshop and replay links must not inherit any warmup settings.
  for (const name of ['Lab','Replay']) {
    const target = pathToFileURL(join(folder,'Classroom',name+'.html')).href;
    for (const disable of [false,true]) {
      const page = await context.newPage();
      if (disable) await page.addInitScript(()=>Object.defineProperty(window,'navigation',{value:undefined}));
      const origin = home + (disable ? '' : '#play');
      await page.goto(origin);
      await page.locator('.levels button').first().press('Enter');
      await page.locator('a[href="Classroom/'+name+'.html"]').press('Enter');
      await page.waitForURL(target);
      const visible = await checkReturn(page);
      if (disable) assert(!visible);
      if (name==='Lab') {
        await checkRules(page,60,5);
        await anchors(page,target,visible);
      }
      if (visible) {
        await page.locator(back).press('Enter');
        await page.waitForURL(origin);
        assert.equal(await page.textContent('.levels [aria-pressed=true]'),'81%');
        // A second explicit visit must work without a fresh selection. A restored
        // local entry can otherwise expose a null URL to the destination.
        const entry = page.locator('a[href="Classroom/'+name+'.html"]');
        await entry.press('Enter');
        await page.waitForURL(target);
        assert(await checkReturn(page));
        await page.locator(back).press('Enter');
        await page.waitForURL(origin);
        assert(await entry.evaluate(el=>el===document.activeElement));
      }
      await page.close();
    }
    const standalone = await context.newPage();
    await standalone.goto(target);
    assert(!await standalone.isVisible(back),'direct '+name);
    if (name==='Lab') await anchors(standalone,target,false);
    await standalone.close();
  }
  const direct = await context.newPage();
  for (const query of ['81','82','081','83x','81&warmup=84','81&lesson=84']) {
    await direct.goto(lab+'?warmup='+query);
    const valid = query==='81';
    await checkRules(direct,valid?81:60,valid?6:5);
    assert(!await direct.isVisible(back),'direct open '+query);
  }
  const unsupported = await context.newPage();
  await unsupported.addInitScript(()=>Object.defineProperty(window,'navigation',{value:undefined}));
  await openTrial(unsupported,81);
  assert(!await unsupported.isVisible(back));
  assert.deepEqual(errors,[]);
  console.log('Offline warmup links, rules, standalone queries and navigation fallbacks passed.');
} finally {
  await browser.close();
}
