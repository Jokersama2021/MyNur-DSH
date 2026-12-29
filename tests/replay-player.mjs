// SPDX-License-Identifier: Apache-2.0
// node tests/replay-player.mjs <path to a locally built replay>
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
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
      const [state,explanation] = explain(row,template.config,pos.run,input);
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
  tag, children:[], style:{setProperty(){}}, classList:{toggle(){}},
  setAttribute(key,value){ this[key]=value; }, append(child){ this.children.push(child); },
  replaceChildren(){ this.children = []; },
  querySelector(name){ return this.children.find(child => child.tag===name); }
});
const elements = new Map([...html.matchAll(/ id="([\w-]+)"/g)].map(([,id]) => [id,element(id)]));
const get = id => elements.get(id);
const announcements = [];
Object.defineProperty(get("readout"),"textContent",{set(text){ announcements.push(text); }});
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
  for (const id of ["state","reason","where"]) assert(message.includes(get(id).textContent),id);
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
    for (let i=frames.length-1; i>=0; i--) {
      const text = seek(i+1);
      const pos = positionAt(data.templates[mode],frames,i);
      const [state,reason] = explain(frames[i],config,pos.run,scene);
      assert.equal(get("state").textContent,state);
      assert.equal(get("reason").textContent,reason);
      assert.equal(get("cutoff").textContent,"得分线 " + config.min_score.toFixed(2));
      assert(get("index").textContent.includes("已发 " + pos.sent + " 条指令"));
      assert(text.includes("得分线调到 1") && text.includes(state));
      assert(text.includes("原设置已发 " + pos.sent + " 条指令，试算已发 0 条"));
      assert(text.includes(frames[i].score===null ? "没有得分" : "最高分低于 1"));
    }
  }
}
assert.deepEqual(JSON.parse(JSON.stringify(loaded)),data);

// A future perfect score only invalidates the comparison from that step onward.
get("scenario").value="dropout";
get("scenario").onchange();
checkStopped(1);
const dropout = loaded.templates.grid.scenarios.dropout;
const perfect = dropout[4];
const winner = perfect.scores.indexOf(perfect.score);
assert(winner>=0);
perfect.scores[winner] = 1;
perfect.score = 1;
for (const step of [5,6,dropout.length]) {
  const text = seek(step);
  assert.match(text,/暂不显示对照/);
  assert.doesNotMatch(text,/试算已发 0/);
}
assert.match(seek(4),/试算已发 0/);
get("reader").onclick();
checkStopped(1);
assert.match(get("strict").textContent,/试算已发 0/);
console.log(checked,"replay states and playback announcements passed");
