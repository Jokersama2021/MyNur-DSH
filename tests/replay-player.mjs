// SPDX-License-Identifier: Apache-2.0
// node tests/replay-player.mjs <path to a locally built replay> [Chrome executable]
// The optional offline keyboard, touch and short-screen layout checks use playwright-core.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";
import vm from "node:vm";

const html = readFileSync(process.argv[2], "utf8");
const scripts = Object.fromEntries([...html.matchAll(/<script id="(\w+)"[^>]*>([\s\S]*?)<\/script>/g)]
  .map(([,id,source]) => [id,source]));
const data = JSON.parse(scripts.replay);
const {positionAt,explain} = vm.runInNewContext(scripts.logic + "\n({positionAt,explain})");
let checked = 0;
for (const [mode, template] of Object.entries(data.templates)) {
  for (const [input,frames] of Object.entries(template.scenarios)) {
    // Seeking in reverse must not retain the effects of later commands.
    for (let i=frames.length-1; i>=0; i--) {
      const row = frames[i];
      const pos = positionAt(template,frames,i);
      const [state,explanation] = explain(row,template.config,pos.run,input,i+1);
      assert(state && explanation && !explanation.includes("undefined"));
      const timeline = input === "dropout" ? [5,14] : input !== "sequence" ? [] :
        mode === "grid" ? [5,12,19,26] : [5,12];
      const count = timeline.filter(step => step<=i+1).length;
      assert.equal(pos.sent,count);
      if (mode === "grid") {
        assert.deepEqual([pos.x,pos.y], [[2,2],[1,2],[2,2],[2,1],[2,2]][count]);
      } else {
        assert.equal(pos.page,[1,0,1][count]);
      }
      if (row.state === "dropout") assert.equal(pos.run,0);
      checked++;
    }
  }
}
// Run the actual transport with a manual clock. Count writes, not just the
// final text, so a seek cannot announce the old frame before the new one.
const element = tag => ({
  tag, children:[], addEventListener(){}, style:{setProperty(){}}, classList:{toggle(){}},
  setAttribute(key,value){ this[key]=value; }, append(child){ this.children.push(child); },
  replaceChildren(){ this.children = []; },
  querySelector(name){ return this.children.find(child => child.tag===name); }
});
const elements = new Map([...html.matchAll(/ id="([\w-]+)"/g)].map(([,id]) => [id,element(id)]));
const get = id => elements.get(id);
assert(get("landmarks"),"Rebuild Replay.html with the current player before testing");
assert(!/\?{2,}|\uFFFD/.test(html.split("<script",1)[0]),"unreadable player labels");
const announcements = [];
let expectedComparison = "";
Object.defineProperty(get("readout"),"textContent",{set(text){ announcements.push(text); }});
for (const mode of ["reader","grid"]) get(mode).textContent = mode;
get("scenario").selectedOptions = [{textContent:"中途断流"}];
get("scenario").value = "dropout";
get("replay").textContent = scripts.replay;
let tick = null;
const document = {
  getElementById:get, createElement:element, createElementNS:(_,tag)=>element(tag),
  addEventListener(type,fn){ this[type]=fn; }
};
const loaded = vm.runInNewContext(scripts.logic + "\n" + scripts.player + "\npayload", {
  document, setInterval(fn){ assert.equal(tick,null,"duplicate timer"); tick=fn; return 1; }, clearInterval(){ tick=null; }
});
const play = get("play").onclick;
function checkAnnouncement(step) {
  for (const row of get("scores").children) {
    const [frequency,action] = row.children, score = row.querySelector("output");
    assert.equal(score["aria-live"],"off");
    assert.equal(score["aria-label"],frequency.textContent + " " + action.textContent);
  }
  assert.equal(get("slider").value,step);
  assert.equal(announcements.length,1,"announce only the current step");
  const message = announcements.pop();
  assert(!message.includes(get("sent").textContent),"do not announce the entire command history");
  assert(message.startsWith("第 " + step + " 步，"),message);
  for (const id of ["state","reason","where"]) assert(message.includes(get(id).textContent),id);
  if (expectedComparison) assert(message.endsWith(expectedComparison),message);
}
function checkStopped(step) {
  assert.equal(tick,null);
  checkAnnouncement(step);
}
checkStopped(4);
play();
tick();
assert.equal(announcements.length,0);
play();
checkStopped(5);
play();
const end = data.templates.reader.scenarios.dropout.length;
for (let step=6; step<=end; step++) tick();
checkStopped(end);
play();
checkAnnouncement(1);
for (const action of [
  ()=>get("reset").onclick(),
  ()=>get("grid").onclick(),
  ()=>{ get("scenario").value="sequence"; get("scenario").onchange(); },
  ()=>get("slider").oninput({target:{value:"1"}})
]) {
  tick();
  action();
  checkStopped(1);
  play();
}
tick();
document.hidden=true;
document.visibilitychange();
checkStopped(2);

