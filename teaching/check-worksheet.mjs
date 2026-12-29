// SPDX-License-Identifier: Apache-2.0
// node teaching/check-worksheet.mjs <Student folder> <Chrome executable>
import assert from 'node:assert/strict';
import {mkdtemp, readFile, rm} from 'node:fs/promises';
import {createRequire} from 'node:module';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';

const {chromium} = createRequire(import.meta.url)('playwright-core');
const [studentFolder, chromeExecutable] = process.argv.slice(2);
assert(studentFolder && chromeExecutable, 'Supply the Student folder and Chrome path');
const url = pathToFileURL(join(studentFolder,'Student-Worksheet.html')).href;
const downloads = await mkdtemp(join(tmpdir(),'mynur-worksheet-'));
let browser;
try {
  browser = await chromium.launch({executablePath:chromeExecutable, headless:true,
    chromiumSandbox:true, downloadsPath:downloads});
  const context = await browser.newContext({offline:true, acceptDownloads:true,
    serviceWorkers:'block', reducedMotion:'reduce', viewport:{width:320,height:568}});
  context.setDefaultTimeout(5000);
  const errors = [];
  await context.route('**/*', route=>{
    if (/^(file|blob|about|data):/.test(route.request().url())) return route.continue();
    errors.push('External request');
    return route.abort();
  });
  const blank = Array(15).fill('');
  const answers = blank.map((_,i)=>'答 '+(i+1));
  answers[1] = '  先预测\n再验证 ⭐  ';
  answers[6] = '';
  answers[14] = '</textarea><b id="draft-literal">A & B</b>\n"5 < 6"';
  const draft = {format:'mynur-worksheet',version:1,answers};
  const saved = join(downloads,'我的记录 draft.json');
  const values = page=>page.locator('main textarea').evaluateAll(fields=>fields.map(f=>f.value));
  async function worksheet(hash='') {
    const page = await context.newPage();
    // Keep chooser interception active across rapid keyboard retries.
    page.on('filechooser', chooser=>{if(chooser.isMultiple())errors.push('Unexpected multiple selection')});
    page.on('pageerror', e=>errors.push(e.message));
    page.on('console', m=>{if(m.type()==='error')errors.push(m.text())});
    await page.goto(url+hash);
    assert.equal(await page.locator('html').getAttribute('lang'),hash ? 'en' : 'zh-CN');
    assert.deepEqual(await values(page),blank);
    return page;
  }
  async function openFile(page, file=saved) {
    const [picker] = await Promise.all([
      page.waitForEvent('filechooser'), page.locator('#draft-open').press('Enter')
    ]);
    assert.equal(await picker.element().getAttribute('id'),'draft-input');
    await picker.setFiles(file);
  }
  async function checkRestored(page) {
    await page.waitForFunction(first=>document.querySelector('main textarea').value===first,answers[0]);
    assert.deepEqual(await values(page),answers);
    assert(await page.locator('#draft-dialog').isHidden());
    await page.evaluate(()=>window.dispatchEvent(new Event('beforeprint')));
    assert.deepEqual(await page.locator('main .paper').allTextContents(),answers);
    assert.equal(await page.locator('#draft-literal').count(),0);
    await page.evaluate(()=>window.dispatchEvent(new Event('afterprint')));
    assert.deepEqual(await values(page),answers);
  }

  const source = await worksheet();
  const activities = ['00-Start.html','workshop83.html','workshop84.html','Lab.html','Replay.html'];
  const links = source.locator('a.activity');
  assert.deepEqual(await links.evaluateAll(items=>items.map(a=>a.getAttribute('href'))),activities);
  assert(await links.evaluateAll(items=>items.every(a=>
    a.target==='_blank' && a.relList.contains('noopener') && a.relList.contains('noreferrer'))));
  await source.emulateMedia({media:'print'});
  assert.equal(await source.locator('a.activity:visible').count(),0);
  await source.emulateMedia({media:'screen'});
  assert.equal(await source.locator('a.activity:visible').count(),activities.length);
  for (const [i,value] of answers.entries()) await source.locator('main textarea').nth(i).fill(value);
  await source.locator('[data-lang=en]').click();
  assert.equal(await source.locator('html').getAttribute('lang'),'en');
  assert.deepEqual(await values(source),answers);
  const [download] = await Promise.all([
    source.waitForEvent('download'), source.locator('#draft-save').click()
  ]);
  assert.match(download.suggestedFilename(),/\.json$/i);
  await download.saveAs(saved);
  assert.deepEqual(JSON.parse(await readFile(saved,'utf8')),draft);
  await source.close();

  // Reopen the actual download in a fresh tab. No typing should be needed to protect it.
  const restored = await worksheet('#en');
  await openFile(restored);
  await checkRestored(restored);
  assert.equal(await restored.locator('html').getAttribute('lang'),'en');
  assert((await restored.locator('#draft-status').innerText()).trim());
  const [leaveType] = await Promise.all([
    restored.waitForEvent('dialog').then(async dialog=>{
      await dialog.dismiss();
      return dialog.type();
    }),
    restored.close({runBeforeUnload:true})
  ]);
  assert.equal(leaveType,'beforeunload');
  await restored.locator('[data-lang="zh-CN"]').click();
  assert.equal(await restored.locator('html').getAttribute('lang'),'zh-CN');
  assert.deepEqual(await values(restored),answers);
  await restored.close();

  const prior = [...blank];
  prior[14] = '自己的答案\n保留这一行';
  async function delayFile(page) {
    await page.evaluate(()=>{
      const read = File.prototype.arrayBuffer;
      File.prototype.arrayBuffer = async function() {
        File.prototype.arrayBuffer = read;
        const bytes = await read.call(this);
        await new Promise(resolve=>window.releaseDraftRead=resolve);
        return bytes;
      };
    });
  }
  // Delay one real read until a student has typed into the previously empty sheet.
  const slow = await worksheet();
  await delayFile(slow);
  try {
    await openFile(slow);
    await slow.waitForFunction(()=>!!window.releaseDraftRead);
    await slow.locator('main textarea').last().fill(prior[14]);
  } finally {
    await slow.evaluate(()=>window.releaseDraftRead?.());
  }
  await slow.evaluate(()=>new Promise(requestAnimationFrame));
  assert.deepEqual(await values(slow),prior,'A late read must not replace new input');
  await slow.close();

  // A second picker supersedes a slow read even before its own file is chosen.
  const choosing = await worksheet();
  await choosing.locator('main textarea').last().fill(prior[14]);
  await delayFile(choosing);
  await openFile(choosing);
  await choosing.waitForFunction(()=>!!window.releaseDraftRead);
  const [newPicker] = await Promise.all([
    choosing.waitForEvent('filechooser'),choosing.locator('#draft-open').press('Enter')
  ]);
  await choosing.evaluate(()=>window.releaseDraftRead());
  await choosing.evaluate(()=>new Promise(requestAnimationFrame));
  assert(await choosing.locator('#draft-dialog').isHidden(),'The first read must be superseded');
  const second = {...draft,answers:answers.map((a,i)=>i===0?'另一个草稿':a)};
  await newPicker.setFiles({name:'second.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(second))});
  await choosing.locator('#draft-apply').click();
  assert.deepEqual(await values(choosing),second.answers);
  await choosing.close();

  // Only the last answer is filled. Re-selecting the same file must work after cancellation.
  const editing = await worksheet();
  await editing.locator('main textarea').last().fill(prior[14]);
  const dialog = editing.locator('#draft-dialog');
  for (const key of ['Enter','Escape','apply']) {
    await openFile(editing);
    await dialog.waitFor({state:'visible'});
    assert(await editing.locator('#draft-cancel').evaluate(e=>e===document.activeElement));
    assert.deepEqual(await values(editing),prior);
    if (key==='apply') await editing.locator('#draft-apply').click();
    else await editing.keyboard.press(key);
    await dialog.waitFor({state:'hidden'});
    if (key!=='apply') assert.deepEqual(await values(editing),prior);
  }
  await checkRestored(editing);
  // Opening identical content must not discard the only backup of the student's work.
  const previousStatus = await editing.locator('#draft-status').innerText();
  await openFile(editing);
  await editing.waitForFunction(previous=>{
    const text = document.querySelector('#draft-status').innerText;
    return text && text!==previous && !text.startsWith('正在');
  },previousStatus);
  assert(await dialog.isHidden(),'The draft already matches');
  await editing.locator('#draft-undo').click();
  assert.deepEqual(await values(editing),prior);
  await editing.close();

  const valid = Buffer.from(JSON.stringify(draft));
  const encoding = Buffer.from(valid);
  encoding[encoding.indexOf('A & B')] = 0xff; // Inside a string, still parseable with a lossy decoder.
  const large = Buffer.concat([valid,Buffer.alloc(2*1024*1024,0x20)]); // Legal JSON whitespace.
  // A fresh tab for each error prevents a stale status from satisfying the next assertion.
  for (const [label,invalid] of Object.entries({
    encoding, large, empty:{...draft,answers:blank}, syntax:Buffer.from('{'), format:{...draft,format:'another-file'}, version:{...draft,version:2},
    extra:{...draft,unexpected:true}, short:{...draft,answers:answers.slice(1)},
    long:{...draft,answers:[...answers,'']}, type:{...draft,answers:[...answers.slice(0,14),42]}
  })) {
    const page = await worksheet('#en');
    await page.locator('main textarea').last().fill(prior[14]);
    const status = page.locator('#draft-status');
    const buffer = Buffer.isBuffer(invalid) ? invalid : Buffer.from(JSON.stringify(invalid));
    await openFile(page,{name:label+'.json',mimeType:'application/json',buffer});
    await page.locator('#draft-status[data-problem]').waitFor({state:'visible'});
    assert(await status.isVisible(),label);
    assert.match(await status.innerText(),/[a-z]/i,label);
    assert(await page.locator('#draft-dialog').isHidden(),label);
    assert.deepEqual(await values(page),prior,label);
    await page.close();
  }
  assert.deepEqual(errors,[]);
  console.log('Worksheet drafts, leave protection, late reads, reimport, undo and validation OK');
} finally {
  try { await browser?.close(); }
  finally { await rm(downloads,{recursive:true,force:true,maxRetries:3}); }
}
