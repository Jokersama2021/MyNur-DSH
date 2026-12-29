// SPDX-License-Identifier: Apache-2.0
// node tests/check-lesson-display.mjs <unpacked classroom directory> <Chrome executable>
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';

const {chromium} = createRequire(import.meta.url)('playwright-core');
const [folder, executablePath] = process.argv.slice(2);
assert(folder && executablePath, 'Supply an unpacked classroom folder and Chrome path');
const browser = await chromium.launch({executablePath, headless:true, chromiumSandbox:true});
try {
  const page = await browser.newPage({offline:true, viewport:{width:390,height:844}, colorScheme:'light'});
  page.setDefaultTimeout(5000);
  await page.goto(pathToFileURL(join(folder, 'Lab.html')).href);
  await page.locator('a[href="#edit"]').press('Enter');
  await page.locator('#title').fill('');
  assert(await page.locator('#download').isDisabled());

  // Read rendered foregrounds against their opaque surfaces, including the dialog in the top layer.
  const readable = async (selector, surface = selector, focus = false) => {
    const ratio = await page.locator(selector).evaluate((el, {surface, focus}) => {
      const luminance = rgb => {
        const [r,g,b] = rgb.match(/^rgb\((\d+), (\d+), (\d+)\)$/).slice(1).map(n => {
          const s = Number(n) / 255;
          return s <= 0.04045 ? s/12.92 : ((s+0.055)/1.055)**2.4;
        });
        return 0.2126*r + 0.7152*g + 0.0722*b;
      };
      const css = getComputedStyle(el), box = el.getBoundingClientRect();
      if (!el.textContent.trim() || document.elementFromPoint(box.x+box.width/2, box.y+box.height/2) !== el) return 0;
      if (focus && (!el.matches(':focus-visible') || parseFloat(css.outlineWidth) < 2)) return 0;
      const a = luminance(focus ? css.outlineColor : css.color);
      const b = luminance(getComputedStyle(document.querySelector(surface)).backgroundColor);
      return (Math.max(a,b)+0.05)/(Math.min(a,b)+0.05);
    }, {surface, focus});
    assert(ratio >= (focus ? 3 : 4.5), selector + (focus ? ' focus' : ' text') + ' contrast ' + ratio);
  };
  const theme = async colorScheme => {
    await page.emulateMedia({colorScheme});
    await page.waitForFunction(scheme => getComputedStyle(document.documentElement).colorScheme === scheme, colorScheme);
    return page.locator('#edit').evaluate(el => getComputedStyle(el).backgroundColor);
  };
  const paper = await theme('light');
  assert.notEqual(await theme('dark'), paper);
  await readable('#error', '#edit');
  await page.locator('#reset').press('Enter');
  for (const scheme of ['dark', 'light']) {
    await theme(scheme);
    await readable('#replace');
    await readable('#cancel', '#confirm', true);
  }
  assert.equal(await page.locator('#edit').evaluate(el => getComputedStyle(el).backgroundColor), paper);
  await page.keyboard.press('Escape');
  assert(await page.locator('#reset:focus').count());
  await readable('#error', '#edit');
  console.log('Live theme change, title error, dialog text and keyboard focus passed.');

  // Check the active challenge before Tab can scroll a clipped action into view.
  for (const viewport of [{width:1024,height:600}, {width:844,height:390}]) {
    const lesson = await browser.newPage({offline:true, viewport, reducedMotion:'reduce'});
    await lesson.goto(pathToFileURL(join(folder, '00-Start.html')).href);
    for (const presses of [1,3]) {
      for (let i=0; i<presses; i++) await lesson.locator('#minus').press('Enter');
      for (const selector of ['#question','#goal','#threshold','#feedback','#why','#reading','.canvas','#next']) {
        const box = await lesson.locator(selector).boundingBox();
        assert(box && box.x>=0 && box.y>=0 && box.x+box.width<=viewport.width && box.y+box.height<=viewport.height,
          selector+' outside '+viewport.width+'×'+viewport.height+' classroom viewport');
      }
      await lesson.keyboard.press('Tab'); // Raise threshold
      await lesson.keyboard.press('Tab');
      assert(await lesson.locator('#next:focus').count());
      await lesson.keyboard.press('Enter');
      assert(await lesson.locator('#question:focus').count());
    }
    if (viewport.width===1024) {
      await lesson.setViewportSize({width:1024,height:768});
      await lesson.addStyleTag({content:'html{font-size:125%}'});
      await lesson.locator('#no').press('Enter');
      assert.equal(await lesson.textContent('#caption'),'三题全部完成');
      for (const selector of ['#question','#reading','#feedback','#workshop']) {
        const box = await lesson.locator(selector).boundingBox();
        assert(box && box.y>=0 && box.y+box.height<=768,selector+' outside the large-text projection');
      }
      // A slightly taller viewport must not push the focused restart action off screen.
      await lesson.keyboard.press('Tab');
      assert(await lesson.locator('#workshop:focus').count());
      await lesson.keyboard.press('Tab');
      for (const [width,height] of [[1024,800],[1024,801],[1000,768]]) {
        await lesson.setViewportSize({width,height});
        assert(await lesson.locator('#next:focus').evaluate(e=>{
          const r=e.getBoundingClientRect();
          return r.top>=0 && r.bottom<=innerHeight;
        }), 'Restart focus outside '+width+'×'+height);
      }
      // Selection must stay distinct from the keyboard focus after Tab.
      for (const colorScheme of ['light','dark']) {
        await lesson.emulateMedia({forcedColors:'active',colorScheme});
        assert(await lesson.locator('#minus:disabled').evaluate(e=>getComputedStyle(e).borderStyle==='dashed'));
        await lesson.locator('#yes').press('Enter');
        for (const focus of ['yes','no']) {
          if (focus==='no') await lesson.keyboard.press('Tab');
          assert(await lesson.locator('#'+focus+':focus-visible').count());
          assert(await lesson.locator('#yes[aria-pressed=true]').evaluate(e=>
            getComputedStyle(e).textDecorationLine==='underline'));
          assert.deepEqual(await lesson.locator('.choices button').evaluateAll(buttons=>
            buttons.filter(e=>getComputedStyle(e).outlineStyle!=='none').map(e=>e.id)),[focus]);
        }
      }
      await lesson.locator('#reset').press('Enter');
      assert(await lesson.locator('.steps button:disabled').first().evaluate(e=>
        getComputedStyle(e,'::before').borderStyle==='dashed'));
    }
    await lesson.close();
  }
  console.log('Projected lesson, chart and keyboard progression passed.');

  for (const javaScriptEnabled of [false, true]) {
    const page = await browser.newPage({offline:true, javaScriptEnabled, viewport:{width:320,height:568}});
    page.setDefaultTimeout(5000);
    for (const file of ['00-Start.html','Lab.html','Replay.html']) {
      await page.goto(pathToFileURL(join(folder, file)).href);
      const note = page.locator('noscript');
      assert.equal(await note.count(), 1, file);
      if (javaScriptEnabled) {
        assert(await note.isHidden(), file);
        continue;
      }
      const hint = file === 'Lab.html' ? note : note.locator('p');
      const text = await hint.innerText();
      assert.match(text, /先解压/, file);
      assert.match(text, /JavaScript/i, file);
      assert(await hint.isVisible() && await hint.evaluate(el => {
        const r = el.getBoundingClientRect();
        return r.top >= 0 && r.bottom <= innerHeight && r.left >= 0 && r.right <= innerWidth &&
          el.scrollWidth <= el.clientWidth && el.scrollHeight <= el.clientHeight &&
          el.contains(document.elementFromPoint(r.x + r.width/2, r.y + r.height/2));
      }), file + ' needs an unobscured first-screen hint');
      if (file === '00-Start.html') {
        await page.keyboard.press('Tab');
        assert(await page.locator('#workshop:focus').count(), 'skip inactive controls without scripts');
        await page.keyboard.press('Tab');
        assert(await page.locator('a[href="Replay.html"]:focus').count());
      }
    }
    await page.close();
  }
  console.log('320x568: three offline pages passed with JavaScript off and on.');
} finally {
  await browser.close();
}

