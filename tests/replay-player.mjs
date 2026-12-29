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
console.log(checked,"replay states agree with the two example controllers");
