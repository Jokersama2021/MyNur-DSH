// SPDX-License-Identifier: Apache-2.0
// node tests/check-workshop-pointer.mjs <unpacked classroom directory> <Chrome executable>
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';

const {chromium} = createRequire(import.meta.url)('playwright-core');
const [folder, executablePath] = process.argv.slice(2);
assert(folder && executablePath, 'Supply an unpacked classroom folder and Chrome path');
const browser = await chromium.launch({executablePath, headless:true, chromiumSandbox:true});
try {
  const context = await browser.newContext({offline:true, viewport:{width:1280, height:800}, reducedMotion:'reduce'});
  const errors = [];
  await context.route('**/*', route => {
    if (/^(file|blob|about|data):/.test(route.request().url())) return route.continue();
    errors.push('external request');
    return route.abort();
  });
  const page = await context.newPage();
  page.on('pageerror', error => errors.push(error.message));
  page.setDefaultTimeout(4000);
  await page.goto(pathToFileURL(join(folder, 'Lab.html')).href + '?lesson=84');
  const range = page.locator('#threshold');
  const press = async (selector, backwards = false) => {
    const target = page.locator(selector);
    for (let count = 0; count < 24; count++) {
      if (await target.evaluate(el => el === document.activeElement)) {
        await page.keyboard.press('Enter');
        return;
      }
      await page.keyboard.press(backwards ? 'Shift+Tab' : 'Tab');
    }
    assert.fail('Cannot reach ' + selector + ' while dragging');
  };
  const move = async fraction => {
    const box = await range.boundingBox();
    // The native Chromium thumb stops half a thumb width from either end.
    await page.mouse.move(box.x + 8 + (box.width - 16) * fraction, box.y + box.height / 2);
  };
  const hold = async (fraction = .5) => {
    await move(fraction);
    await page.mouse.down();
    assert(await range.evaluate(el => el === document.activeElement && el.matches(':active')));
  };
  const finish = async expected => {
    assert.equal(await range.inputValue(), expected);
    await move(.25);
    await page.mouse.up();
    assert.equal(await range.inputValue(), expected, 'An old drag edited the replacement draft');
    assert.equal(await page.textContent('#percent'), expected + '%');
  };

  await hold();
  await move(.65);
  const lighthouse = await range.inputValue();
  assert.notEqual(lighthouse, '84');
  await press('[data-game="racer"]');
  await finish('84');
  assert.equal(await page.locator('[data-game][data-changed]').getAttribute('data-game'), 'lighthouse');

  await hold();
  const racer = await range.inputValue();
  assert.notEqual(racer, '84');
  await press('#reset', true);
  await press('#replace');
  await finish('60');
  assert(await page.locator('#undoReset').isVisible());

  await hold(.6);
  await press('#undoReset', true);
  await finish(racer);
  await page.locator('[data-game="lighthouse"]').press('Enter');
  assert.equal(await range.inputValue(), lighthouse);
  await range.press('ArrowRight');
  assert.equal(Number(await range.inputValue()), Number(lighthouse) + 1);
  assert.deepEqual(errors, []);
  console.log('Workshop mouse and keyboard draft checks passed');
} finally {
  await browser.close();
}