// The workshop can grow a second row when the browser enforces larger fonts.
{
  const browser = await chromium.launch({executablePath, headless:true, chromiumSandbox:true,
    args:['--blink-settings=minimumFontSize=24,minimumLogicalFontSize=24']});
  try {
    const page = await browser.newPage({offline:true, acceptDownloads:true,
      viewport:{width:320, height:568}, reducedMotion:'reduce'});
    await page.route('**/*', r => /^(file|blob|about|data):/.test(r.request().url()) ? r.continue() : r.abort());
    page.setDefaultTimeout(5000);
    const start = pathToFileURL(join(folder, '00-Start.html')).href;
    const enter = selector => page.locator(selector).press('Enter');
    await page.goto(start);
    for (const id of ['minus','next','minus','minus','minus','workshop']) await enter('#'+id);
    await page.locator('#download:enabled').waitFor();
    const canGoBack = await page.evaluate(() => Boolean(globalThis.navigation?.currentEntry &&
      navigation.entries()[navigation.currentEntry.index-1]?.url && globalThis.NavigateEvent &&
      'sourceElement' in NavigateEvent.prototype));
    assert.equal(await page.locator('#return-lesson').isVisible(), canGoBack);
    assert(await page.evaluate(() => {
      // A flex item can shrink while the actual title still paints under a button.
      const range = document.createRange();
      range.selectNodeContents(document.querySelector('header h1'));
      const t = range.getBoundingClientRect(), b = document.querySelector('#reopen').getBoundingClientRect();
      return (t.right <= b.left || t.bottom <= b.top) && document.documentElement.scrollWidth <= innerWidth;
    }), 'Title overlaps the open button or the header overflows');
    const [file] = await Promise.all([page.waitForEvent('download'), enter('#download')]);
    await file.path();
    await enter('a[href="#edit"]');
    await page.waitForFunction(() => location.hash === '#edit');
    await page.keyboard.press('Tab');
    await page.keyboard.press('Tab');
    assert(await page.locator('#title').evaluate(el => {
      const r = el.getBoundingClientRect();
      return el === document.activeElement && r.top >= document.querySelector('header').getBoundingClientRect().bottom &&
        el === document.elementFromPoint(r.x + r.width/2, r.y + r.height/2);
    }), 'The download notice obscures keyboard focus');
    if (canGoBack) await enter('#return-lesson');
    else {
      // The settings link added an anchor to this local history.
      await page.goBack();
      await page.goBack();
    }
    await page.waitForURL(start);
    assert.equal(await page.locator('#threshold').textContent(), '81%');
    console.log('Large-text headings, download notice and focus passed.');
  } finally { await browser.close(); }
}
