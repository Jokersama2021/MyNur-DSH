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
const browser = await chromium.launch({executablePath, headless:true, chromiumSandbox:true});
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
  const checkTab = async (from, to) => {
    await page.locator(from).press('Tab');
    assert(await page.locator(to).evaluate(e => {
      const r = e.getBoundingClientRect(), css = getComputedStyle(e);
      const ring = parseFloat(css.outlineWidth) + parseFloat(css.outlineOffset);
      return e.matches(':focus-visible') && ring > 0 && document.documentElement.scrollWidth <= innerWidth &&
        Math.min(r.left, r.top, innerWidth - r.right, innerHeight - r.bottom) >= ring;
    }), to + ' focus outline fits narrow screen');
  };
  const title = page.locator('#title');
  const file = page.locator('#file');
  // Probe cancellation without navigating away from the drafts being tested.
  const checkLeaveGuard = async expected => {
    const guarded = await page.evaluate(() =>
      !window.dispatchEvent(new Event('beforeunload', {cancelable:true})));
    assert.equal(guarded, expected, 'beforeunload protection');
  };
  const download = async (game = 'lighthouse') => {
    const [item] = await Promise.all([page.waitForEvent('download'), enter('#download')]);
    const name = item.suggestedFilename();
    assert.match(name, new RegExp(`^mynur-${game}-[a-f0-9]{8}[.]html$`));
    const hint = await text('#notice');
    assert(hint.includes(name));
    assert.match(hint, /实际保存名.*取消.*重新下载/);
    return {name, mimeType:'text/html', buffer:readFileSync(await item.path())};
  };

  // Browser history can restore form values without restoring the running demo.
  await page.goto(local('00-Start.html'));
  await enter('a[href="Replay.html"]');
  await checkTab('#reset', 'summary');
  await page.locator('#scenario').selectOption('idle');
  await page.locator('#slider').press('End');
  const checkIdle = async step => {
    assert.equal(await page.inputValue('#scenario'), 'idle');
    assert.equal(await page.inputValue('#slider'), String(step));
    assert.equal(await text('#command'), 'python main.py --scenario idle --jsonl');
    assert.equal(await text('#index'), '第 ' + step + ' / 6 步 · 已发 0 条指令');
  };
  await checkIdle(6);
  await page.goBack();
  await page.locator('#workshop').waitFor();
  await page.goForward();
  await checkIdle(6);
  await enter('#prev');
  await checkIdle(5);
  await checkTab('#slider', '#play');

  // The last question uses 0% but carries the earned 81% to the workshop.
  await page.goto(local('00-Start.html'));
  for (const id of ['minus','next','minus']) await enter('#' + id);
  // At second 22 the score is 81.8%. Rounding up would miss the deadline.
  for (const [level, second] of [[82,23],[81,22],[80,22]]) {
    await enter('#minus');
    assert.equal(await text('#threshold'), level + '%');
    assert.equal(await text('#time'), '第 ' + second + ' 秒集齐');
    assert.equal(await page.locator('#next').isVisible(), level === 81);
  }
  assert.equal(await text('#sample'), '81.8%');
  assert.match(await text('#why'), /不超过.*最大整数/);
  for (const id of ['plus','next','no']) await enter('#' + id);
  const question = await text('#question');
  const checkAnswer = async () => {
    assert.equal(await text('#question'), question);
    assert.equal(await text('#threshold'), '0%');
    assert.equal(await page.inputValue('#cursor'), '15');
    assert.equal(await page.getAttribute('#no','aria-pressed'), 'true');
    assert(await page.locator('#next').isVisible());
    assert.equal(await page.getAttribute('#workshop','href'), 'Lab.html?lesson=81');
  };
  await checkAnswer();
  await checkTab('#next', '#workshop');
  await enter('#workshop');
  await page.locator('#download:enabled').waitFor();
  await checkTab('#reopen', '#download');
  assert.equal(await text('#percent'), '81%');
  await page.goBack();
  await checkAnswer();
  await page.reload();
  await checkAnswer();
  await enter('#reset');
  assert.equal(await text('#threshold'), '85%');
  assert.equal(await page.inputValue('#cursor'), '26');
  assert.equal(await page.getAttribute('#workshop','href'), 'Lab.html');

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
    // A mobile anchor must not replace the classroom setting on reload.
    await enter('a[href="#edit"]');
    await page.waitForFunction(() => location.hash === '#edit');
    await page.reload();
    await page.locator('#download:enabled').waitFor();
    await checkLeaveGuard(false);
    for (const game of ['racer','lighthouse']) {
      await enter('[data-game="' + game + '"]');
      assert.equal(await text('#percent'), value + '%');
      assert.equal(await text('#prediction'), '预计第 ' + second + ' 秒集齐 5 星');
      // The first draw is synchronous, even when the preview is below the fold.
      const target = page.frameLocator('#game').locator('#target').filter({hasText:value+'%'});
      const preview = await target.evaluate(el => {
        const canvas = document.querySelector('canvas');
        const {width, height, clientWidth, clientHeight} = canvas;
        const ctx = canvas.getContext('2d');
        const colors = new Set([.08, .25, .45, .7, .95].map(y =>
          ctx.getImageData(Math.floor(width/2), Math.floor(height*y), 1, 1).data.join(',')));
        return {id:canvas.id, title:document.querySelector('#title').textContent, threshold:el.textContent,
          painted:Math.min(width, height, clientWidth, clientHeight)>0 && colors.size>1};
      });
      assert.deepEqual(preview, {id:game==='racer' ? 'coast' : 'bay',
        title:await title.inputValue(), threshold:value+'%', painted:true});
    }
  }
  // Packages created before the query parameter was introduced linked by fragment.
  await page.goto(local('Lab.html') + '#lesson-81');
  await page.locator('#download:enabled').waitFor();
  assert.equal(await text('#percent'), '81%');
  const work = await download();
  // A long download notice must not cover keyboard focus on a short screen.
  const previousSize = page.viewportSize();
  await page.setViewportSize({width:400, height:300});
  const largeText = await page.addStyleTag({content:'#notice { font-size:24px }'});
  const copy = await download();
  assert.notEqual(work.name, copy.name);
  assert.deepEqual(work.buffer, copy.buffer);
  const tabToVisible = async selector => {
    await page.keyboard.press('Tab');
    assert(await page.locator(selector).evaluate(el => {
      const r = el.getBoundingClientRect();
      return document.activeElement === el &&
        el.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2));
    }), selector + ' must receive focus and remain unobstructed');
  };
  await tabToVisible('[data-game="lighthouse"]');
  await enter('a[href="#edit"]');
  await page.keyboard.press('Tab');
  await tabToVisible('#title');
  await largeText.evaluate(style => style.remove());
  await page.setViewportSize(previousSize);
  const goToSettings = async () => {
    await enter('a[href="#edit"]');
    await page.waitForFunction(() => {
      const top = document.querySelector('#edit .bar').getBoundingClientRect().top;
      return location.hash === '#edit' && top < innerHeight && top >= document.querySelector('header').getBoundingClientRect().bottom;
    });
  };
  await goToSettings();

  // Each redraw must leave Back/Forward for the student's own navigation.
  const beforeEdit = await page.evaluate(() => history.length);
  for (const [key, percent] of [['ArrowLeft',80], ['ArrowRight',81]]) {
    await page.locator('#threshold').press(key);
    await page.frameLocator('#game').locator('#target').filter({hasText:percent+'%'}).waitFor({state:'attached'});
  }
  assert.equal(await page.evaluate(() => history.length), beforeEdit, 'preview added history');
  await enter('a[href="#play"]');
  await page.waitForFunction(() => location.hash === '#play');
  await page.evaluate(() => history.back());
  await page.waitForFunction(() => location.hash === '#edit');
  assert.equal(await text('#percent'), '81%');
  await checkLeaveGuard(false);
  const originalTitle = await title.inputValue();
  await checkLeaveGuard(false);
  await title.fill('');
  await checkLeaveGuard(true); // Still focused, even though the title is invalid.
  await enter('[data-game="racer"]');
  await checkLeaveGuard(true);
  await page.locator('#threshold').press('ArrowRight');
  await enter('[data-game="lighthouse"]');
  await title.fill(originalTitle);
  await checkLeaveGuard(true); // Only the other template is still dirty.
  await enter('[data-game="racer"]');
  await page.locator('#threshold').press('ArrowLeft');
  await checkLeaveGuard(false);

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
    // Fail once at each stage, then retry the same draft with the native APIs.
    await page.evaluate(method => {
      const target = method === 'click' ? HTMLAnchorElement.prototype : URL;
      const original = Object.getOwnPropertyDescriptor(target, method);
      target[method] = () => { throw new Error('Simulated download failure'); };
      try {
        document.querySelector('#download').click();
      } finally {
        if (original) Object.defineProperty(target, method, original);
        else delete target[method];
      }
    }, game === 'lighthouse' ? 'createObjectURL' : 'click');
    const failure = page.locator('#notice[data-error="true"]');
    assert(await failure.isVisible());
    assert.match(await failure.textContent(), /下载.*草稿.*重试/);
    assert.equal(await page.locator('a[download]').count(), 0);
    await checkLeaveGuard(true);
    await checkDraft(game, label, percent);
    const {buffer} = await download(game);
    await checkLeaveGuard(true);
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

  const wrongPage = async (name, hint) => {
    await file.setInputFiles(join(folder, name));
    await page.locator('#notice[data-error="true"]').filter({hasText:hint}).waitFor();
    const notice = await text('#notice');
    assert.match(notice, /(?:之前|已)下载.*HTML/i);
    assert.match(notice, /index\.html/i);
    assert.doesNotMatch(notice, /点「下载作品」/);
    await checkDraft(...racer);
    return notice;
  };
  await wrongPage('Replay.html','信号回放');
  await wrongPage('00-Start.html','课堂练习');
  for (const buffer of [Buffer.from('\ufeff<html>', 'utf16le'), Buffer.from([0x80])]) {
    await file.setInputFiles({name:'课堂作品.html', mimeType:'text/html', buffer});
    await page.locator('#notice[data-error="true"]').filter({hasText:/编码|UTF-8/i}).waitFor();
    assert.match(await text('#notice'), /重新获取|重新下载|原始/);
    await checkDraft(...racer);
    await enter('[data-game="lighthouse"]');
    await checkDraft(...lighthouse);
    await enter('[data-game="racer"]');
  }
  // The title has already lost focus. A late change triggered by the modal
  // would otherwise clear the error and mask the regression.
  const dialog = page.locator('#confirm');
  for (const action of ['cancel', 'Escape']) {
    const error = await wrongPage('Lab.html','工坊本身');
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
    await checkLeaveGuard(true);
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
  await checkLeaveGuard(true); // Replacing the lighthouse did not save the racer.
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
  assert((await text('#draft-summary')).includes(originalTitle));
  await page.emulateMedia({forcedColors:'active'});
  assert(await page.locator('#replace').evaluate(e => parseFloat(getComputedStyle(e).borderTopWidth) > 0));
  await page.emulateMedia({forcedColors:'none'});
  await enter('#cancel');
  assert.equal(await text('#percent'), '81%');
  await file.setInputFiles({...index,
    buffer:Buffer.from(index.buffer.toString().replace('"threshold":0.81', '"threshold":0.818'))});
  await page.locator('#confirm').waitFor();
  assert.match(await text('#trial'), /综合演示.*目标 5 星/);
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
  const rounded = await text('#notice');
  assert.match(rounded, /76\.5%.*取整.*77%/);
  assert.match(rounded, /原项目不变/);
  assert.match(rounded, /下载/);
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
        // The incoming lighthouse's mixed scenario, even with the racer active.
        assert.match(await text('#trial'), /综合演示.*目标 5 星/);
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
      if (width === 320 && value === '0.818') {
        // Shrink the open dialog, as when the on-screen keyboard appears.
        const question = page.locator('#question');
        assert(await question.evaluate(q => q.scrollHeight <= q.clientHeight && q.tabIndex === -1));
        await page.setViewportSize({width, height:350});
        await page.locator('#question[tabindex="0"]').waitFor();
        assert(await question.evaluate(q => q.scrollHeight > q.clientHeight));
        await page.keyboard.press('Shift+Tab');
        assert(await question.evaluate(q => q === document.activeElement));
        await page.keyboard.press('End');
        await page.waitForFunction(() => {
          const q = document.querySelector('#question');
          return q.scrollTop + q.clientHeight >= q.scrollHeight - 1;
        });
        await page.setViewportSize({width, height});
        await page.locator('#question[tabindex="-1"]').waitFor();
        assert(await question.evaluate(q => q.scrollHeight <= q.clientHeight && q.scrollTop === 0));
      }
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
  const leaving = page.waitForEvent('dialog').then(async prompt => {
    await prompt.accept();
    assert.equal(prompt.type(), 'beforeunload');
  });
  await Promise.all([leaving, page.goto(local('Lab.html'))]);
  // Back may restore the imported work or start fresh. Never mix the two.
  await file.setInputFiles(work);
  await page.locator('#notice').filter({hasText:'已打开'}).waitFor();
  await checkLeaveGuard(false);
  await page.goto(local('00-Start.html'));
  await page.goBack({waitUntil:'commit'});
  await page.locator('#download:enabled').waitFor();
  const slider = await page.inputValue('#threshold');
  const labelBeforeSave = await text('#percent');
  const {buffer:returned} = await download();
  const saved = JSON.parse(returned.toString().match(/id="mynur-data">([^<]+)<\/script>/)[1]);
  assert.equal(saved.config.threshold, Number(slider) / 100);
  assert.equal(labelBeforeSave, slider + '%');
  assert.equal(await text('#percent'), labelBeforeSave);

  await file.setInputFiles(join(folder, 'Lab.html'));
  await page.locator('#notice[data-error="true"]').waitFor();
  await goToSettings();
  await checkLeaveGuard(false);
  await title.fill('将被替换的草稿');
  await file.setInputFiles(fractional);
  await dialog.waitFor();
  await enter('#replace');
  await dialog.waitFor({state:'hidden'});
  assert.equal(await text('#percent'), '77%');
  await checkLeaveGuard(false); // The accepted, rounded copy is the new baseline.

  // Cancel pinyin while the field is empty. Neither the candidate nor the
  // cancellation should restart the last valid preview after the debounce.
  const game = page.frameLocator('#game');
  await game.locator('#target').filter({hasText:'77%'}).waitFor({state:'attached'});
  const preview = await page.locator('#game').elementHandle();
  const lastTitle = await title.inputValue();
  await page.clock.install();
  await title.fill('');
  await title.evaluate(input => {
    input.dispatchEvent(new CompositionEvent('compositionstart', {bubbles:true}));
    input.value = 'dengta';
    input.dispatchEvent(new InputEvent('input', {bubbles:true, isComposing:true, data:input.value}));
  });
  await page.clock.fastForward(500);
  const saveButton = page.locator('#download');
  assert(await saveButton.isDisabled());
  // Committing an IME candidate on blur must not turn this press into a download.
  assert.equal(await saveButton.evaluate(button => getComputedStyle(button).pointerEvents), 'none');
  assert.equal(await game.locator('#title').textContent(), lastTitle);
  await title.evaluate(input => {
    input.value = '';
    input.dispatchEvent(new CompositionEvent('compositionend', {bubbles:true, data:''}));
  });
  await page.clock.fastForward(500);
  assert(await preview.evaluate(frame => frame === document.querySelector('#game')));
  assert.equal(await game.locator('#title').textContent(), lastTitle);
  assert(await page.locator('#download').isDisabled());
  assert.deepEqual(errors, []);
  console.log('Classroom handoff, project copies, offline downloads and draft protection passed.');
} finally {
  await browser.close();
}
