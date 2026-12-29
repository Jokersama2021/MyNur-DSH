// SPDX-License-Identifier: Apache-2.0
// node tests/check-range-touch.mjs <unpacked classroom directory> <Chrome executable>
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';

const {chromium} = createRequire(import.meta.url)('playwright-core');
const [folder, executablePath] = process.argv.slice(2);
assert(folder && executablePath, 'Supply an unpacked classroom folder and Chrome path');
const browser = await chromium.launch({executablePath, headless:true, chromiumSandbox:true});
try {
  const page = await browser.newPage({offline:true, isMobile:true, hasTouch:true,
    viewport:{width:390,height:720}, reducedMotion:'reduce'});
  page.setDefaultTimeout(5000);
  const errors = [];
  page.on('pageerror', e=>errors.push(e.message));
  page.on('request', r=>{ if (!r.url().startsWith('file:')) errors.push('External request'); });
  const clock = new Date('2026-01-01T00:00:00Z');
  await page.clock.install({time:clock});
  await page.clock.pauseAt(new Date(+clock+1000));
  const cdp = await page.context().newCDPSession(page);
  const send = (type,...points)=>cdp.send('Input.dispatchTouchEvent',{
    type:'touch'+type, touchPoints:points.map(([x,y],id)=>({x,y,id:id+1}))
  });

  async function check(id, gesture, playing) {
    const replay = id==='slider';
    const url = pathToFileURL(join(folder, replay?'Replay.html':'00-Start.html'));
    url.search = '?gesture='+gesture+'-'+playing; // Fresh history entry for each gesture.
    await page.goto(url.href);
    if (playing) await page.locator('#play').tap();
    const range = page.locator('#'+id);
    const handoff = gesture.startsWith('drag-key');
    if (handoff) {
      await range.focus();
      await page.keyboard.down('ArrowRight');
    }
    await range.scrollIntoViewIfNeeded();
    const box = await range.boundingBox();
    const value = async ()=>Number(await range.inputValue());
    const initial = await value();
    const direction = replay ? -1 : 1;
    const fraction = gesture==='current' ? await range.evaluate(el=>
      (el.valueAsNumber-el.min)/(el.max-el.min)) : replay ? .78 : .28;
    const x = box.x + box.width*fraction, y = box.y + box.height/2;
    const label = [id,gesture,playing?'playing':'paused'].join(' ');
    // A preview can cross multiple steps. Only a committed seek gets a live announcement.
    if (replay) await page.locator('#readout').evaluate(el=>{
      window.announcements = [];
      new MutationObserver(records=>{
        for (const record of records) window.announcements.push(el.textContent);
      }).observe(el,{childList:true,characterData:true,subtree:true});
    });
    await send('Start',[x,y]);
    assert.equal(await value(),initial,label+' moved before intent');
    if (handoff) {
      const messages = await page.evaluate(()=>window.announcements.splice(0));
      assert.equal(messages.length,1,label);
      assert(messages[0].startsWith('第 '+initial+' 步，'));
    }
    if (gesture==='vertical') {
      for (const dy of [10,55,135]) await send('Move',[x,y-dy]);
    } else if (gesture==='pinch') {
      await send('Start',[x,y],[x+direction*40,y]);
      await send('Move',[x-direction*20,y],[x+direction*90,y]);
    } else if (gesture.startsWith('drag')) {
      for (const dx of [.08,.18,.25]) await send('Move',[x+direction*box.width*dx,y]);
      assert.notEqual(await value(),initial,label+' no live drag');
    } else if (gesture==='delayed-cancel') {
      await page.clock.runFor(1000); // A cancellation must not undo this tick.
    }
    if (handoff) await page.keyboard.up('ArrowRight');
    if (replay) assert.deepEqual(await page.evaluate(()=>window.announcements),[],label+' preview');
    if (gesture==='drag-play') {
      const preview = await value();
      await page.locator('#play').press('Space');
      assert.equal(await value(),preview,'Space lost the previewed step');
    }
    await send(gesture.endsWith('cancel')?'Cancel':'End');
    const seek = gesture==='tap' || gesture==='drag-key' || gesture==='drag' || gesture==='drag-play';
    const settled = await value();
    if (seek) assert.notEqual(settled,initial,label);
    else assert.equal(settled,initial+Number(gesture==='delayed-cancel'),label);
    const saved = ()=>page.evaluate(()=>history.state.mynurLesson?.questions[0].tick ??
      history.state.mynurReplay.index+1);
    assert.equal(await saved(),settled,label+' history');
    await page.clock.runFor(1000);
    const expected = settled + Number(playing && (!seek || gesture==='drag-play'));
    assert.equal(await value(),expected,label+' playback');
    assert.equal(await saved(),expected,label+' history after tick');
    if (replay) {
      const messages = await page.evaluate(()=>window.announcements);
      if (gesture==='drag-play') assert.equal(messages.pop(),'',label+' clear after resuming');
      assert.equal(messages.length,Number(seek),label+' announcements');
      if (seek) assert(messages[0].startsWith('第 '+settled+' 步，'),label+' wrong step');
    }
    assert.equal(Number((await page.textContent(replay?'#index':'#second')).match(/\d+/)[0]),expected,label);
  }
  for (const gesture of ['vertical','cancel','pinch','tap','drag']) {
    await check('cursor',gesture,false);
    await check('slider',gesture,false);
    await check('slider',gesture,true);
  }
  await check('slider','drag-cancel',false);
  await check('slider','drag-cancel',true);
  await check('slider','current',true);
  await check('slider','delayed-cancel',true);
  await check('slider','drag-play',true);
  await check('slider','drag-key-cancel',false);
  await check('slider','drag-key',false);

  // Switch by keyboard before releasing a mouse drag on the previous timeline.
  await page.setViewportSize({width:1366,height:860});
  const slider = page.locator('#slider');
  await slider.scrollIntoViewIfNeeded();
  const box = await slider.boundingBox();
  const move = fraction=>page.mouse.move(box.x+box.width*fraction,box.y+box.height/2);
  await move(.75);
  await page.mouse.down();
  const start = await slider.inputValue();
  await move(.6);
  assert.notEqual(await slider.inputValue(),start,'Mouse drag did not start');
  await page.locator('#grid').press('Enter');
  await move(.4);
  await page.mouse.up();
  assert.equal(await slider.inputValue(),'1','Old mouse drag moved the new timeline');
  assert(await page.locator('#grid:focus').count());
  await slider.press('ArrowRight');
  assert.equal(await slider.inputValue(),'2');
  assert.deepEqual(errors,[]);
  console.log('Lesson and replay touch gestures, history and playback passed.');
} finally { await browser.close(); }