// The stricter comparison must track the selected prefix, never change the original run.
document.hidden=false;
function seek(step) {
  get("slider").oninput({target:{value:String(step)}});
  checkStopped(step);
  return get("strict").textContent;
}
for (const mode of ["reader","grid"]) {
  get(mode).onclick();
  checkStopped(1);
  const {config,scenarios} = data.templates[mode];
  for (const [scene,frames] of Object.entries(scenarios)) {
    get("scenario").value=scene;
    get("scenario").onchange();
    checkStopped(1);
    assert.equal(get("base-line").textContent,config.min_score.toFixed(2));
    const steps = scene==="dropout" ? [5,7,14] : scene!=="sequence" ? [4] :
      mode==="grid" ? [5,12,19,26] : [5,12];
    const landmarks = get("landmarks").children;
    assert.deepEqual(landmarks.map(button=>Number(button["data-step"])),steps);
    for (const button of landmarks) {
      for (const label of [button.textContent,button["aria-label"]]) {
        assert.match(label,/\p{Script=Han}/u);
        assert(label.includes(button["data-step"]));
        assert.doesNotMatch(label,/\?{2,}|\uFFFD/);
      }
      play();
      button.onclick();
      checkStopped(Number(button["data-step"]));
      assert.deepEqual(landmarks.filter(link=>link["aria-current"]==="step"),[button]);
    }
    for (let i=frames.length-1; i>=0; i--) {
      const text = seek(i+1);
      const pos = positionAt(data.templates[mode],frames,i);
      const [state,reason] = explain(frames[i],config,pos.run,scene,i+1);
      assert.equal(get("state").textContent,state);
      assert.equal(get("reason").textContent,reason);
      assert.equal(get("position").textContent,get("where").textContent);
      const action = frames[i].command ? state.replace(/^已执行 · /,"") : state;
      assert.equal(get("work").textContent,"第 " + (i+1) + " 步 · " + action);
      if (scene==="dropout" && i===9) assert.match(state,/恢复/);
      assert.equal(get("cutoff").textContent,"得分线 " + config.min_score.toFixed(2));
      assert(get("index").textContent.includes("已发 " + pos.sent + " 条指令"));
      const labels = {left:"向左",right:"向右",up:"向上",down:"向下",previous:"上一页",next:"下一页"};
      const sent = frames.slice(0,i+1).filter(f=>f.command).map(f=>labels[f.command]);
      assert.equal(get("sent").textContent,"原设置 · "+(sent.join("、") || "暂无指令"));
      assert(text.includes("得分线调到 1") && text.includes(state));
      assert(text.includes("原设置已发 " + pos.sent + " 条指令，试算已发 0 条"));
      const reasonKey = frames[i].score===null ? "没有得分" : "最高分低于 1";
      assert(text.includes(reasonKey));
      assert.equal(get("trial-summary").hidden,false);
      assert(get("trial-step").textContent.includes("第 " + (i+1) + " 步"));
      assert.equal(get("original-line").textContent,config.min_score.toFixed(2));
      assert.equal(get("original-total").textContent,String(pos.sent));
      assert.equal(get("trial-total").textContent,"0");
      const diff = get("first-diff");
      assert(diff,"Missing jump to the first command difference");
      assert.equal(diff.hidden,!pos.sent);
      assert.equal(get("no-diff").hidden,Boolean(pos.sent));
      if (pos.sent) {
        assert.match(diff.textContent,/第 5 步/);
        assert.equal(diff["aria-disabled"],String(i===4));
        if (i===4) assert.equal(diff.onclick,null);
      } else assert.match(get("no-diff").textContent,i===frames.length-1 ? /全程/ : /尚无/);
      assert(get("trial-reason").textContent.includes(reasonKey));
      assert.match(get("trial-step").textContent,/同一信号.*累计指令/);
      if (frames[i].score===null && pos.sent) assert.match(get("trial-reason").textContent,/本步.*无新指令/);
      const now = get("trial-now")?.textContent;
      assert(now,"Show the original decision alongside the comparison on short screens");
      if (scene==="ambiguous" && frames[i].score!==null) assert.match(now,/分差不足/);
      if (scene==="idle" && frames[i].score!==null) assert.match(now,/得分不足/);
      if (frames[i].command) assert(now.includes(action));
      if (frames[i].state==="confirming") assert.match(now,/还差 1 次确认/);
      if (frames[i].score===null) assert.equal(now,state+"。");
      if (frames[i].state==="held") assert.match(now,/不重复/);
    }
  }
}
assert.deepEqual(JSON.parse(JSON.stringify(loaded)),data);

