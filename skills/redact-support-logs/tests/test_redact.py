"""Synthetic-only regression cases for the support-log outline."""
import errno
import importlib.util
import os
from pathlib import Path
import random
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ENTRY = Path(__file__).resolve().parents[1] / 'scripts' / 'redact.py'
SPEC = importlib.util.spec_from_file_location('redact_under_test', ENTRY)
redact = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(redact)


def body(raw):
    if isinstance(raw, str):
        raw = raw.encode()
    return redact.outline(raw).decode('ascii')


class Parser(unittest.TestCase):
    def test_curl_routes_and_status_order(self):
        lines = ['> GET /private/SYNTHETIC_A?foo=SYNTHETIC_B HTTP/2', '> Authorization: Bearer SYNTHETIC_C',
                 '< HTTP/2 401 SYNTHETIC_D', 'GET /private/SYNTHETIC_A#SYNTHETIC_E HTTP/1.1',
                 'GET /other HTTP/1.0', 'HTTP/3 204']
        out = body('\n'.join(lines))
        self.assertIn('Source lines: 6; recognized records: 5.', out)
        self.assertEqual(out.split('\n\n')[1].splitlines(), [
            'L1 | HTTP GET route-1', 'L2 | credential/config field omitted', 'L3 | HTTP status 401',
            'L4 | HTTP GET route-1', 'L5 | HTTP GET route-2', 'L6 | HTTP status 204'])
        self.assertNotIn('SYNTHETIC', out)

    def test_access_log_prefix_required(self):
        prefix = 'client.invalid - synthetic-user [10/Oct/2000:13:55:36 -0700] '
        src = ('unknown "GET /privacy HTTP/1.1" 200\n' + prefix + '"PATCH /synthetic HTTP/1.1" 403 954\n' +
               '{"payload":"GET /fake HTTP/1.1" 200}\n' + prefix + '"GET /x HTTP/1.1" 2000 23')
        out = body(src)
        self.assertIn('L2 | HTTP PATCH route-1 -> 403', out)
        self.assertIn('L3-L4 | unrecognized text omitted', out)
        self.assertNotIn('200', out)

    def test_python_frames_exceptions_and_chain(self):
        lines = ['Traceback (most recent call last):', '  File "/home/测试/SYNTHETIC_A.py", line 858349, in hiddenfn',
                 '    print("SYNTHETIC_B")', '  File "/home/测试/SYNTHETIC_A.py", line 9, in foo',
                 'KeyError: SYNTHETIC_C', 'The above exception was the direct cause of the following exception:',
                 'Traceback (most recent call last):', '  File "/tmp/SYNTHETIC_D", line 8', 'ValueError: SYNTHETIC_E']
        out = body('\n'.join(lines))
        for token in ('SYNTHETIC', '/home/', '858349', 'hiddenfn', 'print('):
            self.assertNotIn(token, out)
        self.assertEqual(out.count('Python frame file-1'), 2)
        self.assertIn('L5 | Python exception KeyError\nL6 | Python exception chain continues', out)
        self.assertIn('L8 | Python frame file-2\nL9 | Python exception ValueError', out)

    def test_unrecognized_exception_and_out_of_context_frame(self):
        out = body('  File "/secret", line 666\nKeyError: sham\nTraceback (most recent call last):\nDynamicCustomerError: id')
        self.assertIn('L1-L2 | unrecognized text omitted', out)
        self.assertNotIn('666', out)
        self.assertNotIn('DynamicCustomerError', out)
        self.assertNotIn('Python exception KeyError', out)

    def test_ssh_events(self):
        x = 'for-test.invalid'
        src = [f'debug1: Connecting to {x} [192.0.2.1] port 22.', 'debug1: Connection established.',
               'debug1: Authentications that can continue: custom-method', f'user@{x}: Permission denied (publickey).',
               f'Authenticated to {x} using "publickey".', f'ssh: connect to host {x} port 22: Connection refused',
               f'ssh: connect to host {x} port 22: Operation timed out', f'ssh: Could not resolve hostname {x}: unknown',
               f'Connection to {x} closed.']
        out = body('\n'.join(src))
        self.assertEqual([line.split(' | SSH ')[1] for line in out.splitlines() if ' | SSH ' in line], [
            'connecting', 'transport established', 'authentication offered', 'authentication denied',
            'authentication succeeded', 'connection refused', 'connection timed out', 'hostname resolution failed',
            'connection closed'])
        for token in [x, '192.0.2.1', 'publickey', 'custom-method', '22']:
            self.assertNotIn(token, out)

    def test_credentials_encoded_and_unknown_text(self):
        src = ['HTTP/2 202', 'SSID=SYNTHETIC_A', 'psk:SYNTHETIC_B', '> Proxy-Authorization: Basic SYNTHETIC_C',
               '< Set-Cookie: SYNTHETIC_D', '-----BEGIN OPENSSH PRIVATE KEY-----', 'HTTP/1.1 599',
               '-----END OPENSSH PRIVATE KEY-----', '* Untyped secret', 'AAAA-SYNTHETIC_E']
        out = body('\n'.join(src))
        self.assertIn('L2-L5 | credential/config field omitted\nL6-L8 | encoded block omitted\nL9-L10 | unrecognized text omitted', out)
        self.assertNotIn('599', out)
        self.assertNotIn('SYNTHETIC', out)

    def test_malformed_or_unknown_only_fails_closed(self):
        cases = [b'', b'foo=synthetic', b'{"secret":"fake"}', 'UTF16'.encode('utf-16'), b'HTTP/2 200\n\x00',
                 b'HTTP/2 200\rfoo', b'HTTP/2 200\n\x1b[2J', b'HTTP/2 200\n\x1b]title',
                 'HTTP/2 200\n\u202eabc'.encode(), b'HTTP/2 200\n-----BEGIN PRIVATE KEY-----',
                 b'HTTP/2 200\n-----BEGIN CERTIFICATE-----\n-----BEGIN OTHER-----',
                 b'HTTP/2 200\n' + b'x' * (redact.MAX_LINE+1), b'HTTP/2 200\n' + b'\n'*redact.MAX_LINES,
                 b'HTTP/2 200\n' + b'x' * redact.LIMIT, b'HTTP/2 700', b'< HTTP/2 404abc']
        for i, data in enumerate(cases):
            with self.subTest(i=i), self.assertRaises(redact.Refused):
                redact.outline(data)

    def test_valid_utf8_bom_crlf_ansi(self):
        out = body(b'\xef\xbb\xbf' + '未归类\r\n\x1b[31m< HTTP/2 403\x1b[0m\r\n'.encode())
        self.assertIn('L1 | unrecognized text omitted\nL2 | HTTP status 403', out)

    def test_pem_ambiguous_or_mismatched_markers_refuse(self):
        bad = [
            '-----BEGIN PRIVATE KEY----- -----BEGIN CERTIFICATE----- -----END PRIVATE KEY-----\nHTTP/2 599\n-----END CERTIFICATE-----',
            '-----BEGIN PRIVATE KEY----- -----END PRIVATE KEY-----',
            '-----END PRIVATE KEY-----',
            '-----BEGIN PRIVATE KEY-----\n-----END CERTIFICATE-----',
            '-----BEGIN PRIVATE KEY-----\n-----END PRIVATE KEY----- extra',
            '-----begin PRIVATE KEY-----\nHTTP/2 599\n-----END PRIVATE KEY-----',
            '-----BEGIN PRIVATE KEY-----\n-----END PRIVATE KEY----- -----BEGIN CERTIFICATE-----',
            '-----BEGIN malformed-----',
        ]
        for text in bad:
            with self.subTest(text=text), self.assertRaises(redact.Refused):
                body('HTTP/2 200\n' + text)

    def test_prefixed_complete_pem_is_withheld(self):
        out = body('HTTP/2 202\n[example] -----BEGIN PRIVATE KEY-----\nHTTP/2 599\n'
                   'prefix -----END PRIVATE KEY-----\nHTTP/2 200')
        self.assertIn('L2-L4 | encoded block omitted\nL5 | HTTP status 200', out)
        self.assertNotIn('599', out)

    def test_unrelated_protocol_and_unknown_terminal_reset_traceback(self):
        prefixes = [
            ('UnlistedSyntheticError: private\nHTTP/2 200', 'HTTP status 200'),
            ('HTTP/2 201', 'HTTP status 201'),
            ('ssh: connect to host synthetic.invalid port 22222: Connection refused', 'SSH connection refused'),
            ('unrelated log record', None),
            ('  unrelated two-space text', None),
            ('X-api-key: private', 'credential/config field omitted'),
            ('', None),
        ]
        for middle, expected in prefixes:
            src = ('Traceback (most recent call last):\n  File "/first", line 10\n' +
                   middle + '\n  File "/second", line 9\nValueError: standalone')
            with self.subTest(middle=middle):
                out = body(src)
                self.assertEqual(out.count('Python frame'), 1)
                self.assertNotIn('Python exception ValueError', out)
                self.assertNotIn('file-2', out)
                if expected:
                    self.assertIn(expected, out)

    def test_indented_ambiguous_protocol_not_counted_as_event(self):
        src = ('Traceback (most recent call last):\n  File "/one", line 10\n'
               '    HTTP/2 451 secret-looking-source\n  File "/not-necessarily-frame", line 9\n'
               'ValueError: standalone\nHTTP/2 200')
        out = body(src)
        self.assertIn('L3-L5 | unrecognized text omitted\nL6 | HTTP status 200', out)
        self.assertNotIn('451', out)
        self.assertEqual(out.count('Python frame'), 1)

    def test_contextual_chain_known_and_custom_terminal_and_blanks(self):
        for terminal in ('ValueError: private', 'custom.SyntheticError: private'):
            src = ('Traceback (most recent call last):\n  File "/one", line 10\n'
                   '    password = "secret"\n  File "/one", line 11\n' + terminal +
                   '\n\nDuring handling of the above exception, another exception occurred:\n\n'
                   'Traceback (most recent call last):\n  File "/two", line 21\nTimeoutError')
            with self.subTest(terminal=terminal):
                out = body(src)
                self.assertIn('L3 | credential/config field omitted', out)
                self.assertEqual(out.count('Python frame file-1'), 2)
                self.assertIn('L7 | Python exception chain continues', out)
                self.assertIn('L10 | Python frame file-2\nL11 | Python exception TimeoutError', out)
                self.assertNotIn('SyntheticError', out)
                self.assertNotIn('private', out)
                self.assertNotIn('secret', out)

    def test_chain_needs_unbroken_prior_terminal_context(self):
        chain = 'The above exception was the direct cause of the following exception:'
        with self.assertRaises(redact.Refused):
            body(chain)
        valid = 'Traceback (most recent call last):\n  File "/tmp/one", line 7\nRuntimeError: synthetic'
        for middle in ('HTTP/2 200', 'unrelated record', 'x-api-key=synthetic'):
            out = body(valid + '\n' + middle + '\n' + chain)
            self.assertNotIn('Python exception chain continues', out)
        out = body(valid + '\n' + chain + '\n' + chain)
        self.assertEqual(out.count('Python exception chain continues'), 1)

    def test_sgr_approved_styles_and_extended_colour_values(self):
        for style in ('', '1;31', '38;5;8', '48;2;8;28;255',
                      '38:5:8', '48:2::8:28:255', '38:2:8:28:255', '38:2:0:8:28:255'):
            with self.subTest(style=style):
                self.assertIn('L1 | HTTP status 403', body(f'\x1b[{style}mHTTP/2 403\x1b[0m'))

    def test_sgr_conceal_unapproved_and_malformed_styles_refuse(self):
        for style in ('8', '28', '1;8;31', '38;5;256', '38;2;1;2', '48:2::1:2',
                      '48:5:256', '38;5;8;28', '31:1', '4', '7', '999'):
            with self.subTest(style=style), self.assertRaises(redact.Refused):
                body(f'HTTP/2 401\n\x1b[{style}mHTTP/2 451')
        for control in ('\u061c', '\u200e', '\u200f'):
            with self.subTest(control=control), self.assertRaises(redact.Refused):
                body('HTTP/2 401\n' + control + 'text')

    def test_relative_aliases_deterministic_no_raw_values(self):
        rng = random.Random(947328)
        atoms = ['SYNTHETIC_' + str(rng.randrange(10**9)) for _ in range(60)]
        src = '\n'.join(f'GET /{a}?private={a} HTTP/1.1\nX-Unknown: {a}\nHTTP/2 403 {a}' for a in atoms)
        out = body(src)
        self.assertEqual(out, body(src))
        self.assertIn('route-60', out)
        self.assertIn('route-1', body('GET /completely-different HTTP/1.1'))
        self.assertFalse(any(a in out for a in atoms))


