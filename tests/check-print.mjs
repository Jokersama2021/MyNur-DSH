// SPDX-License-Identifier: Apache-2.0
// node tests/check-print.mjs <classroom directory> <Chrome executable> [offline directory]
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';

const {chromium} = createRequire(import.meta.url)('playwright-core');
const [folder, executablePath, offline] = process.argv.slice(2);
assert(folder && executablePath, 'Supply the classroom folder and Chrome path');
const browser = await chromium.launch({executablePath, headless:true, chromiumSandbox:true});
try {
  const page = await browser.newPage({offline:true, reducedMotion:'reduce'});
  const failures = [];
  page.on('pageerror', error=>failures.push(error.message));
  await page.route('**/*', route=>route.request().url().startsWith('file:') ? route.continue() : route.abort());
  const print = async (format='A4')=>(await page.pdf({
    format, printBackground:false, displayHeaderFooter:false,
  })).toString('latin1');
  // Verify Chrome exposes URI annotations before relying on its PDF representation.
  const localLink = /\/URI\s*\(file:/i;
  await page.setContent('<a href="file:///print-probe.html">Local link</a>');
  assert(localLink.test(await print()), 'Cannot detect local PDF links in this Chrome build');

  const check = async (file, tab='')=>{
    await page.goto(pathToFileURL(join(tab ? offline : folder,file)).href + tab);
    const links = ()=>page.locator('a[href]:visible').evaluateAll(nodes=>nodes.map(a=>a.getAttribute('href')));
    const before = await links();
    if (file==='00-Start.html') {
      assert(before.includes('Lab.html') && before.includes('Replay.html'));
    }
    if (tab) {
      const prefix = {'#play':'Classroom/00-Start.html','#teach':'MyNur-Students-','#tools':'MyNur-MCP-'}[tab];
      assert(before.some(href=>href.startsWith(prefix)),tab+' missing relative screen link');
    }
    const pdf = await print();
    if (localLink.test(pdf)) failures.push(file+tab+' prints a local file link');
    if (pdf.match(/\/Type\s*\/Page\b/g)?.length!==1) failures.push(file+tab+' should fit on one A4 page');
    if (tab==='#tools' && (await print('Letter')).match(/\/Type\s*\/Page\b/g)?.length!==1) {
      failures.push('The tools and version footer should fit on Letter');
    }
    assert.deepEqual(await links(),before,file+tab+' screen links changed after printing');
  };
  for (const file of ['00-Start.html','Lab.html','Replay.html']) await check(file);
  if (offline) for (const tab of ['#play','#teach','#tools']) await check('从这里开始.html',tab);
  assert.deepEqual(failures,[]);
  console.log('A4 classroom pages and local PDF links passed.');
} finally {
  await browser.close();
}