// A future perfect score only invalidates the comparison from that step onward.
get("scenario").value="dropout";
get("scenario").onchange();
checkStopped(1);
// Explicit comparison is announced once. Playback stays quiet until paused.
const compare = get("compare").onclick;
expectedComparison = "原设置已发 0 条指令，试算已发 0 条。";
compare();
assert.deepEqual(announcements.splice(0),[expectedComparison]);
play();
tick();
assert.equal(announcements.length,0);
play();
checkStopped(2);
const dropout = loaded.templates.grid.scenarios.dropout;
const perfect = dropout[4];
const winner = perfect.scores.indexOf(perfect.score);
assert(winner>=0);
perfect.scores[winner] = 1;
perfect.score = 1;
expectedComparison = "暂不显示对照结果。";
for (const step of [5,6,dropout.length]) {
  const text = seek(step);
  assert.match(text,/暂不显示对照/);
  assert.doesNotMatch(text,/试算已发 0/);
  assert.equal(get("trial-summary").hidden,true);
  assert.equal(get("first-diff").hidden,true);
  assert.equal(get("no-diff").hidden,true);
  assert.equal(get("trial-reason").textContent,text);
  assert.equal(get("trial-now").textContent,"");
  for (const id of ["original-total","trial-total"]) assert.equal(get(id).textContent,"");
}
expectedComparison = "原设置已发 0 条指令，试算已发 0 条。";
assert.match(seek(4),/试算已发 0/);
assert.equal(get("trial-summary").hidden,false);
compare();
assert.deepEqual(announcements.splice(0),[""]);
expectedComparison = "";
get("reader").onclick();
checkStopped(1);
assert.match(get("strict").textContent,/试算已发 0/);
if (process.argv[3]) await checkBrowser(process.argv[3]);
console.log(checked,"replay states and playback announcements passed");

