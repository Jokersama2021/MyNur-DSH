// SPDX-License-Identifier: Apache-2.0
// node tests/check-replay-pause.mjs <Replay.html> <Chrome executable>
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';

const {chromium} = createRequire(import.meta.url)('playwright-core');
const [file, executablePath] = process.argv.slice(2);
assert(file && executablePath,'Supply Replay.html and Chrome path');
const browser = await chromium.launch({executablePath,headless:true,chromiumSandbox:true});
try {
  const errors = [];
  for (const [width,height,touch] of [[390,640,true],[360,720,false],[320,568,true],[568,320,false]]) {
    const page = await browser.newPage({offline:true,hasTouch:true,reducedMotion:'reduce',viewport:{width,height}});
    page.setDefaultTimeout(4000);
    page.on('pageerror', e=>errors.push(e.message));
    page.on('request', r=>{ if (!/^(file|about|data):/.test(r.url())) errors.push('External request'); });
    await page.clock.install();
    await page.goto(pathToFileURL(file).href);
    const play = page.locator('#play'), compare = page.locator('#compare');
    const activate = button=>touch ? button.tap() : button.press('Space');
    const step = ()=>page.locator('#slider').inputValue();
    const visible = async button=>{
      const box = await button.boundingBox();
      assert(box && box.y>=0 && box.y+box.height<=height,width+' '+JSON.stringify(box));
    };
    await activate(page.locator('#reset'));
    await activate(play);
    await activate(compare);
    assert(await compare.evaluate(e=>document.activeElement===e));
    await visible(compare);
    const start = await step();
    if (height>=640) {
      await visible(play);
      assert.match(await play.textContent(),/暂停/);
      await page.clock.runFor(3100);
      assert.notEqual(await step(),start);
      await visible(play);
      await visible(compare);
      await activate(play);
    } else {
      assert.match(await compare.textContent(),/已暂停/);
      assert.match(await page.textContent('#readout'),/已暂停/);
      await page.clock.runFor(1100);
      assert.equal(await step(),start);
      assert(await compare.evaluate(e=>document.activeElement===e));
    }
    const paused = await step();
    await page.clock.runFor(1200);
    assert.equal(await step(),paused);
    await activate(play);
    assert.doesNotMatch(await compare.textContent(),/已暂停/);
    assert.doesNotMatch(await page.textContent('#readout'),/已暂停/);
    await page.evaluate(()=>scrollTo(0,0));
    await page.clock.runFor(1100);
    assert.notEqual(await step(),paused);
    assert.equal(await page.evaluate(()=>scrollY),0);
    if (width===320) {
      // A keyboard comparison can interrupt a touch preview. Cancel back to the
      // committed frame before checking the controls and announcing the counts.
      await compare.press('Enter');
      const cdp = await page.context().newCDPSession(page);
      const slider = page.locator('#slider');
      for (const action of ['end','mode','scene']) {
        await page.locator('#reset').press('Enter');
        await play.press('Enter');
        const box = await slider.boundingBox();
        const send = (type,x)=>cdp.send('Input.dispatchTouchEvent',{type,touchPoints:
          x ? [{x:box.x+box.width*x,y:box.y+box.height/2}] : []});
        await send('touchStart',0.1);
        await send('touchMove',0.5);
        await send('touchMove',0.7);
        assert(Number(await step())>5);
        await compare.press('Space');
        await send('touchCancel');
        assert(await compare.evaluate(e=>document.activeElement===e));
        assert.match(await compare.textContent(),/已暂停/);
        assert.match(await page.textContent('#readout'),/原设置已发 0 条指令/);
        await page.clock.runFor(1100);
        assert.equal(await step(),'1');
        if (action==='end') await slider.press('End');
        if (action==='mode') await page.locator('#grid').click();
        if (action==='scene') await page.selectOption('#scenario','sequence');
        assert.doesNotMatch(await compare.textContent(),/已暂停/);
        assert.doesNotMatch(await page.textContent('#readout'),/已暂停/);
        await compare.press('Enter');
        assert.equal(await page.textContent('#readout'),'');
      }
    }
    await page.close();
  }
  assert.deepEqual(errors,[]);
  console.log('Replay comparison, pause and resume OK');
} finally {
  await browser.close();
}
