"""Developer checks for the one-file launcher. Export integration uses local Chrome."""
from pathlib import Path
from types import SimpleNamespace
from contextlib import redirect_stderr
import io
import runpy
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


BIN = Path(__file__).with_name('markdown')
app = runpy.run_path(str(BIN))


class Features(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.file = self.dir / 'Study #1.md'
        self.file.write_text('# Field notes\n\n**Some** test.\n', encoding='utf-8')

    def cli(self, *args, data='', code=0):
        res = subprocess.run([sys.executable, str(BIN), *map(str, args)], text=True, input=data,
                             capture_output=True, cwd=self.dir, timeout=70)
        self.assertEqual(res.returncode, code, res.stderr[:750])
        return res.stdout if not code else res.stderr

    def test_search_scope_and_order(self):
        (self.dir / 'nested').mkdir()
        (self.dir / 'nested' / 'Guide #2.md').write_text('One\n\n## Teal trees\n')
        (self.dir / 'Teal.md').write_text('New note')
        (self.dir / 'README.markdown').write_text('ordinary teal fish')
        for hidden in ('.private.md', 'teal.txt'):
            (self.dir / hidden).write_text('# Teal')
        for folder in ('node_modules', '.git'):
            (self.dir / folder).mkdir()
            (self.dir / folder / 'secret.md').write_text('# Teal')
        with tempfile.TemporaryDirectory() as outside:
            other = Path(outside) / 'other.md'
            other.write_text('# Teal')
            (self.dir / 'linked.md').symlink_to(other)
            (self.dir / 'link').symlink_to(other.parent)
            results = self.cli('--search', 'TEAL', self.dir).splitlines()
        self.assertEqual(len(results), 3, results)
        self.assertIn('nested/Guide #2.md:3:', results[0])
        self.assertIn('Teal.md', results[1])
        self.assertIn('README.markdown:1:', results[2])
        self.assertEqual(self.cli('--search', 'unlikely', self.dir), '')
        self.assertIn('directory', self.cli('--search', 'teal', self.file, code=1))

    def test_search_snippet_casefold_expansion(self):
        for prefix, query in [('ß' * 100, 'target'), ('ß' * 100, 'starget'), ('ﬃ' * 80, 'TARGET')]:
            with self.subTest(query=query):
                self.file.write_text(prefix + 'Target follows\n')
                hits, incomplete = app['find_documents'](self.dir, 'utf-8', query)
                self.assertFalse(incomplete)
                self.assertEqual(len(hits), 1)
                self.assertEqual(hits[0]['snippet'], prefix[-(56 if query == 'starget' else 55):] + 'Target follows')

    def test_search_swaps_before_read(self):
        original = app['open_regular']
        for change in ('root', 'directory', 'link', 'file'):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp) / 'chosen'
                nested = root / 'sub'
                nested.mkdir(parents=True)
                note = nested / 'test.md'
                note.write_text('# Inside\n')
                outside = Path(tmp) / 'outside'
                outside.mkdir()
                other = outside / note.name
                other.write_text('# Secret\n')

                def swap(*args, **kwargs):
                    if change == 'root':
                        root.rename(Path(tmp) / 'moved')
                        (outside / 'sub').mkdir()
                        other.rename(outside / 'sub' / note.name)
                        root.symlink_to(outside)
                    elif change == 'directory':
                        nested.rename(Path(tmp) / 'moved')
                        nested.symlink_to(outside)
                    elif change == 'link':
                        note.unlink()
                        note.symlink_to(other)
                    else:
                        other.replace(note)
                    return original(*args, **kwargs)

                with patch.dict(original.__globals__, open_regular=swap):
                    if change == 'root':
                        with self.assertRaises(FileNotFoundError):
                            app['find_documents'](root, 'utf-8', 'secret')
                    else:
                        hits, incomplete = app['find_documents'](root, 'utf-8', 'secret')
                        self.assertFalse(hits)
                        if change != 'directory':
                            self.assertTrue(incomplete)

    def test_search_unreadable_directory(self):
        blocked = self.dir / 'blocked'
        blocked.mkdir()
        blocked.chmod(0)
        self.addCleanup(blocked.chmod, 0o700)
        if os.access(blocked, os.R_OK):
            self.skipTest('privileged user can still read the directory')
        hits, incomplete = app['find_documents'](self.dir, 'utf-8')
        self.assertEqual([hit['path'] for hit in hits], [self.file.name])
        self.assertTrue(incomplete)

    def test_browse_swapped_read_target(self):
        store = app['DocumentStore'](self.dir, 'utf-8', self.file, browse=True)
        replacement = self.dir / 'other.md'
        replacement.write_text('Other document')
        original = app['open_regular']

        def swap(*args, **kwargs):
            replacement.replace(self.file)
            return original(*args, **kwargs)

        with patch.dict(original.__globals__, open_regular=swap), self.assertRaises(FileNotFoundError):
            store.read(store.initial)
        self.assertEqual(store.read(store.initial)['text'], 'Other document')

    @unittest.skipUnless(app['edit_supported'](), 'requires safe editing')
    def test_browse_does_not_relax_save_path_checks(self):
        folder = self.dir / 'notes'
        (folder / 'nested').mkdir(parents=True)
        note = self.file.rename(folder / 'nested' / self.file.name)
        store = app['DocumentStore'](self.dir, 'utf-8', note, browse=True)
        record = store.read(store.initial)
        moved = folder.rename(self.dir / 'moved')
        folder.symlink_to(moved)
        with self.assertRaises(OSError):
            store.read(store.initial)
        with self.assertRaises(OSError):
            store.save('unwanted', record['revision'])
        self.assertEqual(note.read_text(), record['text'])

    def test_workspace_is_opt_in(self):
        store = app['DocumentStore'](self.dir, 'utf-8', self.file)
        ns = app['argument_parser']().parse_args(['-ui', str(self.file)])
        with app['MarkdownServer'](0, app['Bundle'](), store, ns) as server:
            self.assertFalse(server.browse)
            self.assertNotIn(b'/api/files', app['page_html'](server, store.initial))
        with patch.dict(app['main'].__globals__, run_ui=lambda b,s,a: (s.initial, a.browse, a.edit, a.offline)):
            self.assertEqual(app['main'](['-ui', str(self.dir)]), (self.file.name, True, False, True))
        self.assertIn('one local file', self.cli('--split', self.dir, code=1))

    def test_terminal_tools(self):
        text = '---\ntitle: Note\n---\n# Title\n\nA **blue** day.\n\n## The [lake](#title)\n\n' \
               '```md\n# fake\n[bad](missing.md)\n```\n\n- [x] One\n- [ ] Two\n'
        self.file.write_text(text)
        stats = self.cli('--stats', self.file)
        for term in ('Words:', 'Reading time:', 'Headings: 2', 'Code blocks: 1', 'Tasks: 1/2'):
            self.assertIn(term, stats)
        toc = self.cli('--toc', '-', data=text)
        self.assertEqual(toc.splitlines(), ['4: Title', '  8: The lake'])
        self.assertEqual(self.cli('--toc', '--depth', 1, self.file).strip(), '4: Title')
        self.assertEqual(self.cli('--lint', self.file), '')
        self.assertEqual(self.file.read_text(), text)

    def test_local_checks(self):
        (self.dir / 'Some note.md').write_text('# Third\n')
        text = ('# One\n\n## One\n[good](#one-1) [absent](#nope) [ok](Some%20note.md#third)\n\n'
                '![ ](image.png)\n\n[link](none.md)\n\n[site](https://example.com/)\n\n'
                '```\n[ignore](never.md)\n```\n\n[other](Some%20note.md#wrong)\n')
        self.file.write_text(text)
        warnings = self.cli('--lint', self.file, code=1)
        for term in (':3: repeated heading', 'missing anchor #nope', 'missing image', 'missing alt text',
                     'missing link', 'missing anchor #wrong'):
            self.assertIn(term, warnings)
        for term in ('never.md', 'https://', '#third', '#one-1'):
            self.assertNotIn(term, warnings)
        self.assertEqual(self.file.read_text(), text)

    @unittest.skipUnless(hasattr(os, 'fwalk'), 'requires directory descriptors')
    def test_lint_pins_link_directory_before_read(self):
        original = app['open_regular']
        for stdin in (False, True):
            with self.subTest(stdin=stdin), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp) / 'notes'
                folder = root / 'child'
                folder.mkdir(parents=True)
                (folder / 'target.md').write_text('# Inside\n')
                outside = Path(tmp) / 'outside'
                outside.mkdir()
                (outside / 'target.md').write_text('# Outside\n')
                text = '[local](child/target.md#inside) [other](child/target.md#outside)\n'
                source = root / 'source.md'
                source.write_text(text)

                def swap(path, **kwargs):
                    if Path(path).name == 'target.md':
                        folder.rename(root / 'moved')
                        folder.symlink_to(outside)
                    return original(path, **kwargs)

                with (patch.dict(original.__globals__, open_regular=swap),
                      patch.object(Path, 'cwd', return_value=root), patch.object(sys, 'stdin', io.StringIO(text)),
                      redirect_stderr(io.StringIO()) as warnings):
                    result = app['main'](['--lint', '-' if stdin else str(source)])
                self.assertTrue(folder.is_symlink())
                self.assertEqual(result, 1)
                self.assertEqual(len(warnings.getvalue().splitlines()), 1, warnings.getvalue())
                self.assertIn('missing link: child/target.md#outside', warnings.getvalue())

    def test_duplicate_heading_suffixes(self):
        # Count probes rather than depending on a machine-specific time limit.
        class Anchors(set):
            probes = 0

            def __contains__(self, key):
                self.probes += 1
                return super().__contains__(key)

        titles = ['A', 'A-1', 'A', 'A-2', 'A-4'] + ['A'] * 100
        tokens = []
        for i, title in enumerate(titles):
            tokens.append(SimpleNamespace(type='heading_open', map=[i], tag='h1'))
            child = SimpleNamespace(type='text', content=title)
            tokens.append(SimpleNamespace(type='inline', children=[child]))
        parser = SimpleNamespace(parse=lambda text: tokens)
        with patch.dict(app['parsed_document'].__globals__, set=Anchors):
            _, _, anchors = app['parsed_document'](parser, '')
        self.assertEqual(anchors, {'a', 'a-2-1'} | {f'a-{n}' for n in range(1, 104)})
        self.assertLess(anchors.probes, 3 * len(titles))

    def test_lint_empty_image(self):
        warnings = self.cli('--lint', '-', data='[here]()\n\n![Logo]()\n', code=1)
        self.assertIn(':3: missing image', warnings)
        self.assertNotIn('missing link', warnings)
        self.assertNotIn('missing alt text', warnings)

    def test_diff(self):
        diff = self.cli('--diff', self.file, '-', data='# Another\n')
        self.assertIn('-# Field notes', diff)
        self.assertIn('+# Another', diff)
        self.assertEqual(self.cli('--diff', self.file, self.file), '')

    def test_feature_help(self):
        help_text = app['argument_parser']().format_help()
        for term in ['markdown -ui docs/', 'markdown --export pdf', 'markdown --export html',
                     'markdown --search', 'Markdown files', 'Chrome or Chromium', 'image', 'never overwritten']:
            self.assertIn(term, help_text)

    def test_pinned_task_hook(self):
        bundle = app['Bundle']()
        self.assertIsNone(bundle.archive.testzip())
        raw = bundle.archive.read('web/app.js')
        marker = b'function slo(t,e){var r=new e("html_inline","",0),i=X9t?'
        self.assertEqual(raw.count(marker), 1)
        with patch.object(bundle.archive, 'read', return_value=raw.replace(marker, b'')):
            with self.assertRaises(ValueError):
                bundle.read('web/app.js')

    def test_unavailable_chrome(self):
        with patch.object(shutil, 'which', return_value=None), self.assertRaisesRegex(ValueError, 'Chrome'):
            with app['chrome_session'](str(self.dir)):
                self.fail('unexpected browser')
        self.assertEqual(set(self.dir.iterdir()), {self.file})

    def test_stats_excludes_checkmarks(self):
        self.assertIn('Words: 2\n', self.cli('--stats', '-', data='- [x] Tea\n- [ ] Milk'))

    def test_browser_startup_failure_and_cleanup(self):
        if not hasattr(os, 'posix_spawn') or not shutil.which('false'):
            self.skipTest('POSIX only')
        dest = self.dir / 'out.html'
        with patch.object(shutil, 'which', return_value=shutil.which('false')), self.assertRaisesRegex(ValueError, 'Chrome'):
            app['main']([str(self.file), '-o', str(dest)])
        self.assertEqual(set(self.dir.iterdir()), {self.file})

    @unittest.skipUnless(shutil.which('google-chrome') or shutil.which('chromium'), 'requires Chrome')
    def test_export_pins_parent_through_render(self):
        parent = self.dir / 'chosen'
        parent.mkdir(mode=0o700)
        dest = parent / 'report.html'
        original, chrome = os.open, app['chrome_session']
        pinned = []

        def track(path, flags, *args, **kwargs):
            fd = original(path, flags, *args, **kwargs)
            if path == parent:
                pinned.append(fd)
            return fd

        def recreate(profile):
            # Holding the original fd keeps its inode out of the free list.
            self.assertTrue(pinned, 'parent not pinned before rendering')
            self.assertTrue(os.path.samestat(os.fstat(pinned[0]), parent.stat()))
            parent.rmdir()
            parent.mkdir(mode=0o700)
            self.assertFalse(os.path.samestat(os.fstat(pinned[0]), parent.stat()))
            return chrome(profile)

        with (patch('os.open', side_effect=track),
              patch.dict(app['export_document'].__globals__, chrome_session=recreate),
              self.assertRaisesRegex(ValueError, 'output directory changed')):
            app['main']([str(self.file), '-o', str(dest)])
        self.assertEqual(list(parent.iterdir()), [])
        with self.assertRaises(OSError):
            os.fstat(pinned[0])

    @unittest.skipUnless(hasattr(os, 'O_DIRECTORY'), 'POSIX directory descriptors required')
    def test_export_restrictive_umask_cleanup(self):
        mask = os.umask(0o777)
        try:
            with self.assertRaises(PermissionError):
                app['publish_export'](self.dir / 'report.html', b'new')
        finally:
            os.umask(mask)
        self.assertEqual(set(self.dir.iterdir()), {self.file})

    @unittest.skipUnless(hasattr(os, 'O_DIRECTORY'), 'POSIX directory descriptors required')
    def test_export_staging_swap(self):
        dest = self.dir / 'report.html'
        moved = self.dir / 'moved'
        original = os.link
        replacements = []

        def swap(*args, **kwargs):
            # A writer in the shared parent can rename even a private directory,
            # but cannot change entries inside it or access an unnamed file.
            for entry in set(self.dir.iterdir()) - {self.file}:
                entry.rename(moved)
                if moved.is_dir():
                    self.assertEqual(moved.stat().st_mode & 0o777, 0o700)
                    entry.mkdir()
                    replacement = entry / args[0]
                else:
                    replacement = entry
                replacement.write_bytes(b'unrelated')
                replacements.append(replacement)
            return original(*args, **kwargs)

        with patch('os.link', side_effect=swap):
            app['publish_export'](dest, b'new')
        self.assertEqual(dest.read_bytes(), b'new')
        for entry in replacements:
            self.assertEqual(entry.read_bytes(), b'unrelated')
        if moved.exists():
            self.assertEqual(list(moved.iterdir()), [])

    @unittest.skipUnless(hasattr(os, 'O_TMPFILE') and os.path.isdir('/proc/self/fd'), 'anonymous files required')
    def test_export_shared_directory_cleanup_swap(self):
        shared = self.dir / 'shared'
        shared.mkdir()
        shared.chmod(0o777)
        dest = shared / 'export.html'
        original = os.rmdir
        replacements = []

        def swap(name, **kwargs):
            # In a non-sticky shared directory even a final stat cannot protect
            # a subsequent rmdir against a rename by another directory writer.
            path = shared / name
            path.rename(self.dir / 'moved')
            path.mkdir()
            replacements.append(path)
            return original(name, **kwargs)

        with patch('os.rmdir', side_effect=swap):
            app['publish_export'](dest, b'new')
        with self.assertRaises(FileExistsError):
            app['publish_export'](dest, b'clobber')
        self.assertEqual(dest.read_bytes(), b'new')
        for replacement in replacements:
            self.assertTrue(replacement.is_dir())

    @unittest.skipUnless(hasattr(os, 'O_DIRECTORY'), 'POSIX directory descriptors required')
    def test_export_insecure_staging(self):
        original = os.open

        def change_mode(path, flags, *args, **kwargs):
            if flags & os.O_DIRECTORY and kwargs.get('dir_fd') is not None:
                os.chmod(path, 0o777, dir_fd=kwargs['dir_fd'])
            return original(path, flags, *args, **kwargs)

        with patch('os.open', side_effect=change_mode), self.assertRaises(PermissionError):
            app['publish_export'](self.dir / 'report.html', b'new')
        self.assertEqual(set(self.dir.iterdir()), {self.file})

    @unittest.skipUnless(hasattr(os, 'O_DIRECTORY'), 'POSIX directory descriptors required')
    def test_export_directory_swap(self):
        parent = self.dir / 'chosen'
        moved = self.dir / 'moved'
        parent.mkdir()
        original = os.link

        def swap(*args, **kwargs):
            parent.rename(moved)
            parent.mkdir()
            (parent / 'report.html').write_bytes(b'unrelated')
            return original(*args, **kwargs)

        with patch('os.link', side_effect=swap):
            app['publish_export'](parent / 'report.html', b'new')
        self.assertEqual((parent / 'report.html').read_bytes(), b'unrelated')
        self.assertEqual((moved / 'report.html').read_bytes(), b'new')
        self.assertEqual(len(list(moved.iterdir())), 1)

    def test_export_guards(self):
        dest = self.file.with_suffix('.html')
        dest.write_text('draft')
        for args in [('--export', 'html', self.file), ('-o', dest, self.file),
                     ('--export', 'html', '-o', self.file, self.file), ('--export', 'pdf', '-'),
                     ('--export', 'html', self.file, self.file), ('-ui', '--export', 'html', self.file),
                     ('--export', 'pdf', '-o', dest, self.file), ('-o', 'wrong.txt', self.file)]:
            with self.subTest(args=args):
                res = subprocess.run([sys.executable, str(BIN), *map(str, args)], text=True,
                                     input='draft', capture_output=True, cwd=self.dir, timeout=8)
                self.assertIn(res.returncode, (1, 2))
                self.assertNotIn('Traceback', res.stderr)
        self.assertEqual(dest.read_text(), 'draft')
        self.assertTrue(self.file.read_text().startswith('# Field notes'))
        self.assertFalse((self.dir / 'wrong.txt').exists())
        self.assertIn('exist', self.cli('--export', 'html', self.file, code=1))

    def test_export_does_not_replace(self):
        dest = self.dir / 'export.html'
        dest.symlink_to(self.file)
        with self.assertRaises(FileExistsError):
            app['publish_export'](dest, b'new')
        dest.unlink()
        with patch('os.link', side_effect=OSError('disk full')), self.assertRaises(OSError):
            app['publish_export'](dest, b'content')
        self.assertEqual(set(self.dir.iterdir()), {self.file})
        app['publish_export'](dest, b'hello')
        self.assertEqual(dest.read_bytes(), b'hello')
        with self.assertRaises(FileExistsError):
            app['publish_export'](dest, b'changed')
        self.assertEqual(dest.read_bytes(), b'hello')

    @unittest.skipUnless(shutil.which('google-chrome') or shutil.which('chromium'), 'requires Chrome')
    def test_standalone_exports(self):
        (self.dir / 'A #.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20">'
                                          '<circle cx="10" cy="10" r="9" fill="teal"/></svg>')
        source = self.file.read_text() + r"""
![local](A%20%23.svg)

## Math and charts

$e^{i\pi}+1=0$

```mermaid
flowchart LR
 Start --> Finish
```

[Internal](#field-notes) [External](https://example.org/) [Other](/two.md)

<script>throw Error("not executable")</script>

![missing](not-found.png) ![outside](https://example.invalid/remote.png)
"""
        self.file.write_text(source)
        self.cli('--export', 'html', self.file)
        html = self.file.with_suffix('.html').read_text()
        for marker in ['<h1', '<strong>Some</strong>', 'data:image/', '<mjx-container',
                       'Finish', '<svg', 'Content-Security-Policy', 'href="#field-notes"',
                       'href="https://example.org/"', 'missing', 'outside']:
            self.assertTrue(marker in html, 'missing ' + marker)
        for marker in ['127.0.0.1', 'localhost:', 'file://', '<script', '<base ', '<button',
                       '<textarea', 'example.invalid', '/api/document', 'MD_CONFIG', 'src="http']:
            self.assertFalse(marker in html, marker)
        self.cli('-o', 'print.pdf', self.file)
        pdf = self.dir / 'print.pdf'
        data = pdf.read_bytes()
        self.assertTrue(data.startswith(b'%PDF-') and b'%%EOF' in data[-1024:])
        self.assertFalse(b'127.0.0.1' in data)
        if shutil.which('pdftotext'):
            text = subprocess.check_output(['pdftotext', str(pdf), '-'], text=True)
            self.assertIn('Field notes', text)
            self.assertIn('Math and charts', text)
        self.assertEqual(source, self.file.read_text())
        self.cli('--export', 'html', '-o', 'pipe.html', '-', data='# Piped')
        self.assertIn('Piped', (self.dir / 'pipe.html').read_text())