async function checkBrowser(executablePath) {
  const {chromium} = createRequire(import.meta.url)("playwright-core");
  const browser = await chromium.launch({executablePath,headless:true,chromiumSandbox:true});
  try {
    const page = await browser.newPage({offline:true,hasTouch:true,reducedMotion:"reduce",
      viewport:{width:360,height:720}});
    const errors = [];
    page.on("pageerror",error=>errors.push(error.message));
    page.on("request",request=>{ if (!request.url().startsWith("file:")) errors.push("external request"); });
    page.setDefaultTimeout(5000);
    const start = new Date("2026-01-01T00:00:00Z");
    await page.clock.install({time:start});
    await page.clock.pauseAt(new Date(+start + 1000));
    await page.goto(pathToFileURL(process.argv[2]).href);
    const step = async n=>assert.equal(await page.inputValue("#slider"),String(n));
    const key = name=>page.keyboard.press(name);
    const second = ()=>page.clock.runFor(1000);
    await second();
    await step(4);
    assert.equal(await page.evaluate(()=>document.getAnimations().some(a=>
      a.playState==="running" && a.effect.getTiming().iterations===Infinity)),false);

    // Outside controls the player owns the arrow keys and Space, including key repeat.
    await key("Shift+ArrowRight");
    await step(4);
    await key("ArrowRight");
    await step(5);
    await key("ArrowLeft");
    await step(4);
    await page.keyboard.down("Space");
    await page.keyboard.down("Space");
    await page.keyboard.up("Space");
    await second();
    await step(5);
    await page.locator('#landmarks button[data-step="7"]').tap();
    await second();
    await step(7);

    // A slider move must not double-step. Space activates the focused button only.
    await page.locator("#slider").press("ArrowRight");
    await step(8);
    const compare = page.locator("#compare");
    assert.match(await compare.getAttribute("aria-description"),/同一段合成信号.*得分线调到 1.*累计指令/);
    const wasShown = await compare.getAttribute("aria-pressed");
    assert.match(wasShown,/^(true|false)$/);
    await compare.press("Space");
    await second();
    await step(8);
    const shown = await compare.getAttribute("aria-pressed");
    assert.equal(shown,wasShown==="true" ? "false" : "true");
    assert.equal(await page.locator("#trial-note").isVisible(),shown==="true");
    assert.match(await compare.textContent(),/\p{Script=Han}/u);
    await compare.press("ArrowLeft");
    await step(8);
    if (shown==="true") {
      assert.match(await page.textContent("#readout"),/原设置已发 1 条指令，试算已发 0 条/);
      assert.deepEqual(await page.locator("#trial-totals strong").allInnerTexts(),["1","0"]);
      await page.locator('#landmarks button[data-step="14"]').press("Enter");
      assert.deepEqual(await page.locator("#trial-totals strong").allInnerTexts(),["2","0"]);
      assert.match(await page.textContent("#readout"),/原设置已发 2 条指令，试算已发 0 条/);
      await page.locator("#play").press("Space");
      await compare.focus();
      await key("Tab");
      assert.equal(await page.evaluate(()=>document.activeElement.id),"first-diff");
      await key("Enter");
      await second();
      await step(5);
      assert.equal(await page.evaluate(()=>document.activeElement.id),"first-diff");
      assert(await page.locator("#first-diff").isDisabled());
      assert.deepEqual(await page.locator("#trial-totals strong").allInnerTexts(),["1","0"]);
      assert.match(await page.textContent("#readout"),/第 5 步，已执行 · 上一页/);
    }
    // A disabled button must not drop focus to the page and start playback on Space.
    for (const [button,end,arrow,to] of [["prev","Home","ArrowRight",1],["next","End","ArrowLeft",15]]) {
      await page.locator("#slider").press(end);
      await key(arrow);
      await page.locator("#"+button).press("Enter");
      assert.equal(await page.evaluate(()=>document.activeElement.id),"slider");
      await key("Space");
      await second();
      await step(to);
    }
    await page.locator("#scenario").press("End");
    assert.equal(await page.inputValue("#scenario"),"idle");
    await step(1);
    await page.locator("#landmarks button").press("Space");
    await second();
    await step(4);
    assert.match(await page.textContent("#strict"),/原设置已发 0 条指令，试算已发 0 条/);
    assert.deepEqual(await page.locator("#trial-totals strong").allTextContents(),["0","0"]);
    // A 1366 × 768 viewport at 200% zoom. Keep the comparison in view while stepping.
    await page.setViewportSize({width:683,height:384});
    await page.selectOption("#scenario","dropout");
    if (shown!=="true") await compare.press("Space");
    for (const mode of ["reader","grid"]) {
      await page.locator("#"+mode).press("Enter");
      await page.locator('#landmarks button[data-step="7"]').press("Enter");
      await page.locator("#slider").focus();
      await key("Tab");
      assert.equal(await page.evaluate(()=>document.activeElement.id),"play");
      await key("Space");
      await second();
      await key("Space");
      await step(8);
      await key("Tab");
      assert.equal(await page.evaluate(()=>document.activeElement.id),"prev");
      await key("Enter");
      await step(7);
      assert.deepEqual(await page.locator("#trial-totals strong").allInnerTexts(),["1","0"]);
      for (const id of ["trial-totals","trial-now","sent","play","prev","next"]) {
        const box = await page.locator("#"+id).boundingBox();
        assert(box && box.x>=0 && box.y>=0 && box.x+box.width<=683 && box.y+box.height<=384,
          mode+" "+id+" outside short viewport: "+JSON.stringify(box));
      }
    }
    // Enlarged text reflows as the signal drops. A fixed tap should never hit Reset.
    await page.setViewportSize({width:320,height:568});
    await page.addStyleTag({content:"body *:not(svg *) { font-size:24px!important }"});
    await page.locator('#landmarks button[data-step="5"]').press("Enter");
    const reasonBox = await page.locator("#trial-now").boundingBox();
    assert(reasonBox && reasonBox.y>=0 && reasonBox.y+reasonBox.height<=568,
      "Current decision clipped after keyboard seek");
    await compare.press("Space");
    for (const mode of ["reader","grid"]) {
      await page.locator("#"+mode).tap();
      for (const id of ["next","play"]) {
        await page.locator('#landmarks button[data-step="5"]').tap();
        await page.locator("#prev").tap();
        const target = page.locator("#"+id);
        await target.scrollIntoViewIfNeeded();
        const box = await target.boundingBox();
        const tap = ()=>page.touchscreen.tap(box.x+box.width/2,box.y+box.height/2);
        if (id==="play") await tap();
        for (let n=5; n<=8; n++) {
          if (id==="play") await second(); else await tap();
          await step(n);
        }
        if (id==="play") await tap();
        await second();
        await step(8);
      }
    }
    await page.selectOption("#scenario","sequence");
    await page.locator("#slider").press("End");
    assert.equal(await page.textContent("#sent"),"原设置 · 向左、向右、向上、向下");
    assert(await page.locator("#sent").evaluate(e=>e.scrollWidth<=e.clientWidth &&
      !e.closest('[role=status],[aria-live]')));
    // In the short desktop layout, comparing should not push playback below
    // the fold or move the pointer between an action and a dropout.
    for (const [width,height,scale] of [[1280,720,1],[1024,768,1.25],[1366,768,1.5]]) {
      await page.setViewportSize({width,height});
      await page.goto(pathToFileURL(process.argv[2]).href+"?projector="+width);
      if (scale>1) await page.evaluate(factor=>{
        const nodes = [...document.querySelectorAll("body,body *")].filter(e=>e instanceof HTMLElement);
        const sizes = nodes.map(e=>parseFloat(getComputedStyle(e).fontSize)*factor);
        nodes.forEach((e,i)=>e.style.fontSize=sizes[i]+"px");
      },scale);
      await compare.press("Enter");
      assert.equal(await page.evaluate(()=>scrollY),0);
      if (scale===1.5) {
        // Keep the pointer over First difference as the signal drops out.
        await page.locator('[data-step="5"]').click();
        await page.locator("#play").click();
        await second();
        await step(6);
        const box = await page.locator("#first-diff").boundingBox();
        const x = box.x+box.width/2, y = box.y+box.height/2;
        await page.mouse.move(x,y);
        await second();
        await step(7);
        await page.mouse.click(x,y);
        await step(5);
        continue;
      }
      const playBox = await page.locator("#play").boundingBox();
      assert(playBox.y+playBox.height<=height,"playback below the fold at "+width);
      for (const n of [5,7,14]) {
        await page.locator('[data-step="'+n+'"]').press("Enter");
        await step(n);
        const hit = await page.evaluate(b=>document.elementFromPoint(b.x+b.width/2,b.y+b.height/2)?.closest("button")?.id,playBox);
        assert.equal(hit,"play","play target moved at step "+n);
      }
    }

    // Hold a direction key, then commit once on release or loss of focus.
    await page.goto(pathToFileURL(process.argv[2]).href+"?speech");
    const slider = page.locator("#slider"), status = page.locator("#readout");
    await compare.press("Enter");
    await page.locator("#play").press("Space");
    await second();
    await step(5);
    assert.equal(await status.textContent(),"");
    await page.locator("#play").press("Space");
    assert.match(await status.textContent(),/原设置已发 1 条指令，试算已发 0 条/);
    await status.evaluate(el=>{
      window.messages = [];
      new MutationObserver(records=>messages.push(...records.map(r=>r.addedNodes[0]?.textContent)))
        .observe(el,{childList:true});
    });
    const take = ()=>page.evaluate(()=>messages.splice(0));
    await slider.focus();
    for (let i=0; i<4; i++) await page.keyboard.down("ArrowRight");
    await step(9);
    assert.match(await slider.getAttribute("aria-valuetext"),/第 9 步/);
    assert.deepEqual(await take(),[]);
    await page.keyboard.up("ArrowRight");
    assert.deepEqual(await take(),[await status.textContent()]);
    assert.match(await status.textContent(),/^第 9 步，/);
    await page.keyboard.down("ArrowLeft");
    await key("Tab");
    assert.equal((await take()).length,1);
    assert.match(await status.textContent(),/^第 8 步，/);
    await page.selectOption("#scenario","sequence");
    await page.keyboard.up("ArrowLeft");
    assert.equal((await take()).length,1);
    assert.match(await status.textContent(),/^第 1 步，/);
    await slider.scrollIntoViewIfNeeded();
    const track = await slider.boundingBox();
    await page.mouse.move(track.x+track.width*0.2,track.y+track.height/2);
    await page.mouse.down();
    await page.mouse.move(track.x+track.width*0.8,track.y+track.height/2,{steps:6});
    const destination = await slider.inputValue();
    assert(Number(destination)>5);
    assert.deepEqual(await take(),[]);
    await page.mouse.up();
    const messages = await take();
    assert.equal(messages.length,1);
    assert(messages[0].startsWith("第 "+destination+" 步，"));
    // A scrolled-down phone still identifies the source of the commands.
    for (const [width,height] of [[320,568],[390,844],[844,390]]) {
      await page.setViewportSize({width,height});
      await page.goto(pathToFileURL(process.argv[2]).href+"?phone="+width);
      await page.locator("#grid").tap();
      await page.selectOption("#scenario","sequence");
      await compare.tap();
      await page.locator('[data-step="12"]').tap();
      const context = page.locator("#context");
      assert.match(await context.innerText(),/四向棋盘 · 依次选择/);
      for (const id of ["context","first-diff","trial-totals","play"]) {
        const box = await page.locator("#"+id).boundingBox();
        assert(box && box.y>=0 && box.y+box.height<=height,width+" "+id+" offscreen");
      }
      await page.locator("#first-diff").tap();
      await step(5);
      if (width===844) assert((await context.innerText()).includes(await page.textContent("#state")));
      await page.locator("#reset").tap();
      await step(1);
    }

    // Explicit notices last one step, even if playback continues.
    await page.setViewportSize({width:1280,height:720});
    await page.goto(pathToFileURL(process.argv[2]).href+"?live");
    await slider.press("End");
    await status.evaluate(el=>{
      window.messages = [];
      new MutationObserver(records=>records.forEach(r=>messages.push(
        r.addedNodes.length ? r.addedNodes[0].textContent : ""))).observe(el,{childList:true});
    });
    await page.locator("#play").press("Enter");
    assert.match(await status.textContent(),/^第 1 步，/);
    assert.deepEqual(await take(),[await status.textContent()]);
    await page.clock.runFor(3000);
    await step(4);
    assert.deepEqual(await take(),[""]);
    await compare.press("Enter");
    assert.match(await status.textContent(),/^第 4 步，原设置已发 0 条/);
    assert.deepEqual(await take(),[await status.textContent()]);
    await page.clock.runFor(2000);
    await step(6);
    assert.deepEqual(await take(),[""]);
    assert.equal(await status.textContent(),"");
    await page.locator("#play").press("Enter");
    assert.match(await status.textContent(),/^第 6 步，.*原设置已发 1 条/);
    assert.deepEqual(await take(),[await status.textContent()]);
    // A native range change still pending when the scene switches is superseded.
    await slider.focus();
    await page.keyboard.down("ArrowRight");
    await step(7);
    await page.selectOption("#scenario","sequence");
    await step(1);
    assert.deepEqual(await take(),[await status.textContent()]);
    await page.keyboard.up("ArrowRight");
    assert.deepEqual(await take(),[]);
    await step(1);
    assert.deepEqual(errors,[]);
  } finally {
    await browser.close();
  }
}
