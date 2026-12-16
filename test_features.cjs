// Development only: NODE_PATH=.../node_modules node test_features.cjs
const {chromium} = require('playwright-core');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const {spawn} = require('node:child_process');
const {createInterface} = require('node:readline');
const {once} = require('node:events');
const tmp = fs.mkdtempSync(path.join(require('node:os').tmpdir(), 'markdown-ui-'));
const file = path.join(tmp, 'Reading #1.md');
const executable = process.env.MARKDOWN_BIN || path.join(__dirname, 'markdown');
const errors = [];
let browser;

async function live(args, task) {
  const server = spawn(executable, ['-ui', '--offline', '--no-open', ...args], {stdio:['ignore','pipe','inherit']});
  const page = await browser.newPage({viewport:{width:1250, height:850}});
  const timer = setTimeout(() => server.kill(), 25000);
  page.setDefaultTimeout(5000);
  page.on('pageerror', error => errors.push(error.message));
  try {
    for await (const line of createInterface({input:server.stdout})) {
      if (!line.startsWith('http://')) continue;
      await page.goto(line);
      await page.waitForSelector('html[data-md-ready=true]');
      await task(page, name => page.getByRole('button', {name, exact:true}));
      return;
    }
    throw Error('No local reader started');
  } finally {
    clearTimeout(timer);
    await page.close();
    if (server.exitCode == null && server.signalCode == null) {
      const stopped = once(server, 'exit');
      server.kill();
      await stopped;
    }
  }
}

async function exportsTest() {
  const html = path.join(tmp, 'snapshot.html');
  fs.writeFileSync(file, '# Original');
  const image = path.join(tmp, 'sample.svg');
  fs.writeFileSync(image, '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20"><circle cx="10" cy="10" r="9" fill="teal"/></svg>');
  await live(['--split','--no-autosave',file], async (page, button) => {
    const text = '# Draft\n\n$e^2$\n\n```mermaid\nflowchart LR\n A --> B\n```\n\n![Image](sample.svg)';
    await page.locator('#markdown-editor').fill(text);
    await button('Export').click();
    const done = page.waitForEvent('download');
    await button('Download HTML').click();
    const download = await done;
    assert.equal(download.suggestedFilename(), 'Reading #1.html');
    await download.saveAs(html);
    assert(!fs.readFileSync(html,'utf8').includes(new URL(page.url()).pathname.split('/')[1]));
    await page.evaluate(() => {
      window.print = () => {
        const sheet = document.querySelector('.print-document');
        window.printed = !!sheet?.querySelector('mjx-container svg') && !!sheet?.querySelector('.visual-stage svg') &&
          sheet?.querySelector('img').src.startsWith('data:') && sheet.querySelector('h1').textContent === 'Draft';
        window.dispatchEvent(new Event('afterprint'));
      };
    });
    await button('Export').click();
    await button('Print / Save as PDF').click();
    await page.waitForFunction(() => window.printed === true);
    assert.equal(await page.locator('.print-document').count(), 0);
    assert.equal(await page.locator('#markdown-editor').inputValue(), text);
    assert.equal(fs.readFileSync(file,'utf8'), '# Original');
  });
  fs.unlinkSync(image);
  const offline = await browser.newPage({offline:true, javaScriptEnabled:false});
  const requests = [];
  offline.on('request', r => { if (!r.isNavigationRequest()) requests.push(r.resourceType()); });
  await offline.goto(pathToFileURL(html).href);
  assert.equal(await offline.locator('article h1').innerText(), 'Draft');
  assert(await offline.locator('mjx-container svg').isVisible());
  assert(await offline.locator('.visual-stage svg').isVisible());
  assert.equal(await offline.locator('img').evaluate(n => n.naturalWidth), 20);
  assert.equal(await offline.locator('script,button,textarea,base,link').count(), 0);
  assert.deepEqual(requests, []);
  await offline.close();
  console.log('PASS unsaved draft, print snapshot, HTML offline after removal of server and local image (JS disabled)');
}

