// SPDX-License-Identifier: Apache-2.0
// Optional offline test with playwright-core and Chrome touch emulation.
// node tests/check-lesson-touch.mjs <unpacked classroom directory> <Chrome executable>
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';

const {chromium} = createRequire(import.meta.url)('playwright-core');
const [folder, executablePath] = process.argv.slice(2);
assert(folder && executablePath, 'Supply an unpacked classroom folder and Chrome path');
const browser = await chromium.launch({executablePath, headless:true, chromiumSandbox:true});
try {
  const context = await browser.newContext({offline:true, serviceWorkers:'block',
    viewport:{width:390, height:844}, isMobile:true, hasTouch:true, reducedMotion:'reduce'});
  const errors = [];
  context.on('request', r => {
    if (!/^(file|blob|about|data):/.test(r.url())) errors.push('external request');
  });
  const page = await context.newPage();
  page.on('pageerror', error => errors.push(error.message));
  page.setDefaultTimeout(5000);
  await page.goto(pathToFileURL(join(folder, '00-Start.html')).href);
  assert(await page.evaluate(() => navigator.maxTouchPoints > 0 && !!window.PointerEvent),
    'Chrome must support multi-touch pointer emulation');
  const cdp = await context.newCDPSession(page);
  const touch = (phase, ...touchPoints) => cdp.send('Input.dispatchTouchEvent',
    {type:'touch' + phase, touchPoints});
  const graph = page.locator('#columns');
  const cursor = page.locator('#cursor');
  const tick = async () => Number(await cursor.inputValue());
  await graph.evaluate(g => g.scrollIntoView({block:'center', behavior:'instant'}));
  const box = await graph.boundingBox();
  const finger = (fraction, dy = 0, id = 1) => ({
    x:Math.round(box.x + fraction * box.width), y:Math.round(box.y + box.height / 2 + dy), id
  });

  // Press on the page: locator.press would focus the slider and hide a lost focus.
  const initial = await tick();
  await touch('Start', finger(.25));
  await touch('End');
  const tapped = await tick();
  assert.notEqual(tapped, initial, 'touch tap must select a different second');
  await page.keyboard.press('ArrowRight');
  const afterKey = await tick();

  // A short pinch can end before Chrome takes over and emits pointercancel.
  await page.evaluate(() => {
    document.addEventListener('pointerdown', e => {
      if (e.pointerType === 'touch' && !e.isPrimary) window.secondTouch = true;
    }, true);
  });
  await touch('Start', finger(.45));
  await touch('Start', finger(.45), finger(.55, 0, 2));
  await touch('Move', finger(.44), finger(.56, 0, 2));
  await touch('End');
  assert(await page.evaluate(() => window.secondTouch), 'Chrome did not deliver a second touch');
  const afterPinch = await tick();

  // A key during a provisional selection must not persist a cancelled preview.
  await cursor.focus();
  const [beforeScroll, range] = await page.evaluate(() => [scrollY, document.documentElement.scrollHeight - innerHeight]);
  assert(range > 0, 'touch fixture needs a scrollable page');
  const dy = beforeScroll > range / 2 ? 1 : -1;
  await touch('Start', finger(.7));
  await page.keyboard.press('ArrowRight');
  await touch('Move', finger(.7, dy * 65));
  await touch('Move', finger(.7, dy * 115));
  await touch('End');
  await page.waitForFunction(y => scrollY !== y, beforeScroll);
  const cancelled = await tick();
  await page.reload();
  const restored = await tick();
  assert.deepEqual(errors, []);
  assert.deepEqual({afterKey, afterPinch, cancelled, restored},
    {afterKey:tapped + 1, afterPinch:afterKey, cancelled:afterPinch, restored:cancelled});
  console.log('Lesson touch checks passed');
} finally {
  await browser.close();
}
