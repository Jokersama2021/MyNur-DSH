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
    if (tab==='#tools') {
      const viewport = page.viewportSize();
      const initial = await page.inputValue('#project-name');
      for (const name of [initial,'w'.repeat(35)]) {
        await page.fill('#project-name',name);
        assert((await page.textContent('#create')).includes(' '+name+' --output-root '));
        for (const [format,mm] of [['A4',210],['Letter',215.9]]) {
          const label = format+' with '+name.length+' character project name';
          const output = name===initial && format==='A4' ? pdf : await print(format);
          if (localLink.test(output)) failures.push(label+' prints a local file link');
          if (output.match(/\/Type\s*\/Page\b/g)?.length!==1) failures.push(label+' should fit on one page');
          // Emulate the printable width between the two 12 mm page margins.
          await page.setViewportSize({...viewport,width:Math.round((mm-24)*96/25.4)});
          await page.emulateMedia({media:'print'});
          const fits = await page.locator('#create').evaluate(pre=>{
            const range = document.createRange();
            range.selectNodeContents(pre);
            let offset = pre.textContent.indexOf('--output-root');
            if (offset<0) return false;
            const nodes = document.createTreeWalker(pre,NodeFilter.SHOW_TEXT);
            while (nodes.nextNode()) {
              if (offset<nodes.currentNode.length) break;
              offset -= nodes.currentNode.length;
            }
            range.setStart(nodes.currentNode,offset);
            const box = range.getBoundingClientRect();
            return box.width>0 && box.height<=parseFloat(getComputedStyle(pre).lineHeight)
              && pre.scrollWidth<=pre.clientWidth && pre.getBoundingClientRect().right<=innerWidth+1;
          });
          if (!fits) failures.push(label+' splits or overflows create.py options');
          await page.emulateMedia({media:null});
          await page.setViewportSize(viewport);
        }
      }
      await page.fill('#project-name',initial);
    }
    if (file==='Replay.html') {
      await page.click('#grid');
      await page.selectOption('#scenario','sequence');
      await page.locator('#slider').press('Home');
      for (let i=1;i<19;i++) await page.keyboard.press('ArrowRight');
      await page.click('#compare');
      assert.equal(await page.inputValue('#slider'),'19');
      assert(await page.isVisible('#trial-note'));
      for (const open of [false,true]) {
        if (open) await page.click('details summary');
        assert.equal(await page.locator('details').evaluate(el=>el.open),open);
        const letter = await print('Letter');
        const label = 'Grid comparison at step 19 (details '+(open?'open':'closed')+')';
        if (localLink.test(letter)) failures.push(label+' prints a local file link');
        if (letter.match(/\/Type\s*\/Page\b/g)?.length!==1) failures.push(label+' should fit on one Letter page');
      }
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
