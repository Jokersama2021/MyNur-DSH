// SPDX-License-Identifier: Apache-2.0
// node tests/check-signals.mjs <unpacked classroom directory> <Chrome executable>
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';

const {chromium} = createRequire(import.meta.url)('playwright-core');
const [folder, executablePath] = process.argv.slice(2);
assert(folder && executablePath, 'Supply an unpacked classroom folder and Chrome path');
const lab = pathToFileURL(join(folder, 'Lab.html')).href;
const browser = await chromium.launch({executablePath, headless:true, chromiumSandbox:true});
try {
  const context = await browser.newContext({offline:true, viewport:{width:320, height:568}, reducedMotion:'reduce'});
  const errors = [];
  await context.route('**/*', route => {
    const url = route.request().url();
    if (url === lab || /^(about|blob|data):/.test(url)) return route.continue();
    errors.push('unexpected request');
    return route.abort();
  });
  const page = await context.newPage();
  page.setDefaultTimeout(5000);
  page.on('pageerror', e => errors.push(e.message));
  const downloads = [];
  page.on('download', item => downloads.push(item));
  await page.goto(lab);
  let returning = false;
  page.on('framenavigated', frame => {
    if (returning && frame.url() === lab + '#play') return;
    if (frame === page.mainFrame()) errors.push('unexpected navigation');
  });
  const games = JSON.parse(await page.textContent('#lab-data'));
  const enter = selector => page.locator(selector).press('Enter');
  const snapshot = () => page.evaluate(() => ({
    history:history.length, url:location.href,
    undo:!document.querySelector('#undoReset').hidden,
    changed:[...document.querySelectorAll('[data-changed]')].map(el => el.dataset.game),
    title:document.querySelector('#title').value,
    threshold:document.querySelector('#threshold').valueAsNumber,
    goal:parseInt(document.querySelector('#goal').textContent, 10),
    palette:document.querySelector('[data-palette][aria-pressed=true]').dataset.palette,
    game:document.querySelector('[data-game][aria-pressed=true]').dataset.game,
    prediction:document.querySelector('#prediction').textContent,
    guarded:!window.dispatchEvent(new Event('beforeunload', {cancelable:true}))
  }));

  const dialog = page.locator('dialog#signalsDialog');
  async function checkRows(game, threshold, goal) {
    assert.deepEqual((await page.innerText('#signalInfo')).match(/\d+/g), [String(threshold), String(goal)]);
    const rows = dialog.locator('[data-scenario]');
    assert.deepEqual(await rows.evaluateAll(els => els.map(el => el.dataset.scenario)),
      ['mixed', 'steady', 'poor_quality', 'dropout']);
    for (const row of await rows.all()) {
      const id = await row.getAttribute('data-scenario');
      const frames = games[game].data.scenarios[id].filter(f => Number.isFinite(f.score));
      // Check every integer setting independently, including 0% with missing scores.
      const hits = percent => frames.filter(f => f.score >= percent / 100);
      const stars = hits(threshold);
      let max = 100;
      while (max >= 0 && hits(max).length < goal) max--;
      const label = [game, threshold, goal, id].join(' ');
      const outcome = stars.length < goal ? '最多' + stars.length + '星' : '第' + stars[goal-1].tick + '秒';
      assert((await row.locator('.outcome').innerText()).replace(/\s/g, '').includes(outcome), label + ' ' + outcome);
      const limit = await row.locator('.limit').innerText();
      if (max < 0) assert.match(limit, /减少目标/, label);
      else assert.equal(limit.match(/\d+\s*%/)?.[0].replace(/\s/g, ''), max + '%', label);
    }
  }

  const played = [];
  async function playScenarios({game, threshold, goal}, rows) {
    returning = true;
    await enter('#back');
    await page.waitForURL(lab + '#play');
    returning = false;
    const preview = page.frameLocator('#game');
    const select = preview.locator('#scenario');
    const options = await select.locator('option').allTextContents();
    // Drive only the sandboxed game's one-second interval. The main page,
    // animation frames and the game's own scoring callbacks run unchanged.
    const step = await preview.locator('body').evaluateHandle(body => {
      const jobs = new Map(), set = window.setInterval, clear = window.clearInterval;
      let id = 0;
      window.setInterval = (fn, ms, ...args) => {
        if (ms !== 1000) return set(fn, ms, ...args);
        jobs.set(--id, () => fn(...args));
        return id;
      };
      window.clearInterval = key => jobs.delete(key) || clear(key);
      return () => {
        if (jobs.size !== 1) throw new Error('Expected one running game timer');
        jobs.values().next().value();
        const {tick, stars, state} = body.dataset;
        return [+tick, +stars, state, body.querySelector('#progress').innerText.replace(/\s/g, '')];
      };
    });
    for (const {id, name} of rows) {
      const choices = options.filter(option => option.replace(/^模拟\s*·\s*/, '') === name);
      assert.equal(choices.length, 1, name);
      await select.selectOption({label:choices[0]});
      assert.equal(await select.inputValue(), id);
      await preview.locator('[data-testid=start]').press('Enter');
      const frames = games[game].data.scenarios[id];
      let earned = 0;
      for (const {score, tick} of frames) {
        if (Number.isFinite(score) && score >= threshold / 100) earned++;
        const [second, stars, state, progress] = await step.evaluate(next => next());
        assert.deepEqual([second, stars, progress], [tick, earned, earned + '/' + goal], game + ' ' + name);
        if (earned === goal || tick === frames.length) {
          assert.equal(state, earned === goal ? 'complete' : 'ended');
          break;
        }
        assert(!['complete', 'ended'].includes(state));
      }
      assert(await preview.locator('#progress').isVisible());
    }
    await step.dispose();
    played.push(game);
  }

  async function check(escape) {
    const before = await snapshot();
    const {game, threshold, goal, title, palette} = before;
    const base = games[game].data.config;
    const changed = base.goal !== goal || base.threshold !== threshold / 100;
    const preview = page.frameLocator('#game').locator('#mynur-data');
    await page.waitForFunction(expected => {
      const payload = document.querySelector('#game').srcdoc.match(/id="mynur-data">([^<]+)<\/script>/);
      if (!payload) return false;
      const {config} = JSON.parse(payload[1]);
      return Object.keys(expected).every(key => config[key] === expected[key]);
    }, {title, threshold:threshold / 100, goal, palette});
    const frame = await page.locator('#game').elementHandle();
    const documentData = await preview.elementHandle();
    await enter('#signals');
    assert(await dialog.evaluate(el => el.matches(':modal') && el.contains(document.activeElement)));
    for (const selector of ['#beforeRules', '#currentRules']) {
      assert.equal(await page.isVisible(selector), changed);
    }
    await checkRows(game, threshold, goal);
    if (changed) {
      assert.equal(await page.getAttribute('#currentRules', 'aria-pressed'), 'true');
      for (const original of (escape ? [true, false] : [true])) {
        await enter(original ? '#beforeRules' : '#currentRules');
        assert.equal(await page.getAttribute('#beforeRules', 'aria-pressed'), String(original));
        assert.equal(await page.getAttribute('#currentRules', 'aria-pressed'), String(!original));
        if (original) await checkRows(game, Math.round(base.threshold * 100), base.goal);
        else await checkRows(game, threshold, goal);
        assert.deepEqual(await snapshot(), before);
      }
    }
    // Use the same settings in both games to cover wins and a full 36-second loss.
    const play = escape && threshold === 84 && goal === 6;
    const rows = play && await dialog.locator('[data-scenario]').evaluateAll(els => els.map(el => ({
      id:el.dataset.scenario, name:el.querySelector('strong').firstChild.textContent.trim()
    })));
    if (escape) await page.keyboard.press('Escape');
    else await enter('#signalsClose');
    await dialog.waitFor({state:'hidden'});
    assert(await page.locator('#signals').evaluate(el => el === document.activeElement));
    assert.deepEqual(await snapshot(), before);
    assert(await frame.evaluate(el => el === document.querySelector('#game')));
    assert(await documentData.evaluate(el => el === document.querySelector('#mynur-data')));
    if (play) await playScenarios(before, rows);
  }

  await check(true);
  const drafts = {};
  for (const [game, cases] of [['lighthouse', [[81,6], [84,6]]], ['racer', [[84,6], [0,20], [100,1]]]]) {
    await enter('[data-game=' + game + ']');
    await page.fill('#title', '课堂 ' + game);
    await enter('[data-palette=sunset]');
    await check(true); // Title and palette alone do not create rule changes.
    if (game === 'lighthouse') {
      await enter('#plus');
      await check(true); // Goal alone.
      await enter('#minus');
    }
    for (const [percent, goal] of cases) {
      await page.locator('#threshold').evaluate((el, value) => {
        el.value = value;
        el.dispatchEvent(new Event('input', {bubbles:true}));
        el.dispatchEvent(new Event('change', {bubbles:true}));
      }, percent);
      if (percent === 81) await check(false); // Threshold alone.
      const delta = goal - (await snapshot()).goal;
      for (let n = 0; n < Math.abs(delta); n++) await enter(delta > 0 ? '#plus' : '#minus');
      const state = await snapshot();
      assert.deepEqual([state.game, state.threshold, state.goal, state.guarded], [game, percent, goal, true]);
      drafts[game] = state;
      await check(percent === 84 || percent === 100);
    }
  }
  for (const [game, saved] of Object.entries(drafts)) {
    await enter('[data-game=' + game + ']');
    const current = await snapshot();
    for (const key of ['title', 'threshold', 'goal', 'palette', 'prediction']) assert.equal(current[key], saved[key]);
  }
  await enter('#reset');
  await enter('#replace');
  assert((await snapshot()).undo);
  await check(false);
  await enter('#undoReset');
  const restored = await snapshot();
  for (const key of ['title', 'threshold', 'goal', 'palette', 'prediction']) assert.equal(restored[key], drafts.racer[key]);
  await check(false); // Close while viewing the original rules, then export.
  assert.equal(downloads.length, 0);
  const [item] = await Promise.all([page.waitForEvent('download'), enter('#download')]);
  const html = readFileSync(await item.path(), 'utf8');
  const {config} = JSON.parse(html.match(/id="mynur-data">([^<]+)<\/script>/)[1]);
  assert.deepEqual([config.title, config.threshold, config.goal, config.palette],
    [restored.title, restored.threshold / 100, restored.goal, restored.palette]);
  assert.equal(downloads.length, 1);
  assert.deepEqual(played, ['lighthouse', 'racer']);
  assert.deepEqual(errors, []);
  console.log('Signal comparison and gameplay passed for both drafts and all four scenarios.');
} finally {
  await browser.close();
}
