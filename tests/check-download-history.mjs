// SPDX-License-Identifier: Apache-2.0
// node tests/check-download-history.mjs <unpacked classroom directory> <Chrome executable>
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';

const {chromium} = createRequire(import.meta.url)('playwright-core');
const [folder, executablePath] = process.argv.slice(2);
assert(folder && executablePath, 'Supply an unpacked classroom folder and Chrome path');
const browser = await chromium.launch({executablePath, headless:true, chromiumSandbox:true});
try {
  const context = await browser.newContext({offline:true, viewport:{width:320,height:568}, reducedMotion:'reduce'});
  const errors = [];
  await context.route('**/*', route => {
    if (/^(file|blob|about|data):/.test(route.request().url())) return route.continue();
    errors.push('external request');
    return route.abort();
  });
  const page = await context.newPage();
  page.setDefaultTimeout(4000);
  page.on('pageerror', e => errors.push(e.message));
  const downloads = [];
  page.on('download', d => downloads.push(d));
  const enter = selector => page.locator(selector).press('Enter');
  const history = page.locator('#downloadHistory');
  const snapshot = () => page.evaluate(() => ({
    game:document.querySelector('[data-game][aria-pressed=true]').dataset.game,
    changed:[...document.querySelectorAll('[data-changed]')].map(el => el.dataset.game),
    guarded:!window.dispatchEvent(new Event('beforeunload', {cancelable:true}))
  }));
  const cdp = await context.newCDPSession(page);
  async function checkDrafts(label, advice, undo = false) {
    const button = page.getByRole('button', {name:'核对下载', exact:true});
    const state = button.locator('#draftState');
    assert.equal(await state.innerText(), label);
    if (label) assert(await state.isVisible());
    assert(await button.evaluate(el => {
      const style = getComputedStyle(el);
      const box = el.getBoundingClientRect();
      const next = document.querySelector('#reopen').getBoundingClientRect();
      return parseFloat(style.borderWidth) > 0 && parseFloat(style.rowGap) > 0 &&
        el.scrollHeight <= el.clientHeight && box.right <= next.left && box.bottom > next.top;
    }), 'Keep the review button outlined, with room for its status beside Open');
    const {nodes} = await cdp.send('Accessibility.getFullAXTree');
    for (const name of ['返回体验课', '核对下载']) {
      const action = nodes.find(n => n.role.value === 'button' && n.name?.value === name);
      assert(action, name);
      const text = action.description?.value ?? '';
      assert.match(text, advice);
      assert.equal(text.includes('撤销'), undo);
    }
    if (label.endsWith('已改')) assert((await snapshot()).guarded);
  }
  async function review(a, b, checkScroll = false) {
    const before = await snapshot();
    const active = before.game === 'racer' ? '飞车' : '灯塔';
    assert.equal(await page.locator('#settings').innerText(), active + '设置');
    const description = await page.getByRole('button', {name:'下载作品', exact:true}).getAttribute('aria-describedby');
    await enter('#checkDownloads');
    const editing = history.locator('#historyHelp #' + description);
    assert.equal(await editing.innerText(), '正在编辑' + active + '。');
    assert(await editing.evaluate(el => {
      const box = el.getBoundingClientRect();
      return document.elementFromPoint(box.x + box.width/2, box.y + box.height/2) === el;
    }), 'The active game must be visible when history opens');
    assert(await history.evaluate(el => el.matches(':modal') && el.contains(document.activeElement)));
    const list = history.locator('#requestList');
    assert(await list.evaluate(el => el.scrollWidth <= el.clientWidth));
    const rows = await list.locator('section').allInnerTexts();
    assert.equal(rows.length, 2);
    for (const [i, expected] of [a, b].entries()) {
      assert(rows[i].startsWith(i ? '飞车' : '灯塔'));
      if (expected) assert(rows[i].includes('此草稿上次建议文件名 ' + expected), rows[i]);
      else assert.match(rows[i], /尚未请求/);
      assert.doesNotMatch(rows[i], /已保存|已下载|下载成功/);
    }
    const overflow = await list.evaluate(el => el.scrollHeight > el.clientHeight);
    const offset = checkScroll && await page.evaluate(() => scrollY);
    if (checkScroll) {
      // With Close focused, page keys must not scroll the editor behind the modal.
      assert(overflow && await history.locator('button').evaluate(el => el === document.activeElement));
      await page.keyboard.press('PageDown');
      await page.keyboard.press('End');
    }
    if (overflow) {
      await page.keyboard.press('Tab');
      assert(await list.evaluate(el => document.activeElement === el));
      await page.keyboard.press('End');
      await page.waitForFunction(() => {
        const list = document.querySelector('#requestList');
        return list.scrollTop > 0 && list.scrollTop + list.clientHeight >= list.scrollHeight - 1;
      });
      if (checkScroll) assert.equal(await page.evaluate(() => scrollY), offset);
    }
    await page.keyboard.press('Escape');
    await history.waitFor({state:'hidden'});
    assert(await page.locator('#checkDownloads').evaluate(el => el === document.activeElement));
    if (checkScroll) assert.equal(await page.evaluate(() => scrollY), offset);
    assert.deepEqual(await snapshot(), before);
    return rows;
  }
  await page.goto(pathToFileURL(join(folder,'00-Start.html')).href);
  await enter('#minus');
  await enter('#workshop');
  await page.locator('#download:enabled').waitFor();
  await page.locator('#return-lesson').focus();
  for (const name of ['核对下载','打开作品','下载作品']) {
    await page.keyboard.press('Tab');
    const action = page.getByRole('button', {name, exact:true});
    assert(await action.evaluate(el => el === document.activeElement));
  }
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await review();
  await checkDrafts('', /^$/);
  const shared = '同名课堂作品';
  await page.fill('#title', shared);
  await checkDrafts('灯塔已改', /灯塔已改.*下载/);
  await enter('#plus');
  await enter('[data-game=racer]');
  await page.fill('#title', shared);
  await review();
  // A canceled request has a suggested name but never proves that a file exists.
  await page.evaluate(() => {
    const stop = e => {
      if (!e.target.matches('a[download]')) return;
      e.preventDefault();
      document.removeEventListener('click', stop);
    };
    document.addEventListener('click', stop);
  });
  await enter('#download');
  const [racer] = (await page.textContent('#notice')).match(/mynur-racer-\w+\.html/);
  assert.equal(downloads.length, 0);
  await enter('[data-game=lighthouse]');
  const [item] = await Promise.all([page.waitForEvent('download'), enter('#download')]);
  const name = item.suggestedFilename();
  assert((await snapshot()).guarded);
  // Even one actual download and one canceled request leave both drafts changed.
  await page.emulateMedia({forcedColors:'active'});
  await checkDrafts('两款已改', /灯塔、飞车已改.*逐款.*下载/);
  const initial = await review(name, racer);
  await page.emulateMedia({forcedColors:'none'});
  assert(initial.every(line => line.includes('与上次请求相同')));
  await enter('#minus');
  await page.setViewportSize({width:320,height:390});
  const [edited] = await review(name, racer, true);
  await page.setViewportSize({width:320,height:568});
  assert.match(edited, /设置已变[\s\S]*当前.*5 星[\s\S]*上次.*6 星/);
  // Matching titles and settings must still identify which game the download button targets.
  await enter('[data-game=racer]');
  assert.equal((await review(name, racer))[0], edited);
  await enter('[data-game=lighthouse]');
  // Finish undo and a history check before the reset dialog's queued close event.
  await enter('#reset');
  const restoredFocus = await page.locator('#confirm').evaluate(async dialog => {
    const byId = id => document.getElementById(id);
    byId('replace').click();
    if (dialog.open || byId('undoReset').hidden) throw new Error('Reset failed');
    const closed = new Promise(done => dialog.addEventListener('close', () => done(), {once:true}));
    byId('undoReset').click();
    const button = byId('checkDownloads');
    button.focus();
    button.click();
    byId('downloadHistory').querySelector('button').click();
    await closed;
    return document.activeElement.id;
  });
  assert.equal(restoredFocus, 'checkDownloads', 'Late reset close must not steal focus');
  // A failure before the browser receives a request must leave the earlier one intact.
  await page.evaluate(() => {
    const make = URL.createObjectURL;
    try {
      URL.createObjectURL = () => { throw new Error(); };
      document.getElementById('download').click();
    } finally {
      URL.createObjectURL = make;
    }
  });
  assert.equal((await review(name, racer))[0], edited);
  await enter('#reset');
  await enter('#replace');
  await page.waitForFunction(() => document.activeElement.id === 'reset');
  await checkDrafts('飞车已改', /飞车已改.*灯塔.*撤销/, true);
  await review(null, racer);
  await enter('#undoReset');
  await checkDrafts('两款已改', /灯塔、飞车已改.*下载/);
  assert.equal((await review(name, racer))[0], edited);
  await enter('#plus');
  assert.deepEqual(await review(name, racer), initial);
  // The sticky trigger becomes part of the scrolled page in landscape.
  const trigger = page.locator('#checkDownloads');
  for (const rotate of [false, true]) {
    await page.evaluate(() => new Promise(done => requestAnimationFrame(() => {
      scrollTo(0, innerHeight);
      requestAnimationFrame(done);
    })));
    const box = await trigger.boundingBox();
    await page.mouse.click(box.x + box.width/2, box.y + box.height/2);
    await history.waitFor({state:'visible'});
    const offset = await page.evaluate(() => scrollY);
    assert(offset > 0);
    if (rotate) {
      await page.setViewportSize({width:568, height:320});
      await page.waitForFunction(() => getComputedStyle(document.querySelector('header')).position !== 'sticky');
    }
    await page.keyboard.press('Escape');
    await history.waitFor({state:'hidden'});
    await page.evaluate(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done))));
    if (!rotate) assert.equal(await page.evaluate(() => scrollY), offset);
    assert(await trigger.evaluate(el => {
      const r = el.getBoundingClientRect();
      return document.activeElement === el && r.top >= 0 && r.bottom <= innerHeight &&
        el.contains(document.elementFromPoint(r.left + r.width/2, r.top + r.height/2));
    }), `Focused download check not visible after closing (rotate=${rotate})`);
  }

  // Opening even the same bytes starts a new draft, isolated from the other game.
  await page.locator('#file').setInputFiles({name:'课堂副本.html', mimeType:'text/html', buffer:readFileSync(await item.path())});
  await page.locator('#notice').filter({hasText:'已打开'}).waitFor();
  await review(null, racer);
  await checkDrafts('飞车已改', /^飞车已改.*下载/);
  const [next] = await Promise.all([page.waitForEvent('download'), enter('#download')]);
  await review(next.suggestedFilename(), racer);
  assert.deepEqual(await snapshot(), {game:'lighthouse', changed:['racer'], guarded:true});
  await enter('#minus');
  const [updated] = await Promise.all([page.waitForEvent('download'), enter('#download')]);
  const [latest] = await review(updated.suggestedFilename(), racer);
  assert.match(latest, /与上次请求相同[\s\S]*当前.*5 星/);
  assert.equal(latest.match(/mynur-lighthouse-\w+\.html/g)?.length, 1);
  assert.equal(downloads.length, 3);
  // Only the palette changes. The canceled request for the other draft stays separate.
  await enter('[data-palette=sunset]');
  const [recolored] = await review(updated.suggestedFilename(), racer);
  assert.match(recolored, /当前.*晚霞[\s\S]*上次.*极光/);
  const [fresh] = await Promise.all([page.waitForEvent('download'), enter('#download')]);
  const [retried] = await review(fresh.suggestedFilename(), racer);
  assert.match(retried, /与上次请求相同[\s\S]*当前.*晚霞/);
  assert.doesNotMatch(retried, /极光/);
  assert.match(await history.locator('#historyHelp').textContent(), /实际文件名/);
  assert.deepEqual(errors, []);
  console.log('Per-draft download requests, reset, undo and reopen passed');
} finally {
  await browser.close();
}
