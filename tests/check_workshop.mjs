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
  const checkFileSummary = async ({buffer}) => {
    const {template_id, config} = JSON.parse(buffer.toString().match(/id="mynur-data">([^<]+)<\/script>/)[1]);
    const hint = await text('#notice');
    assert(hint.includes(config.title));
    const details = hint.replace(config.title, '');
    for (const value of [template_id === 'racer' ? '飞车' : '灯塔', Math.round(config.threshold * 100) + '%',
      config.goal + ' 星', config.palette === 'aurora' ? '极光' : '晚霞']) assert(details.includes(value), value);
  };
  const download = async (game = 'lighthouse') => {
    const [item] = await Promise.all([page.waitForEvent('download'), enter('#download')]);
    const name = item.suggestedFilename();
    assert.match(name, new RegExp(`^mynur-${game}-[a-f0-9]{8}[.]html$`));
    const hint = await text('#notice');
    assert(hint.includes(name));
    assert.match(hint, /实际保存名.*取消.*重新下载/);
    assert.doesNotMatch(hint, /已保存|已下载成功|下载已完成/);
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
  const checkReading = async tick => {
    const cursor = page.locator('#cursor');
    assert.equal(await cursor.inputValue(), String(tick));
    assert.equal(await text('#second'), '第 ' + tick + ' 秒');
    const spoken = await cursor.getAttribute('aria-valuetext');
    for (const id of ['second','sample','state','delta']) assert(spoken.includes(await text('#' + id)), id);
    assert.equal(await page.locator('#prev').isDisabled(), tick === 1);
    assert.equal(await page.locator('#later').isDisabled(), tick === 36);
  };
  await checkReading(26);
  const chart = page.locator('#columns');
  await chart.scrollIntoViewIfNeeded();
  const box = await chart.boundingBox();
  const atSecond = tick => [box.x + box.width * (tick - 0.5) / 36, box.y + box.height / 2];
  await page.mouse.click(...atSecond(14));
  await checkReading(14);
  await page.mouse.down();
  await page.mouse.move(...atSecond(22), {steps:4});
  await checkReading(22); // A drag must update before release, unlike a click.
  await page.mouse.move(...atSecond(15));
  await page.mouse.up();
  await page.mouse.move(...atSecond(26));
  await checkReading(15);
  assert.match(await text('#state'), /信号中断/);
  assert.equal(await text('#delta'), '不计星');
  assert(await page.locator('#cursor:focus').count());
  await page.keyboard.press('Home');
  await checkReading(1);
  await page.keyboard.press('End');
  await checkReading(36);
  await page.keyboard.press('ArrowLeft');
  await checkReading(35);
  await page.keyboard.press('ArrowRight');
  await checkReading(36);
  // Disabling the focused step button must hand the keyboard back to the range.
  for (const [edge, inward, button, tick] of [
    ['Home','ArrowRight','#prev',1], ['End','ArrowLeft','#later',36],
  ]) {
    await page.keyboard.press(edge);
    await page.keyboard.press(inward);
    await page.locator(button).press('Space');
    assert(await page.locator('#cursor:focus').count(), button + ' should return focus to the slider');
    await page.keyboard.press('Space');
    await checkReading(tick);
    assert.equal(await text('#threshold'), '85%');
  }
  await enter('#locator');
  await checkReading(26);
  assert(await page.locator('#cursor:focus').count());
  assert.equal(await text('#threshold'), '85%');
  await enter('#minus');
  assert(await page.locator('[role="status"] #feedback.good').isVisible());
  assert.match(await text('#state'), /恰好达标/);
  await enter('#next');
  assert(await page.locator('#question:focus').count());
  assert.match(await page.getAttribute('#question', 'aria-describedby'), /\bstepIndex\b/);
  assert.match(await text('#stepIndex'), /2\s*\/\s*3/);
  await checkReading(22);
  await enter('#minus');
  // At second 22 the score is 81.8%. Rounding up would miss the deadline.
  for (const [level, second, gap] of [[82,23,'还差 0.2'],[81,22,'高出 0.8'],[80,22,'高出 1.8']]) {
    await enter('#minus');
    assert.equal(await text('#threshold'), level + '%');
    assert((await text('#delta')).includes(gap));
    assert.equal(await text('#time'), '第 ' + second + ' 秒集齐');
    assert.equal(await page.locator('#next').isVisible(), level === 81);
  }
  assert.equal(await text('#sample'), '81.8%');
  assert.match(await text('#why'), /不超过.*最大整数/);
  for (const id of ['plus','next','yes']) await enter('#' + id);
  assert.equal(await page.getAttribute('#yes','aria-pressed'), 'true');
  assert(await page.locator('#next').isHidden());
  await checkReading(15);
  await enter('#no');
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
  await checkTab('#inspect', '#workshop');
  await checkTab('#workshop', '#next');
  await enter('#workshop');
  await page.locator('#download:enabled').waitFor();
  await checkTab('#reopen', '#download');
  assert.equal(await text('#percent'), '81%');
  assert.match(await text('#notice'), /22 秒.*81%.*36 秒/);
  await page.goBack();
  await checkAnswer();
  await page.reload();
  await checkAnswer();
  await enter('#reset');
  assert.equal(await text('#threshold'), '85%');
  assert.equal(await page.inputValue('#cursor'), '26');
  assert.equal(await page.getAttribute('#workshop','href'), 'Lab.html');

  const checkMarks = async (...changed) => {
    for (const [game, label] of [['lighthouse','星港灯塔'], ['racer','逐光飞车']]) {
      const button = page.locator('[data-game="' + game + '"]');
      const marked = changed.includes(game);
      assert.equal(await button.getAttribute('data-changed') !== null, marked, game + ' draft flag');
      const name = label + (marked ? '，已改' : '');
      assert(await button.and(page.getByRole('button', {name, exact:true})).count(), name);
    }
  };
  const checkChange = async (...lines) => {
    assert.equal(await page.locator('#compactChange').isVisible(), lines.length > 0);
    for (const selector of ['#change', '#compactChange']) {
      const panel = page.locator(selector);
      if (!lines.length) assert(await panel.isHidden());
      else {
        const rows = await panel.locator('span').allTextContents();
        assert.deepEqual(rows.map(row => row.replace(/\s+/g, ' ')), lines);
      }
    }
  };
  // Committing an IME on blur must not move the requested tab before mouseup.
  {
    await page.goto(local('Lab.html') + '?lesson=81');
    const racer = page.locator('[data-game="racer"]');
    const original = await title.inputValue();
    await title.focus();
    await title.selectText();
    const cdp = await context.newCDPSession(page);
    await cdp.send('Input.imeSetComposition', {text:'星光', selectionStart:2, selectionEnd:2});
    await cdp.detach();
    await checkMarks();
    await checkLeaveGuard(true);
    assert(await page.locator('#download').isDisabled());
    await racer.evaluate(tab => tab.scrollIntoView({block:'center'}));
    const {x,y,width,height} = await racer.boundingBox();
    const point = [x + width / 2, y + height / 2];
    await page.mouse.move(...point);
    await page.mouse.down();
    const stillOverTab = await racer.evaluate((tab, pos) => tab.contains(document.elementFromPoint(...pos)), point);
    await page.mouse.up();
    assert(stillOverTab, 'The first click must stay over the racer tab during IME commit');
    assert(await racer.evaluate(tab => tab === document.activeElement && tab.getAttribute('aria-pressed') === 'true'));
    await checkMarks('lighthouse');
    await enter('[data-game="lighthouse"]');
    assert.equal(await title.inputValue(), '星光');
    await title.fill(original);
    await checkLeaveGuard(false);

    // The length warning appears on blur. It must not push the signal button away.
    await title.fill('海'.repeat(31));
    await title.press('End');
    const ime = await context.newCDPSession(page);
    await ime.send('Input.imeSetComposition', {text:'星光', selectionStart:2, selectionEnd:2});
    await ime.detach();
    assert(await page.locator('#error').isHidden());
    const signals = page.locator('#signals');
    await signals.evaluate(button => button.scrollIntoView({block:'center'}));
    const rect = await signals.boundingBox();
    await page.mouse.click(rect.x + rect.width / 2, rect.y + rect.height / 2);
    assert(await page.locator('#signalsDialog').isVisible(), 'One click opens the comparison on IME overflow');
    assert.match(await text('#error'), /超出\s*1\s*个字符/);
    assert(await page.locator('#download').isDisabled());
    await page.keyboard.press('Escape');
    await page.locator('#signalsDialog').waitFor({state:'hidden'});
    assert(await signals.evaluate(button => button === document.activeElement));
    await title.fill(original);
    await checkLeaveGuard(false);
  }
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
    if (step === 2) {
      // A second click at the same spot must not miss or change the threshold.
      const mobile = page.viewportSize();
      await page.setViewportSize({width:1024, height:720});
      const plus = page.locator('#plus');
      const box = await plus.boundingBox();
      const point = {x:box.x + box.width / 2, y:box.y + box.height / 2};
      for (const goal of [6,7]) {
        assert(await plus.evaluate((el, p) => el.contains(document.elementFromPoint(p.x, p.y)), point),
          'The goal button moved away from the pointer');
        await page.mouse.click(point.x, point.y);
        assert.equal(await text('#goal'), goal + ' 星');
        assert.equal(await text('#percent'), '81%');
      }
      await enter('#minus');
      await enter('#minus');
      await page.setViewportSize(mobile);
      // Hitting a limit must leave focus on the count, not the opposite action.
      for (const [button,limit,key] of [['minus',1,'Enter'],['plus',20,'Space']]) {
        const count = Math.abs(parseInt(await text('#goal'),10) - limit);
        await page.focus('#'+button);
        for (let i=0; i<count; i++) await page.keyboard.press(key);
        assert(await page.isDisabled('#'+button));
        assert(await page.locator('#goal').evaluate(el => {
          const r = el.getBoundingClientRect();
          return el.matches(':focus-visible') && r.top >= document.querySelector('header').getBoundingClientRect().bottom &&
            r.bottom <= innerHeight && document.elementFromPoint(r.x+r.width/2,r.y+r.height/2) === el;
        }), 'Visible star count at '+limit);
        const y = await page.evaluate(()=>scrollY);
        await page.keyboard.press('Space');
        await page.keyboard.press('Enter');
        assert.equal(await text('#goal'), limit+' 星');
        assert.equal(await page.evaluate(()=>scrollY), y);
        await page.keyboard.press(button==='minus' ? 'Tab' : 'Shift+Tab');
        assert.equal(await page.evaluate(()=>document.activeElement.id), button==='minus' ? 'plus' : 'minus');
      }
      for (let i=20; i>5; i--) await enter('#minus');
      await checkLeaveGuard(false);
    }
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
      await checkChange();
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
    if (value === 84) {
      // Only five mixed-signal frames reach 84%. Undo must restore both sides.
      const checkResetFocus = async () => {
        assert(await page.locator('#reset').evaluate(el => {
          const r = el.getBoundingClientRect();
          return el === document.activeElement &&
            el.contains(document.elementFromPoint(r.x + r.width/2, r.y + r.height/2));
        }), 'The focused reset button must not be covered by the header');
      };
      const sixStars = ['原来 84% · 5 星 第 26 秒集齐', '现在 84% · 6 星 最多 5 星'];
      await enter('#plus');
      await checkChange(...sixStars);
      await checkMarks('lighthouse');
      await enter('#back');
      await enter('a[href="#edit"]');
      await enter('#reset');
      await enter('#replace');
      await checkChange();
      await checkMarks();
      await checkResetFocus();
      await enter('#undoReset');
      await checkChange(...sixStars);
      await checkMarks('lighthouse');
      await checkResetFocus();
      await checkLeaveGuard(true);
      await enter('#minus');
      await checkLeaveGuard(false);
    }
  }
  // Editing the reset game expires its undo, even if the edit is reversed.
  await enter('#reset');
  const undoReset = page.locator('#undoReset');
  assert(await undoReset.isVisible());
  await enter('#plus');
  assert(await undoReset.isHidden());
  await enter('#minus');
  assert(await undoReset.isHidden());
  await checkLeaveGuard(false);

  // Packages created before the query parameter was introduced linked by fragment.
  await page.goto(local('Lab.html') + '#lesson-81');
  await page.locator('#download:enabled').waitFor();
  assert.equal(await text('#percent'), '81%');
  const work = await download();
  await checkFileSummary(work);
  // Follow the lesson's final suggestion: change only the goal, then undo it.
  await page.locator('#minus').press('Tab');
  await page.keyboard.press('Enter');
  assert.equal(await text('#goal'), '6 星');
  assert.equal(await text('#prediction'), '预计第 23 秒集齐 6 星');
  const compact = page.locator('#compactPrediction');
  assert.equal(await compact.textContent(), await text('#scenarioName') + ' · ' + await text('#prediction'));
  assert(await compact.evaluate(el => {
    const r = el.getBoundingClientRect();
    return document.activeElement.id === 'plus' && r.top >= 0 && r.bottom <= innerHeight &&
      document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2) === el;
  }), 'Keyboard users can read the updated prediction without scrolling');
  assert.equal(await text('#percent'), '81%');
  await checkLeaveGuard(true);
  const six = await download();
  await checkFileSummary(six);
  const moreStars = ['原来 81% · 5 星 第 22 秒集齐', '现在 81% · 6 星 第 23 秒集齐'];
  await checkChange(...moreStars); // A download does not reset the comparison.
  await checkLeaveGuard(true);
  const payload = JSON.parse(six.buffer.toString().match(/id="mynur-data">([^<]+)<\/script>/)[1]);
  assert.equal(payload.config.goal, 6);
  assert.equal(payload.config.threshold, 0.81);
  assert.equal(payload.scenarios.mixed.filter(f => f.score >= payload.config.threshold)[5].tick, 23);
  await enter('#minus');
  await checkFileSummary(six); // The filename still refers to the six-star download.
  assert.equal(await text('#prediction'), '预计第 22 秒集齐 5 星');
  await checkChange();
  await checkLeaveGuard(false);
  // Resetting a clean lesson must leave a way back to its 81% baseline.
  await enter('#reset');
  assert.equal(await text('#percent'), '60%');
  await enter('[data-game="racer"]');
  assert(await undoReset.isHidden());
  await enter('#plus');
  await enter('[data-game="lighthouse"]');
  assert(await undoReset.isVisible());
  await enter('[data-game="lighthouse"]');
  assert(await undoReset.isVisible());
  await enter('#undoReset');
  assert.equal(await text('#percent'), '81%');
  assert(await undoReset.isHidden());
  await checkLeaveGuard(true); // The other template still owns its edit.
  await checkChange();
  await enter('[data-game="racer"]');
  assert.equal(await text('#goal'), '6 星');
  await checkChange(...moreStars);
  await enter('#minus');
  await enter('[data-game="lighthouse"]');
  await checkLeaveGuard(false);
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
  // Badges must not move either template button or the edit shortcut at 320px.
  const tabLayout = () => page.locator('[data-game], a[href="#edit"]').evaluateAll(items =>
    items.map(el => {
      const {left,width,height} = el.getBoundingClientRect();
      return [left,width,height];
    }));
  const cleanTabs = await tabLayout();
  await checkMarks();
  const originalTitle = await title.inputValue();
  await checkLeaveGuard(false);
  await title.fill('');
  await checkMarks('lighthouse');
  await checkLeaveGuard(true); // Still focused, even though the title is invalid.
  await enter('[data-game="racer"]');
  await checkLeaveGuard(true);
  await page.locator('#threshold').press('ArrowRight');
  await checkMarks('lighthouse','racer');
  assert.deepEqual(await tabLayout(), cleanTabs);
  await enter('[data-game="lighthouse"]');
  await title.fill(originalTitle);
  await checkMarks('racer');
  await checkLeaveGuard(true); // Only the other template is still dirty.
  await enter('[data-game="racer"]');
  await page.locator('#threshold').press('ArrowLeft');
  await checkLeaveGuard(false);

  await checkMarks();

  const checkDraft = async (game, label, percent) => {
    assert.equal(await page.locator('[data-game][aria-pressed="true"]').getAttribute('data-game'), game);
    assert.equal(await title.inputValue(), label);
    assert.equal(await page.inputValue('#threshold'), String(percent));
    assert.equal(await text('#percent'), percent + '%');
  };
  const lighthouse = ['lighthouse', '保留我的草稿', 80];
  const racer = ['racer', '飞车练习', 82];
  let racerFile, lighthouseFile;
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
    const marked = game === 'racer' ? ['lighthouse','racer'] : ['lighthouse'];
    await checkMarks(...marked);
    const exported = await download(game);
    await checkMarks(...marked);
    if (game === 'racer') racerFile = exported;
    else lighthouseFile = exported;
    await checkFileSummary(exported);
    const {buffer} = exported;
    await checkLeaveGuard(true);
    const payload = buffer.toString().match(/<script[^>]* id="mynur-data"[^>]*>([^<]+)<\/script>/);
    assert(payload, 'Missing game data in ' + game);
    const {project_id, config} = JSON.parse(payload[1]);
    assert.equal(project_id, 'mynur-' + game);
    assert.equal(config.title, label);
    assert.equal(config.threshold, percent / 100);
  }

  // Cancel the link's default action. The page cannot infer that a file was saved.
  assert(await page.evaluate(() => {
    let blocked = false;
    const cancel = event => {
      if (!event.target.matches('a[download]')) return;
      event.preventDefault();
      blocked = event.defaultPrevented;
    };
    document.addEventListener('click', cancel);
    try { document.querySelector('#download').click(); }
    finally { document.removeEventListener('click', cancel); }
    return blocked;
  }));
  assert.match(await text('#notice'), /取消.*重新下载/);
  await checkMarks('lighthouse','racer');
  await checkLeaveGuard(true);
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
    await checkMarks('lighthouse','racer');
    await checkDraft(...racer);
    await enter('[data-game="lighthouse"]');
    await checkDraft(...lighthouse);
    await enter('[data-game="racer"]');
    await checkDraft(...racer);
  }
  // Identical draft titles must not obscure which game an import will replace.
  const sameName = [racer[0], lighthouse[1], racer[2]];
  await title.fill(sameName[1]);
  const sameNameFile = await download('racer');
  await checkFileSummary(sameNameFile);
  await enter('[data-game="lighthouse"]');
  await file.setInputFiles(racerFile);
  await dialog.waitFor();
  assert.match(await text('#confirm-title'), /替换飞车草稿/);
  assert.match(await text('#draft-summary'), /草稿[^\n]*82%/);
  await enter('#cancel');
  await dialog.waitFor({state:'hidden'});
  await checkDraft(...lighthouse);
  await enter('[data-game="racer"]');
  await checkDraft(...sameName);
  await checkChange('原来 81% · 5 星 第 22 秒集齐', '现在 82% · 5 星 第 23 秒集齐');
  await file.setInputFiles(work);
  await dialog.waitFor();
  assert.match(await text('#confirm-title'), /替换灯塔草稿/);
  assert.match(await text('#draft-summary'), /草稿[^\n]*80%/);
  await enter('#replace');
  await dialog.waitFor({state:'hidden'});
  assert.match(await text('#notice'), /已打开/);
  await checkDraft('lighthouse', originalTitle, 81);
  await checkChange();
  await checkMarks('racer');
  await checkLeaveGuard(true); // Replacing the lighthouse did not save the racer.
  assert.deepEqual((await download()).buffer, work.buffer);
  await enter('[data-game="racer"]');
  await checkDraft(...sameName);
  await title.fill(racer[1]);
  await enter('[data-game="lighthouse"]');

  // A generated project keeps its own short ID on disk. A classmate gets a
  // new Lab copy, including after an explicit fractional-threshold conversion.
  const index = {name:'index.html', mimeType:'text/html',
    buffer:Buffer.from(work.buffer.toString().replace('"project_id":"mynur-lighthouse"', '"project_id":"test-team"'))};
  // The filename hint is only for an otherwise intact project, never for an unrecognized file.
  const renamed = {...index, name:'临时改名.html'};
  await file.setInputFiles(renamed);
  const failure = page.locator('#notice[data-error="true"]');
  await failure.filter({hasText:/文件名.*原项目.*index\.html/}).waitFor();
  assert.doesNotMatch(await text('#notice'), /临时改名|test-team/);
  await file.setInputFiles({...renamed, buffer:Buffer.concat([index.buffer, Buffer.from(' ')])});
  await failure.filter({hasText:'未通过作品校验'}).waitFor();
  assert.doesNotMatch(await text('#notice'), /文件名|临时改名|test-team/);
  await checkMarks('racer');
  await checkDraft('lighthouse', originalTitle, 81);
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
  await checkChange(); // Editing a title alone does not change the forecast.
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
  await checkChange();
  await page.locator('#threshold').press('ArrowRight');
  await checkChange('原来 77% · 5 星 第 22 秒集齐', '现在 78% · 5 星 第 22 秒集齐');
  await page.locator('#threshold').press('ArrowLeft');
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
  // A late import must not stack a replacement prompt on the signal comparison.
  await file.setInputFiles(work);
  await page.waitForFunction(() => !!window.finishRead);
  await enter('#signals');
  await page.locator('#signalsDialog').waitFor();
  await page.evaluate(() => window.finishRead());
  await page.waitForFunction(() => window.readDone);
  assert.deepEqual(await page.locator('dialog[open]').evaluateAll(items => items.map(d => d.id)), ['signalsDialog']);
  assert.equal(await title.inputValue(), longName);
  assert.equal(await text('#percent'), '77%');
  await enter('#signalsClose');
  await page.evaluate(() => { delete window.finishRead; delete window.readDone; });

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
  // Leave for a different document. Navigating between fragments of Lab.html
  // may keep the old draft or cancel the in-flight frame instead of reloading.
  await Promise.all([leaving, page.goto(local('00-Start.html'))]);
  await page.locator('#question').waitFor();
  await page.goto(local('Lab.html'));
  assert(await page.evaluate(() => !window.finishRead && !window.ResizeObserver));
  // A reset keeps a recoverable edit even when the next file matches the defaults.
  const defaults = await download();
  const openOverReset = async (incoming, action = '继续打开') => {
    await file.setInputFiles(incoming);
    await dialog.waitFor();
    assert.match(await text('#confirm-title'), /撤销/);
    assert.equal(await text('#cancel'), '取消打开');
    assert.equal(await text('#replace'), action);
  };
  const resetEdited = async () => {
    await title.fill('尚未下载的灯塔');
    await enter('#reset');
    await dialog.waitFor();
    await enter('#replace');
    await dialog.waitFor({state:'hidden'});
    assert(await undoReset.isVisible());
  };
  await resetEdited();
  await file.setInputFiles(sameNameFile); // No reset history on the racer.
  await page.locator('#notice').filter({hasText:'已打开'}).waitFor();
  await checkFileSummary(sameNameFile);
  await openOverReset(defaults);
  await enter('#cancel');
  await dialog.waitFor({state:'hidden'});
  assert.equal(await page.getAttribute('[data-game="racer"]', 'aria-pressed'), 'true');
  await enter('[data-game="lighthouse"]');
  await enter('#undoReset');
  assert.equal(await title.inputValue(), '尚未下载的灯塔');
  await resetEdited();
  await openOverReset(index);
  await enter('#replace');
  await page.locator('#notice').filter({hasText:'已复制'}).waitFor();
  assert.equal(await text('#percent'), '81%');
  assert(await undoReset.isHidden());
  // Resetting an unedited original must not add another confirmation.
  await enter('#reset');
  assert(await undoReset.isVisible());
  await file.setInputFiles(defaults);
  await page.locator('#notice').filter({hasText:'已打开'}).waitFor();
  assert(await undoReset.isHidden());
  await resetEdited();
  await openOverReset(fractional, '使用副本');
  assert.match(await dialog.innerText(), /76\.5%/);
  await enter('#replace'); // One confirmation covers both the undo and rounding.
  await dialog.waitFor({state:'hidden'});
  assert.equal(await text('#percent'), '77%');
  assert(await undoReset.isHidden());

  // Two games with the same title need distinct summaries after reopening.
  for (const copy of [lighthouseFile, sameNameFile]) {
    await file.setInputFiles(copy);
    await page.locator('#notice').filter({hasText:'已打开'}).waitFor();
    await checkFileSummary(copy);
    await checkLeaveGuard(false);
    await enter('[data-game="lighthouse"]'); // Clear the notice before waiting for the next file.
  }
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
  // Insert complete Unicode strings without reading or writing the system clipboard.
  const baselineTitle = await title.inputValue();
  const repaired = '海'.repeat(31) + '🌊';
  for (const [value, guidance] of [
    ['海\u200d浪', /连接符.*文字/],
    ['海边👩\u200d💻', /连接符.*单个表情/],
    ['海\u200b浪', /隐藏或控制字符.*删除/],
    [repaired + '星', /超出\s*1\s*个字符.*32/],
  ]) {
    await title.selectText();
    await page.keyboard.insertText(value);
    assert.equal(await title.inputValue(), value);
    assert.equal(await title.getAttribute('aria-invalid'), 'true');
    assert(await page.locator('#error').isVisible());
    assert.match(await text('#error'), guidance);
    assert(await page.locator('#download').isDisabled());
    await checkLeaveGuard(true);
  }
  await title.fill(repaired);
  assert.equal(await title.getAttribute('aria-invalid'), 'false');
  assert(await page.locator('#error').isHidden());
  assert(await page.locator('#download').isEnabled());
  await checkMarks('lighthouse');
  const fixed = await download();
  const corrected = JSON.parse(fixed.buffer.toString().match(/id="mynur-data">([^<]+)<\/script>/)[1]);
  assert.equal(corrected.config.title, repaired);
  await checkLeaveGuard(true);
  await title.fill(baselineTitle);
  await checkMarks();
  await checkLeaveGuard(false);
  await title.fill('将被替换的草稿');
  await file.setInputFiles(fractional);
  await dialog.waitFor();
  await enter('#replace');
  await dialog.waitFor({state:'hidden'});
  assert.equal(await text('#percent'), '77%');
  await checkMarks();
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
