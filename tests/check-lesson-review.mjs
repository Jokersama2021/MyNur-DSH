// SPDX-License-Identifier: Apache-2.0
// node tests/check-lesson-review.mjs <unpacked classroom directory> <Chrome executable>
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';

const {chromium} = createRequire(import.meta.url)('playwright-core');
const [folder, executablePath] = process.argv.slice(2);
assert(folder && executablePath, 'Supply an unpacked classroom folder and Chrome path');
const start = pathToFileURL(join(folder, '00-Start.html')).href;
const browser = await chromium.launch({executablePath, headless:true, chromiumSandbox:true});
try {
  const context = await browser.newContext({offline:true, hasTouch:true, isMobile:true,
    viewport:{width:390,height:730}, reducedMotion:'reduce'});
  context.setDefaultTimeout(4000);
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', e=>errors.push(e.message));
  context.on('request', r=>{if (!r.url().startsWith('file:')) errors.push('external request')});
  const press = (id,key='Enter')=>page.locator('#'+id).press(key);
  const number = n=>page.locator('button[data-question="'+n+'"]');
  const visit = async n=>{
    await number(n).press('Enter');
    assert(await page.locator('#question:focus').count());
  };
  const check = async (n,cut,tick,carry=null)=>{
    assert.match(await page.textContent('#stepIndex'),new RegExp(n+'\\s*/\\s*3'));
    assert.equal(await page.locator('[data-question][aria-current="step"]').getAttribute('data-question'),String(n));
    assert.equal(await page.textContent('#threshold'),cut+'%');
    assert.equal(await page.inputValue('#cursor'),String(tick));
    assert.equal(await page.locator('#next').isVisible(),carry!==null);
    assert.equal(await page.getAttribute('#workshop','href'),carry===null?'Lab.html':'Lab.html?lesson='+carry);
  };
  const compare = async (from,to,score)=>{
    assert.equal(await page.textContent('#anchor'),'对照第 '+to+' 秒');
    await page.locator('#locator').tap();
    assert(await page.locator('#cursor:focus').count());
    assert.equal(await page.inputValue('#cursor'),String(to));
    assert.equal(await page.textContent('#sample'),score);
    assert.equal(await page.textContent('#anchor'),'回到第 '+from+' 秒');
    await press('locator');
    assert.equal(await page.inputValue('#cursor'),String(from));
    assert(await page.locator('#cursor:focus').count());
  };
  const noResults = async ()=>{
    assert(await page.isHidden('#recap'));
    assert.equal(await page.textContent('#results'),'');
  };
  const fresh = async ()=>{
    await noResults();
    await check(1,85,26);
    for (const n of [2,3]) assert(await number(n).isDisabled());
  };
  const solveSecond = async ()=>{
    for(let i=0;i<3;i++) await press('minus');
    await check(2,81,22,81);
    assert(await number(3).isDisabled());
  };

  await page.goto(start);
  assert.equal(await page.locator('button[data-question]').count(),3,'rebuild classroom with review buttons');
  await fresh();
  const length = await page.evaluate(()=>history.length);
  // A held Enter on a button must neither skip the answer nor flood history.
  await page.evaluate(()=>{
    const replace = history.replaceState.bind(history);
    window.writes = 0;
    history.replaceState = (...args)=>{ window.writes++; return replace(...args); };
  });
  // Keyboard users can reach the stepper before reading the heading or score.
  const cdp = await context.newCDPSession(page);
  const stepperContext = async id=>{
    await page.focus('#'+id);
    const {nodes} = await cdp.send('Accessibility.getFullAXTree');
    return nodes.find(n=>n.role.value==='button' &&
      n.properties?.some(p=>p.name==='focused' && p.value.value))?.description?.value;
  };
  assert.match(await stepperContext('minus'),/一个百分点.*85%.*4 星.*5 星/);
  for (let i=0;i<8;i++) await page.keyboard.down('Enter');
  await page.keyboard.up('Enter');
  assert.equal(await page.evaluate(()=>window.writes),1);
  await press('cursor','ArrowLeft');
  await check(1,84,25,84);
  assert(await number(2).isDisabled());

  // A finger still touching the graph belongs to question 1, even after Enter.
  // Releasing a preview must not undo a keyboard action within the same question.
  const pressDuringDrag = async (id, tick)=>{
    const cursor = page.locator('#cursor');
    await cursor.evaluate(el=>el.scrollIntoView({block:'center',behavior:'instant'}));
    const box = await cursor.boundingBox();
    const touch = (type, fraction)=>cdp.send('Input.dispatchTouchEvent',{type, touchPoints:
      fraction ? [{x:box.x + fraction*box.width, y:box.y + box.height/2}] : []});
    await touch('touchStart',.1);
    await touch('touchMove',.2);
    await touch('touchMove',.3);
    assert.notEqual(await cursor.inputValue(),String(tick),'drag must preview another second');
    await press(id);
    assert.equal(await cursor.inputValue(),String(tick));
    await touch('touchEnd');
    assert.equal(await cursor.inputValue(),String(tick));
    assert(await page.locator('#'+id+':focus').count());
    assert.equal(await page.evaluate(()=>{
      const {stage,questions} = history.state.mynurLesson;
      return questions[stage].tick;
    }),tick);
  };
  await page.focus('#next');
  const graph = page.locator('#columns');
  await graph.evaluate(el=>el.scrollIntoView({block:'center',behavior:'instant'}));
  const {x,y,width,height} = await graph.boundingBox();
  await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x:x+width/4,y:y+height/2}]});
  assert.notEqual(await page.inputValue('#cursor'),'25','touch emulation must preview a different second');
  await page.keyboard.press('Enter');
  await check(2,84,22);
  // Chrome may synthesize a click on the workshop link now under the finger.
  await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
  try {
    await check(2,84,22);
  } finally {
    assert(page.url()===start,'releasing the graph must not open the workshop');
  }
  await page.locator('#minus').tap();
  await check(2,83,22);
  await press('minus');
  await check(2,82,22);
  assert.match(await page.textContent('#why'),/81\.8%.*还差 0\.2 个百分点/);
  assert.equal(await page.textContent('#time'),'第 23 秒集齐');
  assert.match(await stepperContext('plus'),/第 22 秒.*82%.*第 23 秒集齐/);
  await compare(22,23,'82.2%');
  await check(2,82,22);
  await press('plus');
  await press('plus');
  await check(2,84,22);
  await solveSecond();
  await press('cursor','ArrowRight');
  await press('next');
  const checkScope = async ()=>{
    assert.match(await page.textContent('#goal'),/只判断第 15 秒/);
    assert.equal(await page.textContent('#time'),'整局 21 秒集齐');
    assert.match(await page.getAttribute('#win','aria-label'),/整局获得 5 星/);
    assert.match(await page.getAttribute('#options','aria-label'),/第 15 秒.*中断.*0%/);
  };
  await checkScope();
  await page.tap('#inspect');
  await page.keyboard.press('ArrowLeft');
  await page.tap('#resume');
  await check(3,0,14);
  await checkScope();
  assert.equal(await page.textContent('#sample'),'48.6%');
  await press('locator');
  await check(3,0,15);
  assert.equal(await page.textContent('#delta'),'待判断');
  await press('yes');
  assert.match(await page.textContent('#feedback'),/断流.*不能当成 0 分/);
  await compare(15,14,'48.6%');
  // The 14 s score can wrap below the label. Tap the same spot twice, without
  // letting Playwright relocate the second tap to a button that has moved.
  await page.setViewportSize({width:320,height:568});
  await page.locator('#inspect').tap();
  await check(3,0,15);
  const button = await page.locator('#locator').boundingBox();
  const tapAgain = ()=>page.touchscreen.tap(button.x+button.width/2,button.y+button.height/4);
  await tapAgain();
  await check(3,0,14);
  await tapAgain();
  await check(3,0,15);
  await page.setViewportSize({width:390,height:730});
  await check(3,0,15);
  assert.equal(await page.textContent('#sample'),'无分数');
  assert.equal(await page.textContent('#delta'),'不计星');
  await press('cursor','ArrowLeft');
  await visit(1);
  await check(1,84,25,84);
  await press('plus');
  await check(1,85,25);
  assert.equal(await page.evaluate(()=>history.length),length,'review should replace the current entry');
  await page.reload();
  await check(1,85,25);
  await visit(3);
  await check(3,0,14);
  await checkScope();
  assert.equal(await page.textContent('#sample'),'48.6%');
  assert.equal(await page.getAttribute('#yes','aria-pressed'),'true');
  await pressDuringDrag('no',15);
  await press('cursor','ArrowRight');
  await visit(2);
  await check(2,81,23,81);
  await press('minus');
  await check(2,80,23);
  // The feedback refers to second 22 even when the chart shows second 23.
  assert.match(await page.textContent('#why'),/第 22 秒.*81\.8%.*高出 1\.8 个百分点/);
  await page.locator('a[href="Replay.html"]').press('Enter');
  await page.locator('#slider').waitFor();
  await page.goBack();
  await check(2,80,23);
  await visit(3);
  await check(3,0,16,81);
  // The workshop keeps the solved threshold even after earlier answers change.
  const checkRetry = async numbers=>{
    await noResults();
    assert((await page.textContent('#why')).includes('第 '+numbers+' 题'));
    assert.match(await page.textContent('#why'),/81%/);
    assert.match(await page.textContent('#next'),/清空/);
    assert.equal(await page.textContent('#caption'),'本题完成');
    await check(3,0,16,81);
  };
  await page.setViewportSize({width:320,height:568});
  const primary = async id=>{
    await page.evaluate(()=>scrollTo(0,0));
    await press('inspect','Tab');
    assert(await page.locator('#'+id+':focus').count());
    const box = await page.locator('#'+id).boundingBox();
    assert(box.y>=0 && box.y+box.height<=page.viewportSize().height && await page.evaluate(()=>scrollY===0),id);
  };
  await checkRetry('1、2');
  // A tap can leave the current button hovered. Keep the active marker legible.
  const marker = n=>number(n).evaluate(el=>getComputedStyle(el,'::before').backgroundColor);
  const active = await marker(3);
  await number(3).hover();
  assert.equal(await marker(3),active);
  await primary('retry');
  await page.tap('#retry');
  assert(await page.locator('#question:focus').count());
  await check(1,85,25);
  await press('minus');
  await visit(3);
  await checkRetry('2');
  await primary('retry');
  await page.keyboard.press('Enter');
  assert(await page.locator('#question:focus').count());
  await check(2,80,23);
  await press('plus');
  await visit(3);
  await check(3,0,16,81);
  assert.equal(await page.textContent('#caption'),'三题全部完成');
  assert.doesNotMatch(await page.textContent('#next'),/清空/);
  assert(await page.isHidden('#retry'));
  await primary('workshop');
  await page.keyboard.press('Tab');
  assert(await page.locator('#next:focus').count());
  await page.keyboard.press('Tab');
  assert(await page.locator('#recap:focus').count());
  assert(await page.isHidden('#results'));
  await page.keyboard.press('Enter');
  const rows = await page.locator('#results li').allTextContents();
  assert.equal(rows.length,3);
  assert.match(rows[0],/85%.*84%.*26 秒/);
  assert.match(rows[1],/81%.*22 秒.*81\.8%.*早 4 秒/);
  assert.match(rows[2],/15 秒.*无分数.*0%.*这一秒.*不能得星/);
  assert(await page.locator('#results').evaluate(e=>e.getBoundingClientRect().bottom<=innerHeight));
  await check(3,0,16,81);
  await page.keyboard.press('Space');
  assert(await page.locator('#recap:focus').count());
  assert(await page.isHidden('#results'));
  await page.emulateMedia({media:'print'});
  assert(await page.isVisible('#results') && await page.isHidden('#workshop'));
  await page.emulateMedia({media:'screen'});
  await page.reload();
  await check(3,0,16,81);
  assert(await page.isHidden('#results'));
  await page.tap('#recap');
  assert(await page.isVisible('#results'));
  // Correcting the last answer must not put restart under the previous workshop target.
  await page.tap('#yes');
  await check(3,0,15);
  await noResults();
  const link = await page.locator('#workshop').boundingBox();
  await page.tap('#no');
  await check(3,0,15,81);
  assert(await page.evaluate(b=>document.elementFromPoint(b.x+b.width/2,b.y+b.height/2)?.closest('#workshop')?.id==='workshop',link));
  await primary('workshop');
  await page.keyboard.press('Tab');
  assert(await page.locator('#next:focus').count());
  await page.setViewportSize({width:390,height:730});
  assert.equal(await page.getAttribute('#no','aria-pressed'),'true');
  await press('next');
  await page.reload();
  await fresh();

  await pressDuringDrag('minus',26);
  await press('next');
  await check(2,84,22);
  await solveSecond();
  await press('next');
  await check(3,0,15);
  assert.equal(await page.getAttribute('#no','aria-pressed'),'false');
  await press('reset');
  await page.reload();
  await fresh();

  // Build the sparse array in the page, avoiding serialization that fills its hole.
  const restore = async key=>{
    await page.evaluate(key=>{
      const one = {cut:84,tick:26,answer:null};
      const two = {cut:81,tick:22,answer:null};
      const three = {cut:0,tick:14,answer:false};
      const snapshots = {
        legacy:{stage:2,...three},
        swapped:{stage:2,questions:[one,three,two]},
        sparse:{stage:2,questions:[one,,three]},
        locked:{stage:1,questions:[one]},
        tick:{stage:1,questions:[{...one,tick:37},two]},
        cut:{stage:1,questions:[one,{...two,cut:101}]},
        answer:{stage:2,questions:[one,two,{...three,answer:'false'}]}
      };
      history.replaceState({mynurLesson:snapshots[key]},'');
    },key);
    await page.reload();
  };
  for (const [cut,time,gap] of [[0,'第 21 秒集齐','高出 81.8'],[79,'第 22 秒集齐','高出 2.8'],[100,'整局最多','还差 18.2']]) {
    await page.evaluate(cut=>history.replaceState({mynurLesson:{stage:1,cut,tick:22,answer:null}},''),cut);
    await page.reload();
    await check(2,cut,22);
    assert.equal(await page.textContent('#time'),time);
    assert((await page.textContent('#why')).includes(gap+' 个百分点'));
  }
  await restore('legacy');
  await check(3,0,14,81);
  assert.equal(await page.getAttribute('#no','aria-pressed'),'true');
  await visit(1);
  await check(1,84,26,84);
  await visit(2);
  await check(2,81,22,81);
  for (const key of ['swapped','sparse','locked','tick','cut','answer']) {
    await restore(key);
    await fresh();
  }

  // A mouse still dragging the old range must not seek in the new question.
  await page.setViewportSize({width:1024,height:600});
  await press('minus');
  const cursor = page.locator('#cursor');
  const reading = ()=>page.evaluate(()=>[
    document.querySelector('#cursor').value, document.querySelector('#second').textContent,
    history.state.mynurLesson
  ]);
  for (const target of [page.locator('#next'), number(1), page.locator('#reset')]) {
    await cursor.scrollIntoViewIfNeeded();
    const box = await cursor.boundingBox();
    const dragTo = ratio=>page.mouse.move(box.x + box.width*ratio, box.y + box.height/2);
    await dragTo(.2);
    await page.mouse.down();
    await dragTo(.3);
    assert(await cursor.evaluate(el=>el.matches(':focus') && el.valueAsNumber < 15));
    for (let n=0;n<12 && !await target.evaluate(el=>el.matches(':focus'));n++) {
      await page.keyboard.press('Shift+Tab');
    }
    assert(await target.evaluate(el=>el.matches(':focus')));
    await page.keyboard.press('Enter');
    assert(await page.locator('#question:focus').count());
    const after = await reading();
    await dragTo(.85);
    const moved = await reading();
    await page.mouse.up();
    assert.deepEqual(moved,after,'old mouse drag changed the new reading');
    assert.deepEqual(await reading(),after,'mouse release changed saved progress');
  }
  await fresh();
  await page.setViewportSize({width:390,height:730});

  // A local viewer may deny both reading and writing history. Keep in-page review usable.
  await page.addInitScript(()=>{
    const denied = ()=>{ throw new DOMException('Unavailable','SecurityError'); };
    Object.defineProperty(history,'state',{get:denied});
    history.replaceState = denied;
  });
  await page.reload();
  await fresh();
  await press('minus');
  await press('next');
  await press('cursor','ArrowLeft');
  await visit(1);
  await check(1,84,26,84);
  await visit(2);
  await check(2,84,21);
  // Jump only on request. Returning to the question keeps the newly inspected second.
  await page.setViewportSize({width:320,height:568});
  const entries = await page.evaluate(()=>history.length);
  await page.locator('#inspect').tap();
  await check(2,84,22);
  assert(await page.locator('#cursor:focus').count());
  const checkInView = async ()=>{
    for (const id of ['reading','cursor']) {
      assert(await page.locator('#'+id).evaluate(el=>{
        const r = el.getBoundingClientRect();
        return r.top>=0 && r.bottom<=innerHeight;
      }), id+' in view after jump');
    }
  };
  await checkInView();
  // With large text, scrolling the locator into view can hide the reading above it.
  const large = await page.addStyleTag({content:'body,body *{font-size:max(24px,1em)!important}'});
  await compare(22,23,'82.2%');
  await checkInView();
  await large.evaluate(el=>el.remove());
  await page.keyboard.press('ArrowRight');
  await page.locator('#resume').tap();
  assert(await page.locator('#question:focus').count());
  await check(2,84,23);
  await visit(1);
  await press('inspect');
  assert.equal(await page.textContent('#anchor'),'回到第 26 秒');
  assert(await page.locator('#cursor:focus').count());
  await page.keyboard.press('ArrowLeft');
  await press('resume');
  await check(1,84,25,84);
  assert.equal(await page.evaluate(()=>history.length),entries);
  assert.equal(page.url(),start);

  // The desktop still goes straight from threshold controls to the next question.
  await page.setViewportSize({width:1024,height:600});
  assert(await page.locator('#resume').isHidden());
  await press('plus','Tab');
  assert(await page.locator('#next:focus').count());
  await press('reset');
  await fresh();
  assert.deepEqual(errors,[]);
  console.log('Lesson review, isolated readings, restoration and reset passed');
} finally {
  await browser.close();
}
