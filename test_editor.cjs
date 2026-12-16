// Optional browser regression suite: NODE_PATH=.../node_modules node test_editor.cjs
// Requires playwright-core and Chrome on the test host only. No live documents.
const {chromium} = require('playwright-core');
const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const {createInterface} = require('node:readline');
const dir = fs.mkdtempSync(path.join(require('node:os').tmpdir(), 'editor-'));
const file = path.join(dir, 'Reading #1.md');
const disk = () => fs.readFileSync(file, 'utf8');
const original = '# Notes\n\nA draft';
const executable = process.env.MARKDOWN_BIN || path.join(__dirname, 'markdown');
function deadline(promise, label) {
  let timer;
  const timeout = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error(`Timed out waiting for ${label}`)), 5000);
  });
  return Promise.race([promise, timeout]).finally(() => clearTimeout(timer));
}

async function address(server) {
  for await (const line of createInterface({input: server.stdout})) {
    if (line.startsWith('http://')) return line;
  }
  throw new Error('Could not start editor');
}

async function exercise(autosave) {
  fs.writeFileSync(file, original);
  const server = spawn(executable, ['--split', autosave ? '--no-watch' : '--no-autosave', '--offline', '--no-open', file],
                       {stdio: ['ignore', 'pipe', 'inherit']});
  let browser;
  try {
    const url = await deadline(address(server), 'editor startup');
    browser = await chromium.launch({executablePath: process.env.CHROME || '/usr/bin/google-chrome',
                                     chromiumSandbox: true});
    const page = await browser.newPage({viewport: {width: 1360, height: 850}});
    page.setDefaultTimeout(4500);
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    const source = page.getByRole('textbox', {name: 'Markdown source'});
    const button = name => page.getByRole('button', {name, exact: true});
    const text = () => source.inputValue();
    const status = () => page.locator('.save-status').innerText();
    const saved = () => page.waitForFunction(() => document.querySelector('.save-status').textContent === 'Saved');
    const ready = value => page.waitForFunction(s => window.mdReader.getSource() === s, value);
    if (autosave) await page.clock.install();
    await page.goto(url);
    await saved();
    assert.equal(await text(), original);
    let writes = 0;
    page.on('request', req => { if (req.method() === 'PUT') writes++; });
    async function duringSave(value, edit) {
      let capture, held, response;
      const sent = new Promise(resolve => { capture = resolve; });
      await page.route('**/api/document?*', route => {
        if (held || route.request().method() !== 'PUT') return route.continue();
        held = route;
        capture();
      });
      try {
        await source.fill(value);
        if (autosave) await page.clock.runFor(600);
        else await button('Save').click();
        await deadline(sent, 'PUT request');
        response = await held.fetch({timeout: 4500});
        assert.equal(response.status(), 200);
        assert.equal(disk(), value);
        await deadline(edit(), 'edits during held PUT');
      } finally {
        await deadline(Promise.all([
          response ? held.fulfill({response}) : held?.abort(),
          page.unrouteAll({behavior: 'wait'})
        ]), 'PUT cleanup');
      }
    }
    if (autosave) {
      await page.clock.pauseAt(Date.now() + 60000);
      for (const queued of [false, true]) {
        const before = writes;
        await duringSave('A', async () => {
          if (queued) {
            await source.fill('explicit');
            await source.press('Control+s');
          }
          await source.fill('B');
          await page.clock.runFor(150);
          // Input already says Unsaved. Wait for the acknowledgement to
          // update it again, after the queued save too, before testing time.
          await page.evaluate(() => {
            const status = document.querySelector('.save-status');
            window.acknowledged = false;
            const observer = new MutationObserver(() => {
              if (status.textContent !== 'Unsaved') return;
              window.acknowledged = true;
              observer.disconnect();
            });
            observer.observe(status, {childList: true});
          });
        });
        await page.waitForFunction(() => window.acknowledged);
        const submitted = queued ? 'explicit' : 'A';
        assert.equal(disk(), submitted);
        if (!queued) await source.fill('C');
        await page.clock.runFor(queued ? 449 : 599);
        assert.equal(await status(), 'Unsaved', 'Autosave must wait 600 ms from the last input');
        assert.equal(disk(), submitted);
        await page.clock.runFor(1);
        await saved();
        assert.equal(disk(), queued ? 'B' : 'C');
        assert.equal(await text(), disk());
        assert.equal(await page.locator('article').innerText(), disk());
        assert.equal(writes - before, queued ? 3 : 2);
      }
      assert.deepEqual(errors, []);
      console.log('PASS one autosave deadline per edit across held and queued saves');
      return;
    }
    await source.fill('**Live**');
    await page.locator('article strong:has-text("Live")').waitFor();
    await page.waitForTimeout(900);
    assert.equal(writes, 0);
    assert.equal(disk(), original);
    assert.equal(await status(), 'Unsaved');
    await source.press('Control+s');
    await saved();
    assert.equal(disk(), '**Live**');
    console.log('PASS manual mode keeps the preview live without writing');
    await duringSave('first', async () => {
      await source.fill('second');
      await source.press('Control+s');
      await source.fill('not submitted');
    });
    await page.waitForFunction(() => document.querySelector('.save-status').textContent === 'Unsaved');
    await page.waitForTimeout(850);
    assert.equal(disk(), 'second');
    assert.equal(await text(), 'not submitted');
    assert.equal(await status(), 'Unsaved');
    assert.equal(writes, 3);
    console.log('PASS only explicitly submitted edits queued during a save');
    assert.match(await page.locator('.editor-pane').innerText(), /Manual save/);
    await source.fill('# Field notes\n\nA **short** note.\n');
    await ready(await text());
    assert.equal(await page.locator('.source-line').count(), 4);
    assert.match(await page.locator('.source-heading').first().innerText(), /Field notes/);
    assert.equal(await page.locator('.source-strong').first().textContent(), '**short**');
    assert.match(await page.locator('.editor-stats').innerText(), /5 words/);
    assert.match(await page.locator('.editor-stats').innerText(), /4 lines/);
    const sample = '## Text\n\n```html\n<img src=x onerror=alert(1)>\n```\n\n' + 'Long sample '.repeat(40);
    await source.fill(sample);
    await ready(sample);
    assert.equal(await page.locator('.source-line img').count(), 0);
    assert.deepEqual(await page.locator('.source-line').allTextContents(), sample.split('\n'));
    console.log('PASS live word/line counts, source styling and literal markup');
    const select = (start, end = start) => source.evaluate((el, [a, b]) => {
      el.focus(); el.setSelectionRange(a, b);
    }, [start, end]);
    async function shortcut(value, key, expected) {
      await source.fill(value);
      await select(0, value.length);
      await source.press(key);
      assert.equal(await text(), expected, key + ': ' + await text());
    }
    await shortcut('word', 'Control+b', '**word**');
    await source.press('Control+z');
    assert.equal(await text(), 'word');
    await shortcut('phrase', 'Control+i', '*phrase*');
    await shortcut('name', 'Control+e', '`name`');
    const urlText = 'https://example.org/docs';
    await page.context().grantPermissions(['clipboard-write']);
    await page.evaluate(url => navigator.clipboard.writeText(url), urlText);
    await shortcut('docs', 'Control+k', '[docs](https://)');
    await source.press('Control+v');
    assert.equal(await text(), `[docs](${urlText})`);
    await source.fill('See [docs](<old.example/path>)');
    await select('See [docs](<'.length, 'See [docs](<old.example'.length);
    await source.press('Control+v');
    assert.equal(await text(), `See [docs](<${urlText}/path>)`);
    await shortcut('one\ntwo', 'Control+Shift+7', '1. one\n2. two');
    await shortcut('one\ntwo', 'Control+Shift+8', '- one\n- two');
    async function enter(value, expected, at = value.length) {
      await source.fill(value);
      await select(at);
      await source.press('Enter');
      assert.equal(await text(), expected, value);
    }
    await enter('  9. nine', '  9. nine\n  10. ');
    await enter('- [x] complete', '- [x] complete\n- [ ] ');
    await enter('> cite', '> cite\n> ');
    await enter('- test\n- ', '- test\n');
    await enter('```\n- test', '```\n- test\n');
    async function pasteLink(value, end = value.length) {
      await source.fill(value);
      await select(end - 4, end);
      return source.evaluate(el => {
        const data = new DataTransfer();
        data.setData('text/plain', 'https://example.org/a(b)');
        return el.dispatchEvent(new ClipboardEvent('paste', {clipboardData: data, cancelable: true}));
      });
    }
    assert.equal(await pasteLink('docs'), false);
    assert.equal(await text(), '[docs](https://example.org/a%28b%29)');
    assert.equal(await pasteLink('~~~\ndocs'), true);
    for (const prefix of ['> ```\n> ', '> > ~~~js\n> > ', '>>> ```\n>>> ', '    ', '\t', '>     ', '> > \t']) {
      await enter(prefix + '- ', prefix + '- \n');
      assert.equal(await pasteLink(prefix + 'docs'), true, prefix);
    }
    await enter('> ```\n> ```\n> - ok', '> ```\n> ```\n> - ok\n> - ');
    await enter('> ```\n- ok', '> ```\n- ok\n- ');
    for (const [open, indent, close] of [
      ['- ```js', '  ', '```'], ['1. ~~~', '   ', '~~~'], ['> + ```', '>   ', '```'],
      ['- > ```', '  > ', '```'], ['1. outer\n   - ```', '     ', '```']
    ]) {
      const start = open + '\n' + indent, end = '\n' + indent + close;
      await enter(start + '- ' + end, start + '- \n' + end, start.length + 2);
      const block = start + 'docs' + end;
      assert.equal(await pasteLink(block, start.length + 4), true, open);
      await enter(block + '\n\n- item', block + '\n\n- item\n- ');
      assert.equal(await pasteLink(block + '\n\ndocs'), false, open);
    }
    await enter('- outer\n  - inner', '- outer\n  - inner\n  - ');
    assert.equal(await pasteLink('[old](https://example.org/a(b)) docs'), false);
    console.log('PASS formatting, undo, list and quote continuation, smart paste and code guards');
    await source.fill('zero\nalpha\nalpha\nlast');
    await select(0);
    await source.press('Control+h');
    const find = page.getByRole('textbox', {name: 'Find in source'});
    const replace = page.getByRole('textbox', {name: 'Replace with'});
    await find.fill('alpha');
    assert.equal(await page.locator('.find-status').innerText(), '1 of 2');
    await find.press('Enter');
    assert.equal(await page.locator('.find-status').innerText(), '2 of 2');
    assert.equal(await page.locator('.source-mirror mark').textContent(), 'alpha');
    assert.equal(await page.locator('.source-line:has(mark)').getAttribute('data-number'), '3');
    await replace.fill('other');
    await button('Replace').click();
    assert.equal(await text(), 'zero\nalpha\nother\nlast');
    await find.fill('o');
    await replace.fill('$1');
    await button('Replace all').click();
    assert.equal(await text(), 'zer$1\nalpha\n$1ther\nlast');
    await page.keyboard.press('Escape');
    await source.press('Control+z');
    assert.equal(await text(), 'zero\nalpha\nother\nlast');
    await source.press('Control+f');
    await find.fill('missing');
    assert.equal(await page.locator('.find-status').innerText(), 'No matches');
    await find.press('Escape');
    assert.ok(await find.isHidden());
    assert.equal(await page.locator('.source-mirror mark').count(), 0);
    console.log('PASS source search, literal replace one and undoable replace all');
    await button('Edit only').click();
    const filter = page.getByRole('searchbox', {name: 'Filter headings'});
    for (const [prefix, forced] of [
      ['short\n'.repeat(200) + '\n', true], ['- ' + 'word '.repeat(60500) + '\n\n', false], ['\n'.repeat(8100), false]
    ]) {
      await page.emulateMedia({forcedColors: forced ? 'active' : 'none'});
      const big = prefix + '## Destination\n\nneedle\n' + 'line\n'.repeat(600) + 'end';
      await source.evaluate((el, value) => {
        el.value = value;
        el.setSelectionRange(0, 0);
        el.dispatchEvent(new Event('input', {bubbles: true}));
      }, big);
      await ready(big);
      assert.equal(await page.evaluate(() => matchMedia('(forced-colors: active)').matches), forced);
      assert.equal(await page.locator('.source-line').count() > 0, forced);
      if (!forced) assert.match(await page.locator('.editor-stats').innerText(), /Plain source/);
      // Only the prefix wraps. Count backwards from the end independently
      // of the character offset or any layout used to position the mark.
      async function atTarget(target) {
        const offset = big.indexOf(target);
        assert.equal(await source.evaluate(el => el.selectionStart), offset, target);
        const remaining = big.slice(offset).split('\n').length;
        const top = await source.evaluate((el, n) => {
          const css = getComputedStyle(el);
          const y = el.scrollHeight - el.scrollTop - parseFloat(css.paddingBottom) - n * parseFloat(css.lineHeight);
          if (y < 0 || y >= el.clientHeight) return null;
          return el.getBoundingClientRect().top + y;
        }, remaining);
        assert.notEqual(top, null, target + ' must be in the source viewport');
        return top;
      }
      await button('Outline').click();
      await filter.fill('destination');
      await filter.press('Enter');
      await atTarget('## Destination');
      assert.ok((await text()) === big);
      const mirror = page.locator('.source-mirror');
      if (!forced) assert.equal(await mirror.textContent(), '');
      await source.evaluate(el => { el.scrollTop = 0; });
      await source.press('Control+f');
      await find.fill('needle');
      const y = await atTarget('needle');
      assert.equal(await source.evaluate(el => el.value.slice(el.selectionStart, el.selectionEnd)), 'needle');
      assert.ok(await find.evaluate(el => document.activeElement === el));
      const mark = mirror.locator('mark');
      assert.equal(await mark.textContent(), 'needle');
      assert.ok(await mark.isVisible() && Math.abs((await mark.boundingBox()).y - y) < 10);
      if (forced) {
        assert.ok(await mark.evaluate(el => {
          const css = getComputedStyle(el);
          return css.color !== css.backgroundColor && css.backgroundColor !== 'rgba(0, 0, 0, 0)';
        }), 'Forced-color match needs contrasting text and a visible background');
      } else assert.equal(await page.locator('.source-line').count(), 0);
      await find.press('Escape');
      if (!forced) assert.equal(await mirror.textContent(), '');
    }
    await button('Edit only').click();
    console.log('PASS heading jumps and visible find marks in forced colors and at both plain-source limits');
    await source.fill('Quick **return**');
    assert.equal(await page.locator('.source-strong').textContent(), '**return**');
    const long = '---\ntitle: Example\n---\n# Overview\n\n```md\n## Fake\n```\n' +
      Array.from({length: 15}, (_, i) => `\n## Area ${i + 1}\n\n${'One sentence. '.repeat(25)}\n`).join('');
    await source.fill(long);
    await ready(long);
    await button('Edit only').click();
    assert.ok(await page.locator('article').isHidden());
    await source.press('Control+Backslash');
    assert.ok(await source.isHidden());
    await button('Split').click();
    assert.ok(await source.isVisible());
    assert.ok(await page.locator('article').isVisible());
    const handle = page.getByRole('separator', {name: 'Resize panes'});
    const width = async () => (await source.boundingBox()).width;
    const initial = await width();
    await handle.press('ArrowRight');
    assert.ok(await width() > initial + 20);
    await handle.dblclick();
    assert.ok(Math.abs(await width() - initial) <= 1);
    await page.setViewportSize({width: 390, height: 840});
    assert.equal(await handle.getAttribute('aria-orientation'), 'horizontal');
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await page.setViewportSize({width: 1360, height: 850});
    console.log('PASS editor-only mode, view cycling, accessible resize and mobile layout');
    const preview = page.locator('.reader-main');
    const scrollTo = (locator, fraction) => locator.evaluate((el, value) => {
      el.scrollTop = (el.scrollHeight - el.clientHeight) * value;
    }, fraction);
    const scrollRatio = locator => locator.evaluate(el => el.scrollTop / (el.scrollHeight - el.clientHeight));
    await button('Outline').click();
    assert.equal(await page.locator('.outline-results button').count(), 16);
    await filter.fill('area 12');
    assert.equal(await page.locator('.outline-results button').count(), 1);
    await filter.press('Enter');
    assert.ok((await text()) === long, 'Jumping must not edit the source');
    assert.equal(await source.evaluate(el => el.selectionStart), long.indexOf('## Area 12'));
    assert.ok(await scrollRatio(preview) > .5);
    assert.ok(await scrollRatio(source) > .5);
    await scrollTo(source, 0);
    await page.waitForFunction(() => document.querySelector('.reader-main').scrollTop === 0);
    await scrollTo(preview, .65);
    await page.waitForFunction(() => document.querySelector('#markdown-editor').scrollTop > 500);
    await button('Sync scroll').click();
    const anchor = await scrollRatio(source);
    await scrollTo(preview, 0);
    await page.waitForTimeout(100);
    assert.equal(await scrollRatio(source), anchor);
    console.log('PASS front matter and fence-aware outline, two-way scroll linking and opt-out');
    const chart = '# Survey\n\n```mermaid\nflowchart LR\n A-->B\n```\n\n';
    const foot = '\n\n[Source][url]\n\n[url]: https://example.org/one';
    await page.evaluate(() => {
      window.addEventListener('md:rendered', event => { window.rendered = event.detail.revision; });
    });
    async function chartEdit(value) {
      await source.fill(value);
      await ready(value);
      await page.waitForFunction(() => window.rendered === window.MD_CONFIG.previewRevision);
    }
    await chartEdit(chart + 'Original text' + foot);
    const graphic = page.locator('article .visual-stage svg').first();
    await graphic.waitFor();
    await page.locator('[title="Zoom in"]').first().click();
    await page.locator('article .visual-source summary').click();
    await page.evaluate(() => {
      window.oldChart = document.querySelector('article .visual-stage svg');
      window.oldHeading = document.querySelector('article h1');
      window.zoom = oldChart.style.transform;
    });
    await chartEdit(chart + 'Revised **text**' + foot);
    assert.equal(await page.locator('article strong').innerText(), 'text');
    assert.ok(await page.evaluate(() => oldChart.isConnected && oldHeading.isConnected &&
      oldChart.style.transform === zoom && document.querySelector('article .visual-source').open),
      'An unrelated paragraph edit must keep the diagram and zoom');
    await chartEdit(chart.replace('A-->B', 'A-->C') + 'Revised **text**' + foot.replace('/one', '/two'));
    assert.ok(await page.evaluate(() => !oldChart.isConnected));
    assert.match(await graphic.textContent(), /C/);
    assert.equal(await page.locator('article a:has-text("Source")').getAttribute('href'), 'https://example.org/two');
    console.log('PASS prose-only refresh preserves zoom and state, structural changes invalidate the preview');
    const draft = '# Keep mine\n\n</pre><button>Unexpected</button>';
    const newer = '# On disk\n\nAn independent update';
    await source.fill(draft);
    fs.writeFileSync(file, newer);
    const failed = page.waitForResponse(r => r.request().method() === 'PUT');
    await button('Save').click();
    assert.equal((await failed).status(), 409);
    await button('Compare').click();
    const dialog = page.getByRole('dialog', {name: 'Compare versions'});
    assert.equal(await dialog.locator('pre').first().textContent(), draft);
    assert.equal(await dialog.locator('pre').last().textContent(), newer);
    assert.equal(await button('Unexpected').count(), 0);
    await button('Keep editing').click();
    const download = page.waitForEvent('download');
    await button('Download draft').click();
    const recovery = await download;
    assert.match(recovery.suggestedFilename(), /\.draft\.md$/);
    assert.equal(fs.readFileSync(await recovery.path(), 'utf8'), draft);
    assert.equal(disk(), newer);
    assert.equal(await text(), draft);
    console.log('PASS conflict retains both versions and downloads the exact draft');
    assert.deepEqual(errors, []);
  } finally {
    server.kill('SIGINT');
    await browser?.close();
  }
}
exercise(true).then(() => exercise(false)).catch(error => {
  console.error(error.message.replace(/http:\/\/127\.0\.0\.1:\d+\/\S+/g, '[local session]').slice(0, 1500));
  process.exitCode = 1;
}).finally(() => {
  fs.rmSync(dir, {recursive: true, force: true});
});