async function workspaceTest() {
  const nested = path.join(tmp, 'folder #1');
  fs.mkdirSync(nested);
  fs.writeFileSync(path.join(nested, 'Topic #1.md'), '# Forest\n\nA rare bird.');
  fs.writeFileSync(path.join(tmp, 'README.md'), '# Intro\n\nSee forest.');
  fs.writeFileSync(path.join(tmp, '.hidden.md'), '# Forest');
  await live([tmp], async (page, button) => {
    const query = page.getByRole('searchbox', {name:'Search documents'});
    await query.fill('forest');
    const hits = page.locator('.file-results a');
    await page.waitForFunction(() => document.querySelector('.file-results a')?.innerText.includes('Topic #1.md'));
    assert.equal(await hits.count(), 2);
    await query.press('Enter');
    await page.getByRole('heading', {name:/Forest/}).waitFor();
    assert.equal(await page.locator('#markdown-editor').count(), 0);
    await button('Files').click();
    await query.fill('rare bird');
    await page.waitForFunction(() => document.querySelector('.file-results a')?.innerText.includes('rare bird'));
    assert.equal(await hits.count(), 1);
    await query.press('Escape');
    await page.goBack();
    await page.getByRole('heading', {name:/Intro/}).waitFor();
  });
  await live(['--split', '--browse', '--no-autosave', file], async (page, button) => {
    await page.locator('#markdown-editor').fill('kept draft');
    await button('Files').click();
    const next = page.waitForEvent('popup');
    await page.locator('.file-results a').filter({hasText:'Topic #1.md'}).click();
    const other = await next;
    await other.getByRole('heading', {name:/Forest/}).waitFor({timeout:5000});
    assert.equal(await other.locator('#markdown-editor').count(), 0);
    assert.equal(await page.locator('#markdown-editor').inputValue(),'kept draft');
    await other.close();
  });
  const root = path.join(tmp, 'selected'), outside = path.join(tmp, 'outside');
  fs.mkdirSync(root);
  fs.mkdirSync(outside);
  fs.writeFileSync(path.join(root, 'note.md'), 'Inside');
  fs.writeFileSync(path.join(outside, 'note.md'), 'Outside');
  await live(['--browse', '--no-watch', path.join(root, 'note.md')], async page => {
    const status = () => page.evaluate(() => Promise.all([
      window.MD_CONFIG.filesUrl + '?q=outside', window.MD_CONFIG.contentUrl,
      window.MD_CONFIG.fileRoot + 'image.png'
    ].map(async url => (await fetch(url)).status)));
    fs.writeFileSync(path.join(root, 'image.png'), 'Inside');
    fs.writeFileSync(path.join(outside, 'image.png'), 'Outside');
    assert.deepEqual(await status(), [200, 200, 200]);
    fs.renameSync(root, root + '-moved');
    fs.symlinkSync(outside, root);
    assert.deepEqual(await status(), [404, 404, 404]);
    fs.unlinkSync(root);
    fs.renameSync(outside, root);
    assert.deepEqual(await status(), [404, 404, 404]);
  });
  console.log('PASS opt-in folder navigation, heading and text ranking, read-only notes, draft retained');
}

