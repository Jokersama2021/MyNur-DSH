// SPDX-License-Identifier: Apache-2.0
// Optional offline browser test. With playwright-core available, run
// node tests/check_workshop.mjs <unpacked classroom directory> <Chrome executable>
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';

const {chromium} = createRequire(import.meta.url)('playwright-core');
const [folder, executablePath] = process.argv.slice(2);
assert(folder && executablePath, 'Supply an unpacked classroom folder and Chrome path');
const local = name => pathToFileURL(join(folder, name)).href;
const browser = await chromium.launch({executablePath, headless:true});
try {
  const context = await browser.newContext({offline:true, acceptDownloads:true,
    viewport:{width:320, height:680}, reducedMotion:'reduce'});
  const errors = [];
  context.on('request', r => {
    if (!/^(file|blob|about|data):/.test(r.url())) errors.push('external request');
  });
  const page = await context.newPage();
  page.on('pageerror', error => errors.push(error.message));
  page.setDefaultTimeout(5000);
  const enter = selector => page.locator(selector).press('Enter');
  const text = selector => page.locator(selector).textContent();
  const title = page.locator('#title');
  const file = page.locator('#file');
  const download = async (game = 'lighthouse') => {
    const [item] = await Promise.all([page.waitForEvent('download'), enter('#download')]);
    const name = item.suggestedFilename();
    assert.match(name, new RegExp(`^mynur-${game}-[a-f0-9]{8}[.]html$`));
    assert((await text('#notice')).includes(name));
    return {name, mimeType:'text/html', buffer:readFileSync(await item.path())};
  };

  for (const [step, value, second] of [[1,84,26], [2,81,22], [3,81,22]]) {
    await page.goto(local('00-Start.html'));
    assert.equal(await page.getAttribute('#workshop','href'), 'Lab.html');
    await enter('#minus');
    if (step >= 2) {
      await enter('#next');
      for (let i=0; i<3; ++i) await enter('#minus');
    }
    if (step === 3) {
      await enter('#next');
      await enter('#no');
    }
    assert((await text('#workshop')).includes(value + '%'));
    await enter('#workshop');
    await page.locator('#download:enabled').waitFor();
    for (const game of ['racer','lighthouse']) {
      await enter('[data-game="' + game + '"]');
      assert.equal(await text('#percent'), value + '%');
      assert.equal(await text('#prediction'), '预计第 ' + second + ' 秒集齐 5 星');
      await page.frameLocator('#game').locator('#target').filter({hasText:value+'%'}).waitFor({state:'attached'});
    }
  }
  const work = await download();
  const copy = await download();
  assert.notEqual(work.name, copy.name);
  assert.deepEqual(work.buffer, copy.buffer);
  const goToSettings = async () => {
    await enter('a[href="#edit"]');
    await page.waitForFunction(() => {
      const top = document.querySelector('#edit .bar').getBoundingClientRect().top;
      return location.hash === '#edit' && top < innerHeight && top >= document.querySelector('header').getBoundingClientRect().bottom;
    });
  };
  await goToSettings();

  const checkDraft = async (game, label, percent) => {
    assert.equal(await page.locator('[data-game][aria-pressed="true"]').getAttribute('data-game'), game);
    assert.equal(await title.inputValue(), label);
    assert.equal(await page.inputValue('#threshold'), String(percent));
    assert.equal(await text('#percent'), percent + '%');
  };
  const lighthouse = ['lighthouse', '保留我的草稿', 80];
  const racer = ['racer', '飞车练习', 82];
  for (const [game, label, percent] of [lighthouse, racer]) {
    await enter(`[data-game="${game}"]`);
    await page.locator('#threshold').press(percent < 81 ? 'ArrowLeft' : 'ArrowRight');
    await title.fill(label);
    await title.blur();
    await checkDraft(game, label, percent);
    const {buffer} = await download(game);
    const payload = buffer.toString().match(/<script[^>]* id="mynur-data"[^>]*>([^<]+)<\/script>/);
    assert(payload, 'Missing game data in ' + game);
    const {project_id, config} = JSON.parse(payload[1]);
    assert.equal(project_id, 'mynur-' + game);
    assert.equal(config.title, label);
    assert.equal(config.threshold, percent / 100);
  }

  await enter('[data-game="lighthouse"]');
  await checkDraft(...lighthouse);
  await enter('[data-game="racer"]');
  await checkDraft(...racer);

  for (const [name, hint] of [['Replay.html','信号回放'], ['00-Start.html','课堂练习']]) {
    await file.setInputFiles(join(folder, name));
    await page.locator('#notice').filter({hasText:hint}).waitFor();
    await checkDraft(...racer);
  }
  // The title has already lost focus. A late change triggered by the modal
  // would otherwise clear the error and mask the regression.
  const dialog = page.locator('#confirm');
  for (const action of ['cancel', 'Escape']) {
    await file.setInputFiles(join(folder, 'Lab.html'));
    await page.locator('#notice[data-error="true"]').filter({hasText:'工坊本身'}).waitFor();
    const error = await text('#notice');
    const checkNotice = async () => {
      assert.notEqual(await page.getAttribute('#notice', 'data-error'), 'true');
      assert(!(await text('#notice')).includes(error));
    };
    await file.setInputFiles(work);
    await dialog.waitFor();
    await checkNotice();
    await checkDraft(...racer);
    assert((await text('#question')).includes(lighthouse[1]));
    if (action === 'Escape') await page.keyboard.press('Escape');
    else await enter('#cancel');
    await dialog.waitFor({state:'hidden'});
    await checkNotice();
    await checkDraft(...racer);
    await enter('[data-game="lighthouse"]');
    await checkDraft(...lighthouse);
    await enter('[data-game="racer"]');
    await checkDraft(...racer);
  }
  await file.setInputFiles(work);
  await dialog.waitFor();
  await enter('#replace');
  await dialog.waitFor({state:'hidden'});
  assert.match(await text('#notice'), /已打开/);
  assert.deepEqual((await download()).buffer, work.buffer);

  // A generated project keeps its own short ID on disk. A classmate gets a
  // new Lab copy, including after an explicit fractional-threshold conversion.
  const index = {name:'index.html', mimeType:'text/html',
    buffer:Buffer.from(work.buffer.toString().replace('"project_id":"mynur-lighthouse"', '"project_id":"test-team"'))};
  await file.setInputFiles(index);
  await page.locator('#notice').filter({hasText:'已复制'}).waitFor();
  assert.deepEqual((await download()).buffer, work.buffer);
  const fractional = {...index, buffer:Buffer.from(index.buffer.toString().replace('"threshold":0.81', '"threshold":0.765'))};
  await file.setInputFiles(fractional);
  await page.locator('#confirm').waitFor();
  assert.match(await text('#question'), /76\.5%/);
  assert.match(await text('#confirm-title'), /77%/);
  await enter('#cancel');
  assert.equal(await text('#percent'), '81%');
  await file.setInputFiles({...index,
    buffer:Buffer.from(index.buffer.toString().replace('"threshold":0.81', '"threshold":0.818'))});
  await page.locator('#confirm').waitFor();
  assert.match(await text('#question'), /原作\s+81\.8%.*第 22 秒达标/);
  assert.match(await text('#question'), /副本\s+82%.*第 23 秒达标/);
  await page.keyboard.press('Escape');
  assert.equal(await text('#percent'), '81%');
  await title.fill('原草稿');
  await file.setInputFiles(fractional);
  await page.locator('#confirm').waitFor();
  assert.match(await text('#question'), /原草稿/);
  await enter('#replace');
  assert.equal(await text('#percent'), '77%');
  const edited = await download();
  assert.deepEqual(edited.buffer, Buffer.from(work.buffer.toString().replace('"threshold":0.81', '"threshold":0.77')));
  await file.setInputFiles(edited);
  await page.locator('#notice').filter({hasText:'已打开'}).waitFor();
  await file.setInputFiles({...index, buffer:Buffer.from(index.buffer.toString().replace('"tick":1', '"tick":2'))});
  await page.locator('#notice').filter({hasText:'未通过作品校验'}).waitFor();
  assert.equal(await text('#percent'), '77%');

  // On short screens a long, unsaved draft used to push the comparison
  // above the visible area as soon as the cancel button received focus.
  const longName = '原创海边练习草稿'.repeat(4);
  await title.fill(longName);
  await enter('[data-game="racer"]');
  for (const [width, height] of [[568,320],[960,330],[320,568]]) {
    await page.setViewportSize({width, height});
    for (const value of ['0.818','0.1111111111111111','0.8400001','0.8400000000000001']) {
      await file.setInputFiles({...index,
        buffer:Buffer.from(index.buffer.toString().replace('"threshold":0.81', '"threshold":' + value))});
      await page.locator('#confirm').waitFor();
      if (value.startsWith('0.84')) {
        assert.equal(await text('#before-level'), value === '0.8400001' ? '84.00001%' : '84.00000000000001%');
        assert.equal(await text('#before-result'), '最多 4 星');
        assert.equal(await text('#after-level'), '84%');
        assert.equal(await text('#after-result'), '第 26 秒达标');
      }
      const clipping = await page.locator('#confirm').evaluate(dialog => {
        const area = dialog.querySelector('#question');
        const body = area.getBoundingClientRect();
        const within = (element, top, bottom) => {
          const box = element.getBoundingClientRect();
          return box.top >= top - 1 && box.bottom <= bottom + 1 && box.left >= 0 && box.right <= innerWidth;
        };
        return {
          focus:document.activeElement.id,
          overflow:area.scrollWidth > area.clientWidth || area.scrollTop !== 0,
          results:[...dialog.querySelectorAll('#compare p')].every(el => within(el, body.top, body.bottom)),
          actions:[...dialog.querySelectorAll('button')].every(el => within(el, body.bottom, innerHeight)),
          lines:dialog.querySelector('#before-level').clientHeight / parseFloat(getComputedStyle(area).lineHeight)
        };
      });
      assert.deepEqual({...clipping, lines:Math.round(clipping.lines)},
        {focus:'cancel', overflow:false, results:true, actions:true, lines:1});
      await page.keyboard.press('Escape');
    }
  }
  await page.setViewportSize({width:320, height:680});
  await enter('[data-game="lighthouse"]');
  assert.equal(await title.inputValue(), longName);

  // Deliberately deliver an older read after the student has moved to another game.
  await page.evaluate(() => {
    const read = File.prototype.arrayBuffer;
    File.prototype.arrayBuffer = async function () {
      await new Promise(resolve => { window.finishRead = resolve; });
      const bytes = await read.call(this);
      setTimeout(() => { window.readDone = true; }, 0);
      return bytes;
    };
  });
  await file.setInputFiles(copy);
  await page.waitForFunction(() => !!window.finishRead);
  await enter('[data-game="racer"]');
  await page.evaluate(() => window.finishRead());
  await page.waitForFunction(() => window.readDone);
  await checkDraft(...racer);
  assert.equal(await page.locator('#confirm').isVisible(), false);
  // A new status message can grow the sticky header before a resize
  // notification. Keyboard navigation must also work without an observer.
  await page.addInitScript(() => { window.ResizeObserver = undefined; });
  await page.goto(local('Lab.html'));
  await file.setInputFiles(join(folder, 'Lab.html'));
  await page.locator('#notice[data-error="true"]').waitFor();
  await goToSettings();
  assert.deepEqual(errors, []);
  console.log('Classroom handoff, project copies, offline downloads and draft protection passed.');
} finally {
  await browser.close();
}
