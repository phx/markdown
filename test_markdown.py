"""Run with python3 -B -m unittest. No installed packages required."""
from concurrent.futures import ThreadPoolExecutor
import contextlib
from http.client import HTTPConnection
import io
import json
import multiprocessing
import os
from pathlib import Path
import runpy
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import quote, urlencode


app = runpy.run_path(str(Path(__file__).with_name('markdown')))
bundle = app['Bundle']()


def save_at_replace(path, revision, ready, resume):
    """Pause an independent writer after its final stat, just before rename."""
    store = app['DocumentStore'](path.parent, 'utf-8', path)
    replace = os.replace

    def paused_replace(*args, **kwargs):
        ready.set()
        if not resume.wait(10):
            raise TimeoutError('second writer did not start')
        replace(*args, **kwargs)

    with patch.object(os, 'replace', paused_replace):
        store.save('first', revision)


class LauncherTests(unittest.TestCase):
    def test_command_name(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), self.assertRaises(SystemExit) as result:
            app['main'](['--version'])
        self.assertEqual(result.exception.code, 0)
        self.assertEqual(output.getvalue().strip(), 'markdown ' + app['VERSION'])
        self.assertTrue(app['argument_parser']().format_help().startswith('usage: markdown '))
        self.assertIn('markdown -ui README.md', bundle.text('demo.md'))
        for text in (app['__doc__'], app['argument_parser']().format_help(), bundle.text('demo.md')):
            self.assertNotRegex(text, r'(?<![.\w])md\b')
        self.assertTrue(bundle.text('LICENSES.txt').startswith('markdown '))
        self.assertNotIn(r'\u2014 md`', bundle.text('web/app.js'))

    def test_pinned_reader_hooks(self):
        raw = bundle.archive.read('web/app.js')
        for marker in (b'revision:"embedded"', b'"Reading view"', br'\u2014 md`', b'md<span>_</span>',
                       b'var Tyi=WYe.renderer.rules.fence;', b'let h=Byi(t);l=h.metadata+',
                       b'xyi(),XDt.reset();', b'Qc.article.innerHTML=Kh.sanitize(l,Ayi)'):
            changed = raw.replace(marker, b'', 1)
            with self.subTest(marker=marker), patch.object(bundle.archive, 'read', return_value=changed):
                with self.assertRaises(ValueError):
                    bundle.read('web/app.js')

    def test_cli_render_stdin_and_error_prefix(self):
        cmd = [sys.executable, str(Path(__file__).with_name('markdown')), '--plain']
        output = subprocess.run(cmd, input='# Sample\n\n**text**', text=True,
                                capture_output=True, check=True)
        self.assertIn('Sample', output.stdout)
        self.assertIn('text', output.stdout)
        self.assertNotIn('**', output.stdout)
        with tempfile.TemporaryDirectory() as temp:
            bad = subprocess.run(cmd + [str(Path(temp) / 'absent.md')], capture_output=True, text=True)
            self.assertEqual(bad.returncode, 1)
            self.assertTrue(bad.stderr.startswith('markdown: '))

    def test_editor_help(self):
        help_text = app['argument_parser']().format_help()
        for item in ('--no-autosave', 'Ctrl+H', 'Ctrl+B', 'Sync scroll', '300,000', '8,000'):
            self.assertIn(item, help_text)

    def test_manual_saving_requires_edit(self):
        for args in (['--no-autosave'], ['-ui', '--no-autosave', __file__]):
            with self.subTest(args=args), contextlib.redirect_stderr(io.StringIO()) as err:
                with self.assertRaises(SystemExit) as result:
                    app['main'](args)
                self.assertEqual(result.exception.code, 2)
                self.assertIn('--no-autosave requires --edit', err.getvalue())

    def test_edit_needs_a_file(self):
        for args in (['-ui', '--edit', '-'], ['--edit', '--demo'], ['--split']):
            with self.subTest(args=args), contextlib.redirect_stderr(io.StringIO()) as err:
                with self.assertRaises(SystemExit) as result:
                    app['main'](args)
                self.assertEqual(result.exception.code, 2)
                self.assertIn('requires one local file', err.getvalue())

    def test_unsupported_platform_allows_only_reader(self):
        with (patch.object(sys, 'platform', 'darwin'), contextlib.redirect_stderr(io.StringIO()),
              patch.dict(app['main'].__globals__, run_ui=lambda *args: 0)):
            self.assertEqual(app['main'](['-ui', __file__]), 0)
            with self.assertRaises(SystemExit) as result:
                app['main'](['--edit', __file__])
            self.assertEqual(result.exception.code, 2)


