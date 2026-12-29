// SPDX-License-Identifier: Apache-2.0
// node teaching/check-review.mjs <extracted workspace root> <Chrome executable>
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';

const {chromium} = createRequire(import.meta.url)('playwright-core');
const [folder, executablePath] = process.argv.slice(2);
assert(folder && executablePath, 'Supply the workspace containing 00-Start.html and the browser path');
const url = pathToFileURL(join(folder, '00-Start.html')).href;
const good = ['a', 'port-7_kept', 'con-', 'com10', 'a'.repeat(40)];
const bad = ['', 'a'.repeat(41), 'A', '1a', '_a', ' a', 'a ', 'a b', 'a\tb', 'a\n', 'a\nb',
  'a\r\nb', 'a\u2028b', 'a\u200b', 'a.b', '../book', 'game/index.html', 'C:\\Demo\\book',
  'workshop83.html', 'con', 'prn', 'aux', 'nul'];
for (let i=0; i<10; i++) bad.push('com'+i, 'lpt'+i);

// Install before navigation. Never forward a clipboard operation to the browser.
function isolateClipboard() {
  const state = {mode:'locked', writes:[], blocked:0};
  const block = () => { state.blocked++; throw new Error('Unexpected clipboard access'); };
  const api = Object.freeze({read:block, readText:block, write:block, writeText(value) {
    state.writes.push(value);
    const error = new DOMException('Test denial', 'NotAllowedError');
    if (state.mode === 'denied') return Promise.reject(error);
    if (state.mode === 'success') return Promise.resolve();
    if (state.mode !== 'pending') return block();
    return new Promise((resolve, reject) => {
      state.finish = fail => fail ? reject(error) : resolve();
    });
  }});
  for (const target of [navigator, Navigator.prototype]) {
    Object.defineProperty(target, 'clipboard', {configurable:false, get() {
      if (state.mode === 'locked') return block();
      return state.mode === 'missing' ? undefined : api;
    }});
  }
  for (const target of [document, Document.prototype]) {
    Object.defineProperty(target, 'execCommand', {value:block, configurable:false, writable:false});
  }
  for (const type of ['copy','cut','paste']) addEventListener(type, event => {
    event.preventDefault();
    event.stopImmediatePropagation();
    state.blocked++;
  }, {capture:true, passive:false});
  Object.defineProperty(window, '__reviewTest', {value:state});
}

