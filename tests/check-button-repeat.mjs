// SPDX-License-Identifier: Apache-2.0
// node tests/check-button-repeat.mjs <unpacked classroom directory> <Chrome executable>
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';

const {chromium} = createRequire(import.meta.url)('playwright-core');
const [folder, executablePath] = process.argv.slice(2);
assert(folder && executablePath, 'Supply an unpacked classroom folder and Chrome path');
const browser = await chromium.launch({executablePath, headless:true, chromiumSandbox:true});
try {
  const page = await browser.newPage({offline:true, acceptDownloads:true, reducedMotion:'reduce'});
  page.setDefaultTimeout(4000);
  const errors = [];
  page.on('pageerror', error=>errors.push(error.message));
  page.on('request', r=>{ if (!/^(file|blob|about|data):/.test(r.url())) errors.push('External request'); });
  const open = name=>page.goto(pathToFileURL(join(folder,name+'.html')).href);
  const hold = async (id,key='Enter')=>{
    await page.locator('#'+id).focus();
    await page.keyboard.down(key);
    await page.keyboard.down(key);
    await page.keyboard.up(key);
  };

  await open('Lab');
  let downloads = 0;
  page.on('download',()=>downloads++);
  const [file] = await Promise.all([page.waitForEvent('download'), hold('download')]);
  await file.delete();
  const title = await page.inputValue('#title');
  await page.locator('#title').fill('课堂试作');
  for (const [id,focus] of [['reset','cancel'],['signals','signalsClose']]) {
    await hold(id);
    assert(await page.locator('dialog[open] #'+focus+':focus').count(), id+' dismissed on repeat');
    await page.keyboard.press('Escape');
  }
  assert.equal(downloads,1);
  await page.locator('#title').fill(title);

  // Stop time so a timer tick cannot be mistaken for a second step.
  const start = new Date('2026-01-01T00:00:00Z');
  await page.clock.install({time:start});
  await page.clock.pauseAt(new Date(+start+1000));
  await open('Replay');
  for (const key of ['Enter','Space']) {
    await hold('play',key);
    assert.equal(await page.textContent('#play-label'),key==='Enter'?'暂停':'播放');
    await hold('compare',key);
    assert.equal(await page.locator('#trial-note').isVisible(),key==='Enter');
  }
  const step = async ()=>Number(await page.inputValue('#slider'));
  const before = await step();
  await hold('next');
  assert.equal(await step(),before+1);
  assert.deepEqual(errors,[]);
  console.log('Held Enter and Space on workshop and replay buttons passed.');
} finally { await browser.close(); }