async function imageTest() {
  fs.writeFileSync(file, '# Original');
  const before = fs.readdirSync(tmp).sort();
  await live(['--split','--no-autosave',file], async (page, button) => {
    const input = page.locator('#markdown-editor');
    await page.waitForFunction(() => !document.querySelector('#markdown-editor').disabled);
    await input.fill('A pond');
    async function image(type, move = false) {
      await input.evaluate(async (el, [type, move]) => {
        el.setSelectionRange(2,6);
        const canvas = document.createElement('canvas');
        canvas.width = 64; canvas.height = 50;
        canvas.getContext('2d').fillRect(0,0,64,50);
        const blob = await new Promise(ok => canvas.toBlob(ok));
        const transfer = new DataTransfer();
        transfer.items.add(new File([blob], 'picture.png', {type: 'image/png'}));
        const e = type === 'paste' ? new ClipboardEvent(type,{clipboardData:transfer,cancelable:true}) :
                                    new DragEvent(type,{dataTransfer:transfer,cancelable:true});
        el.dispatchEvent(e);
        if (move) el.setSelectionRange(0,0);
      }, [type,move]);
    }
    await image('paste');
    await page.locator('article img[alt="pond"]').waitFor();
    assert.match(await input.inputValue(), /^A !\[pond\]\(data:image\/png;base64,/);
    await input.press('Control+z');
    assert.equal(await input.inputValue(),'A pond');
    await image('drop',true);
    await page.getByText(/Selection changed/).waitFor();
    assert.equal(await input.inputValue(),'A pond');
    await image('drop');
    await page.locator('article img[alt="pond"]').waitFor();
    await button('Save').click();
    await page.waitForFunction(() => document.querySelector('.save-status').textContent==='Saved');
    assert.equal(fs.readFileSync(file,'utf8'),await input.inputValue());
    assert.deepEqual(fs.readdirSync(tmp).sort(),before);
  });
  console.log('PASS inline image paste and drop, undo, stale selection guard, no extra files');
}

async function readerTest() {
  const body = `---
name: Notes
---
# Trip

- [ ] Camp
  - [x] Lake

> 1. [ ] Tent

\`\`\`md
- [ ] Not a task
\`\`\`

<input type="checkbox" class="task-list-item-checkbox" data-markdown-task="0">

| Name | Count |
|---|---:|
| North | 10 |
| South | 2 |
| East | 5 |`;
  fs.writeFileSync(file, body);
  await live([file], async (page, button) => {
    const boxes = page.locator('article input[type=checkbox]');
    await page.getByText('1/3 tasks').waitFor();
    assert(await boxes.nth(3).isDisabled());
    await boxes.first().check();
    await page.getByText('2/3 tasks').waitFor();
    assert.equal(fs.readFileSync(file,'utf8'),body);
    await button('Reset tasks').click();
    assert.equal(await boxes.first().isChecked(),false);
    await page.getByText('Table tools').click();
    const rows = page.locator('article table:not(.metadata-table) tbody tr:visible');
    await page.getByLabel('Sort column').selectOption({label:'Count'});
    assert.match(await rows.first().innerText(),/South/);
    await button('Descending').click();
    assert.match(await rows.first().innerText(),/North/);
    await page.getByPlaceholder('Filter rows').fill('east');
    assert.equal(await rows.count(),1);
    const result = await page.evaluate(async () => {
      const doc = new DOMParser().parseFromString((await window.markdownSnapshot()).html,'text/html');
      return [...doc.querySelectorAll('table:not(.metadata-table) tbody tr:not([hidden])')].map(row => row.cells[0].textContent);
    });
    assert.deepEqual(result, ['North','South','East']);
    await button('Reset table').click();
    assert.equal(await rows.count(),3);
    assert.match(await rows.nth(1).innerText(),/South/);
  });
  await live(['--split','--no-autosave',file], async (page, button) => {
    const input = page.locator('#markdown-editor');
    const boxes = page.locator('article input[type=checkbox]');
    await page.getByText('1/3 tasks').waitFor();
    assert(await boxes.nth(3).isDisabled());
    await boxes.nth(2).click();
    await page.getByText('2/3 tasks').waitFor();
    assert.equal(await input.inputValue(),body.replace('[ ] Tent','[x] Tent'));
    await input.press('Control+z');
    await page.getByText('1/3 tasks').waitFor();
    assert.equal(await input.inputValue(),body);
    await boxes.nth(1).click();
    await page.getByText('0/3 tasks').waitFor();
    await button('Save').click();
    await page.waitForFunction(() => document.querySelector('.save-status').textContent==='Saved');
    assert.equal(fs.readFileSync(file,'utf8'),body.replace('[x] Lake','[ ] Lake'));

    const nested = `- - [ ] Child [ ] literal

> 1. > - [x] Quoted

<input type="checkbox" class="task-list-item-checkbox" data-markdown-task="0">`;
    await input.fill(nested);
    await page.getByText('1/2 tasks').waitFor();
    assert(await boxes.nth(2).isDisabled());
    for (const [index, before, after] of [[0,'[ ] Child','[x] Child'],[1,'[x] Quoted','[ ] Quoted']]) {
      await boxes.nth(index).click();
      assert.equal(await input.inputValue(), nested.replace(before, after));
      await input.press('Control+z');
      await page.getByText('1/2 tasks').waitFor();
      assert.equal(await input.inputValue(), nested);
    }
  });
  console.log('PASS read-only progress, mapped edits with undo, table sort/filter/reset and canonical export');
}

(async () => {
  try {
    browser = await chromium.launch({executablePath:process.env.CHROME || '/usr/bin/google-chrome', chromiumSandbox:true});
    await exportsTest();
    await workspaceTest();
    await imageTest();
    await readerTest();
    assert.deepEqual(errors, []);
  } finally {
    if (browser) await browser.close();
    fs.rmSync(tmp, {recursive:true, force:true});
  }
})().catch(err => { console.error(err); process.exitCode=1; });
