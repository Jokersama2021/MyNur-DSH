// SPDX-License-Identifier: Apache-2.0
// node tests/check-lesson-return.mjs <unpacked classroom folder> <Chrome executable>
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';

const {chromium} = createRequire(import.meta.url)('playwright-core');
const [folder, executablePath] = process.argv.slice(2);
assert(folder && executablePath, 'Supply an unpacked classroom folder and Chrome path');
const local = name => pathToFileURL(join(folder, name + '.html')).href;
const start = local('00-Start'), back = '#return-lesson';
const browser = await chromium.launch({executablePath, headless:true, chromiumSandbox:true});
try {
  const context = await browser.newContext({offline:true, viewport:{width:390, height:730}, reducedMotion:'reduce'});
  const errors = [];
  context.setDefaultTimeout(5000);
  context.on('page', page => page.on('pageerror', error => errors.push(error.message)));
  context.on('request', request => { if (!/^(file|about|data|blob):/.test(request.url())) errors.push('external request'); });
  const skipped = [];
  const links = {Replay:'a[href="Replay.html"]', Lab:'#workshop'};
  async function roundTrip(page, name, threshold, edit=false) {
    const link = page.locator(links[name]);
    const supported = await page.evaluate(() => Boolean(globalThis.navigation?.currentEntry &&
      navigation.updateCurrentEntry && navigation.entries && globalThis.NavigateEvent &&
      'sourceElement' in NavigateEvent.prototype));
    const question = await page.textContent('#question');
    assert.equal(await page.textContent('#threshold'), threshold);
    await link.focus();
    await link.evaluate(a => a.scrollIntoView({block:'center', behavior:'instant'}));
    const y = await page.evaluate(() => scrollY);
    await link.press('Enter');
    await page.waitForURL(local(name) + (name === 'Lab' && threshold === '81%' ? '?lesson=81' : ''));
    const from = supported && await page.evaluate(() => navigation.entries()[navigation.currentEntry.index-1]?.url);
    if (!from) {
      assert(!await page.isVisible(back));
      skipped.push(name + ' ' + threshold);
      await page.goBack();
      await page.waitForURL(start);
      return;
    }
    assert.equal(from, start);
    assert(await page.isVisible(back), name + ' return button missing');
    const prompts = [];
    if (edit) {
      for (const hash of ['#edit','#play']) {
        await page.locator('a[href="'+hash+'"]').press('Enter');
        await page.waitForFunction(hash => location.hash === hash, hash);
      }
      await page.locator('#title').fill('未下载的草稿');
      // A pending sandbox frame swap can cancel Chrome's native leave prompt.
      await page.frameLocator('#game[title*="未下载的草稿"]').locator('#target').waitFor({state:'attached'});
      const leave = accept=>Promise.all([
        page.waitForEvent('dialog').then(dialog=>{
          prompts.push(dialog.type());
          return accept ? dialog.accept() : dialog.dismiss();
        }),
        page.locator(back).press('Enter')
      ]);
      await leave(false);
      assert.equal(await page.evaluate(() => location.hash), '#play');
      assert.equal(await page.inputValue('#title'), '未下载的草稿');
      assert.deepEqual(prompts, ['beforeunload']);
      await leave(true);
    } else await page.locator(back).press('Enter');
    await page.waitForURL(start);
    if (edit) assert.deepEqual(prompts, ['beforeunload','beforeunload']);
    assert(await link.evaluate(a=>a===document.activeElement), name+' keyboard focus after return');
    assert.equal(await page.textContent('#question'), question);
    assert.equal(await page.textContent('#threshold'), threshold);
    await page.waitForFunction(y => Math.abs(scrollY-y) <= 1, y);
    console.log(name, threshold, 'restored lesson at', y, 'px');
  }

  for (const [name, selector] of Object.entries(links)) {
    const separate = await context.newPage();
    await separate.goto(local(name));
    assert(!await separate.isVisible(back), 'direct open');
    await separate.goto(start);
    await separate.evaluate(name => {
      const a = document.createElement('a');
      a.id = 'other';
      a.href = name + '.html';
      a.textContent = name;
      document.body.append(a);
    }, name);
    await separate.locator('#other').press('Enter');
    await separate.waitForURL(local(name));
    assert(!await separate.isVisible(back), 'unmarked link to same file');
    await separate.close();

    const page = await context.newPage();
    await page.goto(start);
    const link = page.locator(selector);
    const [tab] = await Promise.all([context.waitForEvent('page'), link.click({modifiers:['ControlOrMeta']})]);
    await tab.waitForURL(local(name));
    assert(!await tab.isVisible(back), 'new tab');
    await tab.close();
    await page.close();
  }
  // Plain link activation must work even before the first lesson edit.
  for (const name of Object.keys(links)) {
    const page = await context.newPage();
    await page.goto(start);
    await roundTrip(page, name, '85%');
    await roundTrip(page, name, '85%');
    await page.close();
  }
  const lesson = await context.newPage();
  await lesson.goto(start);
  for (const id of ['minus','next','minus','minus','minus']) await lesson.locator('#'+id).press('Enter');
  await roundTrip(lesson, 'Lab', '81%', true);
  await roundTrip(lesson, 'Replay', '81%');
  await lesson.close();
  assert.deepEqual(errors, []);
  if (skipped.length) {
    console.warn('SKIP: Navigation API or source URL unavailable for ' + skipped.join(', '));
    process.exitCode = 77;
  } else console.log('Verified lesson returns, draft cancellation and hidden standalone controls.');
} finally {
  await browser.close();
}