@unittest.skipUnless(sys.platform == 'linux', 'editing requires Linux file protections')
class ServerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.file = self.root / 'my #note.md'
        self.file.write_bytes(b'# Initial\n')
        self.file.chmod(0o640)
        self.store = app['DocumentStore'](self.root, 'utf-8-sig', self.file)
        args = app['argument_parser']().parse_args(['--edit', str(self.file)])
        self.server = app['MarkdownServer'](0, bundle, self.store, args)
        self.addCleanup(self.server.server_close)
        thread = threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.server.stopping.set)
        self.origin = 'http://127.0.0.1:%d' % self.server.server_port
        self.api = self.server.prefix + '/api/document?'
        self.url = self.api + urlencode({'path': self.file.name})
        self.rev = self.document()['revision']

    def request(self, method, url, body=None, **headers):
        with contextlib.closing(HTTPConnection(*self.server.server_address, timeout=3)) as client:
            client.request(method, url, body=body, headers=headers)
            response = client.getresponse()
            return response.status, response.read()

    def document(self):
        status, body = self.request('GET', self.url)
        self.assertEqual(status, 200)
        return json.loads(body)

    def put(self, text=b'new', url=None, **headers):
        options = {'Origin': self.origin, 'Content-Type': 'text/plain;charset=UTF-8',
                   'If-Match': '"' + self.rev + '"'}
        return self.request('PUT', url or self.url, text, **(options | headers))

    def test_save(self):
        data = '# New 🌿\n\n**bold**'.encode()
        status, body = self.put(data)
        self.assertEqual(status, 200)
        self.assertEqual(self.file.read_bytes(), data)
        self.assertEqual(json.loads(body)['revision'], self.document()['revision'])
        self.assertNotEqual(self.rev, self.document()['revision'])
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o640)

    def test_save_preserves_group(self):
        gid = next((gid for gid in os.getgroups() if gid != self.file.stat().st_gid), None)
        if gid is None:
            self.skipTest('requires a supplementary group')
        os.chown(self.file, -1, gid)
        # Never expose the contents to a different group, even briefly.
        with self.subTest('wrong group'), patch.object(os, 'fchown'), patch.object(os, 'fchmod') as chmod:
            self.assertEqual(self.put()[0], 403)
            chmod.assert_not_called()
            self.assertEqual(self.file.read_bytes(), b'# Initial\n')
        self.assertEqual(self.put()[0], 200)
        info = self.file.stat()
        self.assertEqual((info.st_uid, info.st_gid, info.st_mode & 0o7777), (os.geteuid(), gid, 0o640))

    def test_refuse_unowned_file_or_unverifiable_permissions(self):
        for guard in (patch.object(os, 'geteuid', return_value=self.file.stat().st_uid + 1),
                      patch.object(os, 'listxattr', side_effect=OSError('unsupported')),
                      patch.object(os, 'fchmod')):
            with self.subTest(guard=guard.attribute), guard:
                self.assertEqual(self.put()[0], 403)
                self.assertEqual(self.file.read_bytes(), b'# Initial\n')
                self.assertEqual(list(self.root.iterdir()), [self.file])

    def test_access_acl_and_inherited_default_acl(self):
        # Linux POSIX ACL v2: owner rw, named user r, group none, mask r, other none.
        entries = [(1, 6, -1), (2, 4, 65534), (4, 0, -1), (16, 4, -1), (32, 0, -1)]
        acl = struct.pack('<I', 2) + b''.join(struct.pack('<HHi', *entry) for entry in entries)
        access = 'system.posix_acl_access'
        try:
            os.setxattr(self.file, access, acl)
        except OSError as exc:
            self.skipTest(f'cannot create a POSIX ACL: {exc}')
        with self.subTest('original ACL'):
            self.assertEqual(self.put()[0], 200)
            self.assertIn(access, os.listxattr(self.file))
            self.assertEqual(os.getxattr(self.file, access), acl)
        with self.subTest('inherited ACL'):
            os.removexattr(self.file, access)
            os.setxattr(self.root, 'system.posix_acl_default', acl)
            self.rev = self.document()['revision']
            with patch.object(os, 'removexattr'), patch.object(os, 'fchmod') as chmod:
                self.assertEqual(self.put(b'again')[0], 403)
                chmod.assert_not_called()
                self.assertEqual(self.file.read_bytes(), b'new')
            self.assertEqual(self.put(b'again')[0], 200)
            self.assertNotIn(access, os.listxattr(self.file))
            self.assertEqual(self.file.stat().st_mode & 0o777, 0o640)

    def test_refuse_mismatched_or_unreadable_security_labels(self):
        private = {'security.selinux': b'private'}
        for original, sibling in ((private, {'security.selinux': b'default'}), (private, {}),
                                  ({}, {'security.SMACK64': b'extra'}),
                                  (private, {'security.selinux': None}),
                                  ({'security.selinux': None}, private)):
            self.file.write_bytes(b'# Initial\n')
            source = self.file.stat()

            def labels(fd):
                return original if os.path.samestat(os.fstat(fd), source) else sibling

            def read_label(fd, name):
                value = labels(fd)[name]
                if value is None:
                    raise OSError('cannot read label')
                return value

            with (self.subTest(original=original, sibling=sibling),
                  patch.object(os, 'listxattr', lambda fd: list(labels(fd))),
                  patch.object(os, 'getxattr', read_label),
                  patch.object(os, 'fchmod', wraps=os.fchmod) as chmod):
                self.assertEqual(self.put()[0], 403)
                chmod.assert_not_called()
                self.assertTrue(os.path.samestat(self.file.stat(), source))
                self.assertEqual(self.file.read_bytes(), b'# Initial\n')
                self.assertEqual(list(self.root.iterdir()), [self.file])

    def test_source_relabelled_during_write(self):
        source = self.file.stat()
        original = iter((b'private', b'changed'))

        def label(fd, name):
            return next(original) if os.path.samestat(source, os.fstat(fd)) else b'private'

        with (patch.object(os, 'listxattr', return_value=['security.selinux']),
              patch.object(os, 'getxattr', label), patch.object(os, 'fchmod', wraps=os.fchmod) as chmod):
            self.assertEqual(self.put()[0], 403)
            chmod.assert_not_called()
            self.assertEqual(self.file.read_bytes(), b'# Initial\n')

    def test_recheck_security_labels_after_chmod(self):
        source = self.file.stat()

        def label(fd, name):
            info = os.fstat(fd)
            if not os.path.samestat(source, info) and info.st_mode & 0o040:
                return b'changed'
            return b'private'

        with patch.object(os, 'listxattr', return_value=['security.selinux']):
            with patch.object(os, 'getxattr', label):
                self.assertEqual(self.put()[0], 403)
                self.assertEqual(self.file.read_bytes(), b'# Initial\n')
                self.assertEqual(list(self.root.iterdir()), [self.file])
            with patch.object(os, 'getxattr', return_value=b'private'):
                self.assertEqual(self.put()[0], 200)

    def test_only_initial_page_offers_editor(self):
        prefix = self.server.prefix + '/files/'
        url = prefix + quote(self.file.name)
        self.assertIn(b'editor.js', self.request('GET', url)[1])
        (self.root / 'linked.md').write_bytes(b'other file')
        self.assertNotIn(b'editor.js', self.request('GET', prefix + 'linked.md')[1])
        self.server.edit = False
        self.assertNotIn(b'editor.js', self.request('GET', url)[1])

    def test_read_only_and_wrong_target(self):
        self.server.edit = False
        self.assertEqual(self.put()[0], 403)
        self.server.edit = True
        other = self.root / 'other.md'
        other.write_bytes(b'untouched')
        for path in ('other.md', '../other.md', self.file.name + '/..', ''):
            with self.subTest(path=path):
                self.assertEqual(self.put(url=self.api + urlencode({'path': path}))[0], 403)
        self.assertEqual(self.put(url=self.url + '&path=other.md')[0], 403)
        self.assertEqual(other.read_bytes(), b'untouched')
        self.assertEqual(self.file.read_bytes(), b'# Initial\n')

    def test_write_guards(self):
        for headers, status in [({'Host': 'not-local.invalid'}, 403),
                                ({'Origin': 'https://example.org'}, 403),
                                ({'Origin': ''}, 403),
                                ({'Sec-Fetch-Site': 'cross-site'}, 403),
                                ({'Content-Length': str(app['MAX_DOCUMENT_BYTES'] + 1)}, 413),
                                ({'Content-Type': 'application/json'}, 415),
                                ({'If-Match': ''}, 428)]:
            with self.subTest(headers=headers):
                self.assertEqual(self.put(**headers)[0], status)
        self.assertEqual(self.put(url='/wrong/api/document')[0], 404)
        self.assertEqual(self.put(b'\xff')[0], 400)
        self.assertEqual(self.file.read_bytes(), b'# Initial\n')

    def test_disk_change_including_line_endings_conflicts(self):
        for external in (b'# Newer\n', b'# Initial\r\n'):
            self.file.write_bytes(external)
            self.assertEqual(self.put()[0], 409)
            self.assertEqual(self.file.read_bytes(), external)

    def test_one_winner_for_same_revision(self):
        with ThreadPoolExecutor(2) as pool:
            codes = [response[0] for response in pool.map(self.put, (b'a', b'b'))]
        self.assertEqual(sorted(codes), [200, 409])
        self.assertIn(self.file.read_bytes(), (b'a', b'b'))

    def test_independent_processes_cannot_both_save(self):
        import fcntl
        ctx = multiprocessing.get_context('spawn')
        ready, resume = ctx.Event(), ctx.Event()
        writer = ctx.Process(target=save_at_replace, args=(self.file, self.rev, ready, resume))
        flock = fcntl.flock

        def competing_lock(*args):
            resume.set()
            return flock(*args)

        writer.start()
        try:
            self.assertTrue(ready.wait(10))
            with patch.object(fcntl, 'flock', competing_lock):
                status, _ = self.put(b'second')
        finally:
            resume.set()
            writer.join(10)
            if writer.is_alive():
                writer.kill()
                writer.join()
        self.assertEqual(writer.exitcode, 0)
        self.assertEqual(status, 409)
        self.assertEqual(self.file.read_bytes(), b'first')
        self.assertEqual(list(self.root.iterdir()), [self.file])

    def test_lock_unavailable_refuses_save(self):
        with patch('fcntl.flock', side_effect=OSError('locking unavailable')):
            self.assertEqual(self.put()[0], 403)
        self.assertEqual(self.file.read_bytes(), b'# Initial\n')

    def test_busy_directory_lock_times_out_and_allows_retry(self):
        import fcntl
        parent = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(parent, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with patch.object(fcntl, 'flock', wraps=fcntl.flock) as attempt:
                try:
                    status, reason = self.put()
                except TimeoutError:
                    self.fail('save hung waiting for the directory lock')
                self.assertEqual(status, 423)
                self.assertIn(b'locked', reason.lower())
                self.assertGreater(attempt.call_count, 1)
                self.assertEqual(self.file.read_bytes(), b'# Initial\n')
        finally:
            os.close(parent)
        self.assertEqual(self.put()[0], 200)

    def test_preserve_encoding_bom_and_newlines(self):
        for encoding in ('utf-8-sig', 'utf-16', 'cp1252'):
            for newline in ('\r', '\r\n', '\n'):
                with self.subTest(encoding=encoding, newline=newline):
                    self.file.write_bytes(('Before' + newline).encode(encoding))
                    self.store.encoding = encoding
                    self.rev = self.document()['revision']
                    self.assertEqual(self.put('Café\n'.encode())[0], 200)
                    self.assertEqual(self.file.read_bytes(), ('Café' + newline).encode(encoding))

    def test_reject_lossy_draft(self):
        # Shift JIS encodes the yen sign as a byte that decodes as backslash.
        self.store.encoding = 'shift_jis'
        self.assertEqual(self.put('¥100'.encode())[0], 400)
        self.assertEqual(self.file.read_bytes(), b'# Initial\n')

    def test_empty_and_unencodable(self):
        self.store.encoding = 'ascii'
        self.assertEqual(self.put('☀'.encode())[0], 400)
        self.assertEqual(self.put(b'')[0], 200)
        self.assertEqual(self.file.read_bytes(), b'')

    def test_failed_replace_removes_temporary_file(self):
        with patch.object(os, 'replace', side_effect=OSError('disk error')):
            self.assertEqual(self.put()[0], 500)
        self.assertEqual(list(self.root.iterdir()), [self.file])
        self.assertEqual(self.file.read_bytes(), b'# Initial\n')

    def test_change_during_write(self):
        with patch.object(os, 'fsync', side_effect=lambda fd: self.file.write_bytes(b'external')):
            self.assertEqual(self.put()[0], 409)
        self.assertEqual(self.file.read_bytes(), b'external')
        self.assertEqual(list(self.root.iterdir()), [self.file])

    def test_read_only_file_and_retargeted_link(self):
        self.file.chmod(0o444)
        status, reason = self.put()
        self.assertEqual(status, 403)
        self.assertIn(b'permission', reason.lower())
        self.file.chmod(0o600)
        other = self.file.rename(self.root / 'other.md')
        self.file.symlink_to(other)
        self.assertGreaterEqual(self.put()[0], 400)
        self.assertTrue(self.file.is_symlink())
        self.assertEqual(other.read_bytes(), b'# Initial\n')

    def test_refuse_mixed_newlines_instead_of_rewriting_file(self):
        original = b'first\r\nsecond\n'
        self.file.write_bytes(original)
        self.rev = self.document()['revision']
        status, _ = self.put(b'edited\nsecond\n')
        self.assertEqual(status, 400)
        self.assertEqual(self.file.read_bytes(), original)