const browser = await chromium.launch({executablePath, headless:true, chromiumSandbox:true});
try {
  const context = await browser.newContext({offline:true, serviceWorkers:'block', permissions:[],
    acceptDownloads:false, reducedMotion:'reduce', viewport:{width:320, height:568}});
  context.setDefaultTimeout(5000);
  const errors = [];
  await context.route('**/*', route => {
    if (route.request().url() === url) return route.continue();
    errors.push('Unexpected request');
    return route.abort();
  });
  await context.addInitScript(isolateClipboard);
  const page = await context.newPage();
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(url);
  assert(await page.evaluate(() => !!window.__reviewTest), 'Clipboard guards missing');
  const field = page.locator('textarea#project-id'), output = page.locator('textarea#review-output');
  const copy = page.locator('#review-copy'), status = page.locator('#review-status');
  const focus = () => page.evaluate(() => document.activeElement.id);
  async function choose(id) {
    const radio = page.locator('#'+id);
    if (!await radio.isChecked()) await radio.evaluate(el => el.labels[0].click());
    assert(await radio.isChecked(), id);
  }
  await page.locator('#review > summary').press('Enter');
  assert(await page.locator('#kind-game').isChecked());
  assert.equal(await field.inputValue(), '');
  assert(await output.evaluate(el => el.readOnly && !el.disabled));
  assert.equal(await status.getAttribute('role'), 'status');

  for (const en of [false, true]) {
    await choose(en ? 'lang-en' : 'lang-zh');
    assert.equal(await page.locator('html').getAttribute('lang'), en ? 'en' : 'zh-CN');
    for (const kind of ['game','reader']) {
      await choose('kind-'+kind);
      for (const id of good) {
        await field.fill(id);
        const text = await output.inputValue();
        assert(text.includes('"'+id+'"'), id);
        assert.deepEqual(text.match(/validate_(?:ssvep_)?project/g),
          [kind === 'game' ? 'validate_project' : 'validate_ssvep_project']);
        assert.match(text, en ? /read-only/i : /只读/);
        assert.doesNotMatch(text, /(?:create|simulate)_(?:ssvep_)?project|rehearse_experiment/);
        assert(await output.isVisible() && await copy.isEnabled());
      }
      for (const id of bad) {
        await field.fill(id);
        assert.equal(await field.inputValue(), id.replace(/\r\n?/g, '\n'), 'Input silently changed');
        assert.equal(await output.inputValue(), '', JSON.stringify(id));
        assert(await copy.isDisabled(), JSON.stringify(id));
        if (id) assert.match(await page.locator('#review-error').innerText(), en ? /[a-z]{2}/i : /[\u4e00-\u9fff]/);
      }
    }
    await field.fill('harbor7');
    await choose('kind-html');
    assert(await page.locator('#html-review').isVisible());
    assert.equal(await output.inputValue(), '');
    assert(await copy.isDisabled());
    await page.locator('#kind-html').press('Tab');
    assert.equal(await focus(), 'inspect-command');
    const command = page.locator('#inspect-command');
    assert.match(await command.inputValue(), /connect\.py --inspect '[^']+\.html' --show-settings/);
    assert(await command.evaluate(el => el.readOnly && el.selectionStart === 0 && el.selectionEnd === el.value.length));
    await choose('kind-game');
    assert.equal(await field.inputValue(), 'harbor7');
    for (const mode of ['success','missing','denied']) {
      await startCopy(mode);
      if (mode === 'success') {
        assert.match(await status.innerText(), en ? /copied/i : /已复制/);
        assert.equal(await focus(), 'review-copy');
      } else {
        assert.match(await status.innerText(), en ? /manually/i : /手动/);
        assert(await output.evaluate(el => el === document.activeElement &&
          el.selectionStart === 0 && el.selectionEnd === el.value.length));
      }
    }
  }

  async function startCopy(mode) {
    await field.press('Enter');
    assert.equal(await focus(), 'review-copy');
    const request = await output.inputValue();
    assert(request.includes('harbor7') && request.includes('validate_project'));
    await page.evaluate(mode => { window.__reviewTest.mode = mode; }, mode);
    await page.keyboard.press('Space');
    const writes = await page.evaluate(() => {
      window.__reviewTest.mode = 'locked';
      return window.__reviewTest.writes.splice(0);
    });
    assert.deepEqual(writes, mode === 'missing' ? [] : [request], mode);
  }

  // A pending system copy must not trap a student who needs the new text.
  await field.fill('harbor7');
  await startCopy('pending');
  await field.fill('port8');
  await copy.press('Space');
  assert.equal(await focus(), 'review-output');
  assert(await output.evaluate(el => el.selectionStart === 0 && el.selectionEnd === el.value.length));
  assert.deepEqual(await page.evaluate(() => window.__reviewTest.writes), []);
  await page.evaluate(() => window.__reviewTest.finish(false));
  await page.locator('#review-copy[aria-busy=true]').waitFor({state:'hidden'});
  assert.doesNotMatch(await status.innerText(), /已复制|copied/i);
  assert.match(await status.innerText(), /重新复制|copy .* again/i);

  // Neither outcome of a stale operation may steal focus or describe the new request.
  for (const action of ['rename','language']) for (const fail of [false,true]) {
    await choose('lang-zh');
    await field.fill('harbor7');
    await startCopy('pending');
    assert.equal(await copy.getAttribute('aria-busy'), 'true');
    assert.doesNotMatch(await status.innerText(), /已复制/);
    if (action === 'rename') await field.fill('port8');
    else await page.locator('#lang-zh').press('ArrowRight');
    const target = action === 'rename' ? 'project-id' : 'lang-en';
    assert.equal(await focus(), target);
    assert.match(await output.inputValue(), action === 'rename' ? /port8/ : /read-only/i);
    await page.evaluate(fail => window.__reviewTest.finish(fail), fail);
    await page.locator('#review-copy[aria-busy=true]').waitFor({state:'hidden'});
    assert.match(await status.innerText(), action === 'rename' ? /重新复制/ : /copy .* again/i);
    assert.equal(await focus(), target);
  }
  assert.equal(await page.evaluate(() => window.__reviewTest.blocked), 0);
  assert.equal(page.url(), url);
  assert.deepEqual(errors, []);
  console.log('Offline review IDs, languages, project types and isolated clipboard checks OK');
} finally {
  await browser.close();
}
