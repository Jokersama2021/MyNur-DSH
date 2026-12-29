// SPDX-License-Identifier: Apache-2.0
// node tests/check-workshop-touch.mjs <unpacked classroom directory> <Chrome executable>
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';

const {chromium} = createRequire(import.meta.url)('playwright-core');
const [folder, executablePath] = process.argv.slice(2);
assert(folder && executablePath, 'Supply an unpacked classroom folder and Chrome path');
const browser = await chromium.launch({executablePath, headless:true, chromiumSandbox:true});
try {
  const context = await browser.newContext({offline:true, hasTouch:true, isMobile:true,
    deviceScaleFactor:2, reducedMotion:'reduce'});
  const errors = [];
  await context.route('**/*', route => {
    if (/^(file|blob|about|data):/.test(route.request().url())) return route.continue();
    errors.push('external request');
    return route.abort();
  });
  for (const [width, height] of [[320,568], [390,844]]) {
    const page = await context.newPage();
    page.on('pageerror', error => errors.push(error.message));
    page.setDefaultTimeout(4000);
    await page.setViewportSize({width, height});
    await page.goto(pathToFileURL(join(folder, '00-Start.html')).href);
    const tap = selector => page.locator(selector).tap();
    for (const id of ['minus','next','minus','minus','minus','workshop']) await tap('#'+id);
    await tap('a[href="#edit"]');
    await tap('#plus');
    const range = page.locator('#threshold');
    const value = async () => Number(await range.inputValue());
    const check = async level => {
      assert.equal(await value(), level);
      assert.equal(await page.textContent('#percent'), level + '%');
      assert.equal(await range.getAttribute('aria-valuetext'), level + '%');
    };
    const cdp = await context.newCDPSession(page);
    const touch = (type, ...touchPoints) => cdp.send('Input.dispatchTouchEvent', {type, touchPoints});
    const drag = async (from, to, dy, target=range) => {
      const box = await target.boundingBox();
      const finger = t => ({x:box.x + (from + (to-from)*t)*box.width, y:box.y + box.height/2 + dy*t, id:1});
      await touch('touchStart', finger(0));
      for (let i=1; i<=8; i++) await touch('touchMove', finger(i/8));
      await touch('touchEnd');
    };
    const scrollOverTrack = async level => {
      const y = await page.evaluate(() => scrollY);
      await drag(.28, .285, -135);
      await page.waitForFunction(start => scrollY > start, y);
      await check(level);
    };

    // A vertical swipe on the track must scroll without becoming a rule edit.
    await scrollOverTrack(81);
    assert.equal(await page.textContent('#goal'), '6 星');
    await tap('#reset');
    // Dragging the confirmation button must neither scroll the draft nor accept the reset.
    const draftY = await page.evaluate(() => scrollY);
    await drag(.5, .5, height/5, page.locator('#replace'));
    await page.evaluate(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done))));
    assert.equal(await page.evaluate(() => scrollY), draftY, 'Do not scroll behind the confirmation');
    assert(await page.locator('#confirm').isVisible());
    await tap('#replace');
    await scrollOverTrack(60);
    assert(await page.locator('#undoReset').isVisible());
    await tap('#undoReset');
    await check(81);
    assert.equal(await page.textContent('#goal'), '6 星');

    // A second finger may land and leave before Chrome starts zooming.
    await range.scrollIntoViewIfNeeded();
    const box = await range.boundingBox();
    const point = (fraction, id=1) => ({x:box.x + box.width*fraction, y:box.y + box.height/2, id});
    await touch('touchStart', point(.28));
    await touch('touchStart', point(.28), point(.72,2));
    await touch('touchEnd');
    await check(81);
    await touch('touchStart', point(.28));
    await touch('touchMove', point(.52));
    await touch('touchMove', point(.64));
    await touch('touchCancel');
    await check(81);
    await page.touchscreen.tap(box.x + box.width/2, box.y + box.height/2);
    const tapped = await value();
    assert(Math.abs(tapped-50) <= 1);
    await drag(.5, .7, 1);
    const moved = await value();
    assert(moved > 65 && moved < 75);
    await check(moved);
    await range.press('ArrowRight');
    await check(moved+1);

    // The comparison button must not steal taps inside the bottom of the slider.
    await range.scrollIntoViewIfNeeded();
    const edge = await range.boundingBox();
    const x = edge.x + edge.width/2, y = edge.y + edge.height - 2;
    assert(await page.locator('#signals').isVisible());
    await page.touchscreen.tap(x,y);
    assert(!(await page.locator('#signalsDialog').isVisible()), 'Slider tap opened the comparison');
    const edgeValue = await value();
    assert(Math.abs(edgeValue-50) <= 1);
    await check(edgeValue);
    // Jump to the controls without navigating, even after rotating a short phone.
    const jump = page.locator('#toControls');
    if (width === 320) {
      await tap('#back');
      // With a download notice, the sticky header must leave room for both ends of the game.
      await Promise.all([page.waitForEvent('download'), tap('#download')]);
      await jump.tap();
      const scenario = await page.frameLocator('#game').locator('#scenario').boundingBox();
      assert(await page.evaluate(b => b.y >= 0 && b.y+b.height <= innerHeight &&
        document.elementFromPoint(b.x+b.width/2, b.y+b.height/2)?.id === 'game', scenario),
        'Download notice obscures the signal selector after jumping to controls');
      assert(await page.textContent('#notice'));
      for (const key of ['Tab','Shift+Tab']) {
        for (let i=0; i<12 && await page.evaluate(() => document.activeElement.id === 'game'); i++) {
          await page.keyboard.press(key);
        }
        assert(await page.evaluate(() => {
          const header = document.querySelector('header');
          const target = document.activeElement;
          const r = target.getBoundingClientRect();
          return target.id !== 'game' && getComputedStyle(header).position === 'sticky' &&
            r.top >= header.getBoundingClientRect().bottom && r.bottom <= innerHeight;
        }), key + ' should restore the toolbar without obscuring focus');
        await jump.press('Enter');
      }
      const entries = await page.evaluate(() => history.length);
      for (const [game, start] of [['lighthouse','#launch'], ['racer','#go']]) {
        if (game === 'racer') {
          await page.evaluate(() => scrollTo(0,0));
          await tap('[data-game=racer]');
        }
        const launch = page.frameLocator('#game').locator(start);
        await launch.waitFor();
        for (const landscape of [false,true]) {
          await page.setViewportSize(landscape ? {width:height, height:width} : {width,height});
          await page.evaluate(() => scrollTo(0,0));
          if (landscape) await jump.press('Enter');
          else await jump.tap();
          assert(await page.evaluate(count => history.length === count &&
            document.activeElement === document.querySelector('#game'), entries));
          const box = await launch.boundingBox();
          assert(await page.evaluate(b => b.y >= 0 && b.y+b.height <= innerHeight &&
            document.elementFromPoint(b.x+b.width/2, b.y+b.height/2)?.id === 'game', box),
            game + ' start button should be visible and reachable');
        }
      }
      await page.setViewportSize({width:390, height:844});
    }
    await jump.waitFor({state:'hidden'});
    if (width === 320) {
      // A soft keyboard can leave only a few lines above the keys.
      await page.setViewportSize({width,height});
      await page.evaluate(() => scrollTo(0,0));
      await tap('a[href="#edit"]');
      await tap('#title');
      await page.setViewportSize({width,height:248});
      await page.keyboard.press('Control+a');
      await page.keyboard.press('Backspace');
      await page.locator('#error').waitFor();
      assert(await page.evaluate(() => document.activeElement.id === 'title' &&
        document.querySelector('#title').getBoundingClientRect().top >= 0 &&
        document.querySelector('#error').getBoundingClientRect().bottom <= innerHeight),
        'Keep the active title and its error above the keyboard');
      await page.keyboard.insertText('星');
      await page.locator('#error').waitFor({state:'hidden'});
      assert(await page.isEnabled('#download'));
      await cdp.send('Input.imeSetComposition', {text:'空', selectionStart:1, selectionEnd:1});
      assert(await page.isDisabled('#download'));
      await cdp.send('Input.insertText', {text:'空'});
      await page.waitForFunction(() => document.querySelector('#game').title.endsWith('星空'));
      await page.keyboard.press('Tab');
      await page.evaluate(() => scrollTo(0,0));
      await page.setViewportSize({width,height});
      await page.evaluate(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done))));
      assert.equal(await page.evaluate(() => scrollY), 0, 'Do not scroll back to a blurred title');
    }
    await page.close();
  }
  assert.deepEqual(errors, []);
  console.log('Workshop touch checks passed');
} finally {
  await browser.close();
}