class Files(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.source = self.root / 'synthetic-private-name.log'
        self.dest = self.root / 'share.txt'
        self.data = b'HTTP/2 407 SYNTHETIC_TEST_ONLY\n'
        self.source.write_bytes(self.data)

    def cli(self, source=None, dest=None):
        return subprocess.run([sys.executable, str(ENTRY), str(source or self.source), '--out', str(dest or self.dest)],
                              capture_output=True, timeout=5, check=False)

    def test_cli_new_copy_only_and_private_output(self):
        p = self.cli()
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.source.read_bytes(), self.data)
        self.assertEqual(self.dest.read_bytes(), redact.outline(self.data))
        self.assertNotIn(b'SYNTHETIC', p.stdout+p.stderr+self.dest.read_bytes())
        if os.name == 'posix':
            self.assertEqual(stat.S_IMODE(self.dest.stat().st_mode) & 0o077, 0)
        self.assertEqual(self.cli().returncode, 2)

    def test_legacy_console_and_non_ascii_source_filename(self):
        path = self.root/'示例日志.log'
        path.write_text('敏感标记\nHTTP/2 407 synthetic-reason', encoding='utf-8')
        with patch.dict(os.environ, {'PYTHONIOENCODING': 'cp1252'}):
            p = self.cli(source=path)
        self.assertEqual(p.returncode, 0, p.stderr)
        (p.stdout+p.stderr+self.dest.read_bytes()).decode('ascii')
        self.assertIn(b'L2 | HTTP status 407', self.dest.read_bytes())

    def test_existing_source_and_destination_untouched(self):
        self.dest.write_bytes(b'original')
        self.assertEqual(self.cli().returncode, 2)
        self.assertEqual(self.cli(dest=self.source).returncode, 2)
        self.assertEqual(self.dest.read_bytes(), b'original')
        self.assertEqual(self.source.read_bytes(), self.data)

    def test_invalid_input_no_partial_and_no_secret_echo(self):
        self.source.write_bytes(self.data+b'\x00 SYNTHETIC_DO_NOT_SHOW')
        p = self.cli()
        self.assertEqual(p.returncode, 2)
        self.assertFalse(self.dest.exists())
        self.assertNotIn(b'SYNTHETIC', p.stderr+p.stdout)
        self.assertNotIn(b'synthetic-private-name', p.stderr+p.stdout)
        self.assertEqual(list(self.root.iterdir()), [self.source])

    def test_missing_source_or_oversized_file_yields_no_output(self):
        self.assertEqual(self.cli(source=self.root/'SYNTHETIC_ABSENT').returncode, 2)
        self.source.write_bytes(b'x'*(redact.LIMIT+1))
        self.assertEqual(self.cli().returncode, 2)
        self.assertFalse(self.dest.exists())

    def test_refuse_traversal(self):
        self.assertEqual(self.cli(source=self.root/'..'/self.root.name/self.source.name).returncode, 2)
        self.assertFalse(self.dest.exists())

    @unittest.skipUnless(os.name == 'posix', 'POSIX symlink fixture')
    def test_input_destination_and_directory_symlinks(self):
        link = self.root/'source-link'
        link.symlink_to(self.source)
        self.assertEqual(self.cli(source=link).returncode, 2)
        self.dest.symlink_to(self.root/'missing')
        self.assertEqual(self.cli().returncode, 2)
        self.assertFalse(self.dest.exists())
        parent = self.root/'linkdir'
        parent.symlink_to(self.root, target_is_directory=True)
        self.assertEqual(self.cli(dest=parent/'out.txt').returncode, 2)
        self.assertFalse((self.root/'out.txt').exists())

    @unittest.skipUnless(hasattr(os, 'mkfifo'), 'POSIX FIFO')
    def test_fifo_fails_without_blocking(self):
        path = self.root/'fake-fifo'
        os.mkfifo(path)
        self.assertEqual(self.cli(source=path).returncode, 2)
        self.assertFalse(self.dest.exists())

    def test_cli_invalid_arguments_do_not_echo_private_text(self):
        for args in ([str(self.source), '--out', str(self.dest), '--unknown=QA_FAKE_PRIVATE_TOKEN'],
                     [str(self.source), '--out', str(self.dest), 'QA_FAKE_PRIVATE_PATH'],
                     ['--out', 'QA_FAKE_PRIVATE_PATH'],
                     [str(self.source), '--ou', 'QA_FAKE_PRIVATE_PATH'],
                     [str(self.source)]):
            p = subprocess.run([sys.executable, str(ENTRY), *args],
                               capture_output=True, timeout=5, check=False)
            self.assertEqual(p.returncode, 2)
            self.assertEqual(p.stdout, b'')
            self.assertEqual(p.stderr.splitlines(),
                             [b'Refused: invalid command arguments; provide one source path and --out unused path.'])
            self.assertNotIn(b'QA_FAKE_PRIVATE', p.stderr)
            self.assertFalse(self.dest.exists())
            self.assertEqual(self.source.read_bytes(), self.data)

    def test_cli_inline_nested_pem_never_publishes_partial_output(self):
        raw = (b'HTTP/2 200\n-----BEGIN PRIVATE KEY----- -----BEGIN CERTIFICATE----- '
               b'-----END PRIVATE KEY-----\nHTTP/2 599\n-----END CERTIFICATE-----')
        self.source.write_bytes(raw)
        p = self.cli()
        self.assertEqual(p.returncode, 2)
        self.assertNotIn(b'PRIVATE KEY', p.stdout+p.stderr)
        self.assertFalse(self.dest.exists())
        self.assertEqual(self.source.read_bytes(), raw)
        self.assertEqual(list(self.root.iterdir()), [self.source])

    def test_failed_link_does_not_publish_or_leave_tempfile(self):
        with patch.object(redact.os, 'link', side_effect=OSError(errno.EPERM, 'synthetic')), self.assertRaises(OSError):
            redact.save_new(self.dest, b'sanitized-only')
        self.assertEqual(list(self.root.iterdir()), [self.source])


if __name__ == '__main__':
    unittest.main()
