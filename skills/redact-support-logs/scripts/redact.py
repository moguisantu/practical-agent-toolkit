#!/usr/bin/env python3
"""Create an allowlisted diagnostic outline. No network, source edits or raw fallback."""
import argparse
import os
from pathlib import Path
import re
import stat
import sys
import tempfile

LIMIT = 2 * 1024 * 1024
MAX_LINES, MAX_LINE = 30_000, 16_384
SGR = re.compile(r'\x1b\[[0-9;:]{0,64}m')
UNSAFE = re.compile(r'[\x00-\x08\x0b-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028\u2029\u202a-\u202e\u2066-\u2069]')
METHOD = r'(GET|HEAD|POST|PUT|PATCH|DELETE|OPTIONS|CONNECT|TRACE)'
VER = r'HTTP/(?:1\.[01]|2(?:\.0)?|3(?:\.0)?)'
STATUS = r'([1-5][0-9]{2})'
# Apache/Nginx common/combined prefix: host, identity, user, timestamp, then the quoted request.
# A JSON value or arbitrary free-text line containing a request must not be parsed as access-log syntax.
CLF_PREFIX = (r'^\S+ [^\s"]+ [^\s"]+ \[[0-9]{2}/(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)'
              r'/[0-9]{4}:[0-9]{2}:[0-9]{2}:[0-9]{2} [+-][0-9]{4}\] "')
ACCESS = re.compile(CLF_PREFIX + METHOD + r' ([^\s"<>]+) ' + VER + r'" ' + STATUS + r'(?:\s|$)', re.ASCII)
REQUEST = re.compile(r'^(?:> )?' + METHOD + r' ([^\s"<>]+) ' + VER + r'\s*$', re.ASCII)
RESPONSE = re.compile(r'^(?:< )?' + VER + r'\s+' + STATUS + r'(?:\s|$)', re.ASCII)
TRACE_FRAME = re.compile(r'^\s{2,}File "([^"\n]+)", line ([1-9][0-9]{0,6})(?:, in .*)?$', re.ASCII)
EXCEPTIONS = frozenset('ArithmeticError AssertionError AttributeError BrokenPipeError ConnectionAbortedError ConnectionError ConnectionRefusedError ConnectionResetError FileExistsError FileNotFoundError ImportError IndexError InterruptedError IsADirectoryError KeyError LookupError MemoryError ModuleNotFoundError NameError NotADirectoryError NotImplementedError OSError OverflowError PermissionError RuntimeError TimeoutError TypeError UnicodeDecodeError UnicodeEncodeError ValueError ZeroDivisionError'.split())
SSH = [(re.compile(p, re.I | re.ASCII), label) for p, label in [
    (r'^debug[123]: connecting to .+ port [0-9]{1,5}\.?$', 'connecting'),
    (r'^debug[123]: connection established\.?$', 'transport established'),
    (r'^debug[123]: authentications that can continue:', 'authentication offered'),
    (r'^authenticated to .+ using "[a-z0-9-]+"\.?$', 'authentication succeeded'),
    (r'^(?:\S+: )?permission denied \([a-z0-9,-]+\)\.?$', 'authentication denied'),
    (r'^ssh: connect to host .+ port [0-9]{1,5}: connection refused\.?$', 'connection refused'),
    (r'^ssh: connect to host .+ port [0-9]{1,5}: (?:connection|operation) timed out\.?$', 'connection timed out'),
    (r'^ssh: could not resolve hostname ', 'hostname resolution failed'),
    (r'^(?:connection closed by .+|connection to .+ closed(?: by remote host)?\.?)$', 'connection closed'),
]]
CRED = re.compile(r'''^(?:[<>] )?(?:(?:export|set)\s+)?["']?(?:(?:proxy-)?authorization|cookie|set-cookie|x-api-key|password|passwd|api[_-]?key|access[_-]?token|refresh[_-]?token|session[_-]?token|psk|ssid|privatekey|presharedkey)["']?\s*[:=]''', re.I | re.ASCII)
PEM_MARKER = re.compile(r'-----(BEGIN|END) ([A-Z0-9](?:[A-Z0-9 -]{0,48}[A-Z0-9])?)-----')
PEM_INTRO = re.compile(r'-----(?:BEGIN|END)\b', re.I | re.ASCII)
TRACE_START = 'Traceback (most recent call last):'
CHAIN_LINES = frozenset(('During handling of the above exception, another exception occurred:',
                         'The above exception was the direct cause of the following exception:'))
CLASS_NAME = re.compile(r'(?:[A-Za-z_][A-Za-z0-9_]*\.)*[A-Za-z_][A-Za-z0-9_]*', re.ASCII)
SIMPLE_SGR = frozenset({0, 1, 2, 22, 39, 49} | set(range(30, 38)) | set(range(40, 48)) |
                       set(range(90, 98)) | set(range(100, 108)))


class Refused(Exception):
    """Errors contain only fixed messages; never include source fragments or paths."""


class QuietArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        # argparse's default error echoes unknown arguments, which can include a private path.
        self.exit(2, 'Refused: invalid command arguments; provide one source path and --out unused path.\n')


def strip_style(line):
    """Permit only reset/intensity and colour SGR, not conceal or other terminal actions."""
    def reject():
        raise Refused('unsupported terminal styling; export plain text')

    def byte(value):
        return bool(re.fullmatch(r'[0-9]{1,3}', value)) and int(value) <= 255

    def remove(match):
        fields = match.group()[2:-1].split(';')
        i = 0
        while i < len(fields):
            token = fields[i]
            i += 1
            if ':' in token:
                parts = token.split(':')
                if parts[0] not in ('38', '48') or len(parts) < 2:
                    reject()
                if parts[1] == '5' and len(parts) == 3 and byte(parts[2]):
                    continue
                if parts[1] == '2':
                    channels = parts[2:]
                    if len(channels) == 4 and channels[0] in ('', '0'):
                        channels = channels[1:]
                    if len(channels) == 3 and all(byte(x) for x in channels):
                        continue
                reject()
            number = int(token or '0')
            if number in SIMPLE_SGR:
                continue
            if number not in (38, 48) or i >= len(fields):
                reject()
            mode = fields[i]
            i += 1
            width = {'5': 1, '2': 3}.get(mode)
            if width is None or len(fields) - i < width or not all(byte(x) for x in fields[i:i+width]):
                reject()
            i += width
        return ''

    return SGR.sub(remove, line)


def protocol_like(line):
    return (ACCESS.match(line) or REQUEST.fullmatch(line) or RESPONSE.match(line) or
            any(pattern.match(line) for pattern, _ in SSH))


def source_like(line):
    return line.startswith(('    ', '\t'))


def unknown_terminal(line):
    """A class-like terminal line may close a traceback, but never reveal its class or arguments."""
    name = line.partition(':')[0]
    return bool(CLASS_NAME.fullmatch(name) and
                name.endswith(('Error', 'Exception', 'Warning', 'Interrupt', 'Exit', 'Iteration')))


def outline(data):
    if len(data) > LIMIT:
        raise Refused('input exceeds 2 MiB; select a smaller excerpt')
    try:
        raw = data.decode('utf-8-sig')
    except UnicodeDecodeError:
        raise Refused('input must be a UTF-8 text excerpt') from None
    lines = raw.replace('\r\n', '\n').split('\n')
    if lines[-1] == '':
        lines.pop()
    if len(lines) > MAX_LINES or any(len(line) > MAX_LINE for line in lines):
        raise Refused('line count or line length limit exceeded')
    rows, aliases = [], {'route': {}, 'file': {}}
    pending = None
    pem = None
    traceback = False
    chain_ready = False
    recognized = 0

    def alias(category, value):
        bucket = aliases[category]
        if value not in bucket:
            bucket[value] = f'{category}-{len(bucket) + 1}'
        return bucket[value]

    def flush():
        nonlocal pending
        if pending:
            first, last, kind = pending
            rows.append(f'L{first}' + (f'-L{last}' if last != first else '') + f' | {kind}')
            pending = None

    def omit(n, kind):
        nonlocal pending
        if pending and pending[2] == kind:
            pending = (pending[0], n, kind)
        else:
            flush()
            pending = (n, n, kind)

    for n, original in enumerate(lines, 1):
        line = strip_style(original)
        if UNSAFE.search(line):
            raise Refused('unsupported control characters; export plain text')
        stripped = line.strip(' \t')
        # An excerpt may have a timestamp/log prefix on a marker line. Never
        # allow multiple, malformed, unmatched or nested markers, even inline.
        markers = list(PEM_MARKER.finditer(line))
        introductions = len(PEM_INTRO.findall(line))
        if len(markers) != introductions or len(markers) > 1:
            raise Refused('malformed or multiple encoded block markers; select a complete excerpt')
        if markers:
            marker = markers[0]
            kind, label = marker.groups()
            if line[marker.end():].strip(' \t'):
                raise Refused('malformed encoded block marker line; select a complete excerpt')
            if kind == 'BEGIN':
                if pem is not None:
                    raise Refused('nested encoded blocks; select a complete excerpt')
                pem = label
            elif pem != label:
                raise Refused('unmatched encoded block marker; select a complete excerpt')
            else:
                pem = None
            traceback = chain_ready = False
            omit(n, 'encoded block omitted')
            continue
        if pem is not None:
            omit(n, 'encoded block omitted')
            continue
        if CRED.match(stripped):
            # Indented credential-like source code is still part of an active
            # traceback. Elsewhere a config/header line breaks that context.
            if not (traceback and source_like(line)):
                traceback = chain_ready = False
            omit(n, 'credential/config field omitted')
            continue
        event = None
        if stripped == TRACE_START:
            traceback = True
            chain_ready = False
            event = 'Python traceback begins'
        elif traceback and (m := TRACE_FRAME.fullmatch(line)):
            event = f'Python frame {alias("file", m[1])}'
        elif traceback and stripped and source_like(line):
            # An indented line can be Python source, not an independent HTTP
            # or SSH observation. Withhold it. A protocol-like line is ambiguous;
            # do not let a stale traceback capture later unrelated frames.
            if protocol_like(stripped) or stripped in CHAIN_LINES:
                traceback = chain_ready = False
            omit(n, 'unrecognized text omitted')
            continue
        else:
            if traceback:
                traceback = chain_ready = False
                if not line[:1].isspace():
                    if (ex := line.partition(':')[0]) in EXCEPTIONS:
                        event = f'Python exception {ex}'
                        chain_ready = True
                    elif unknown_terminal(line):
                        chain_ready = True
                        omit(n, 'unrecognized text omitted')
                        continue
            if event is None and stripped in CHAIN_LINES:
                if chain_ready:
                    event = 'Python exception chain continues'
                chain_ready = False
            elif event is None:
                # Only empty separators can connect a terminal exception to
                # its chain marker. Any other text breaks the old context.
                if stripped:
                    chain_ready = False
                if (m := ACCESS.match(stripped)) or (m := REQUEST.fullmatch(stripped)):
                    target = re.split(r'[?#]', m[2], maxsplit=1)[0]
                    # Never emit the raw target: paths can contain credentials outside the query, too.
                    route = alias('route', target)
                    event = f'HTTP {m[1]} {route}' + (f' -> {int(m[3])}' if len(m.groups()) == 3 else '')
                elif (m := RESPONSE.match(stripped)):
                    event = f'HTTP status {int(m[1])}'
                else:
                    for pattern, label in SSH:
                        if pattern.match(stripped):
                            event = 'SSH ' + label
                            break
        if event is None:
            omit(n, 'unrecognized text omitted')
        else:
            flush()
            rows.append(f'L{n} | {event}')
            recognized += 1
    flush()
    if pem is not None:
        raise Refused('unterminated encoded block; select a complete excerpt')
    if not recognized:
        raise Refused('no supported diagnostic records; no output written')
    head = ['Diagnostic outline: review before sharing.',
            f'Source lines: {len(lines)}; recognized records: {recognized}.',
            'Aliases apply only within this excerpt; omitted text is not evidence of absence.', '']
    return ('\n'.join(head + rows) + '\n').encode('ascii')


def safe_path(path):
    # Original path components are checked, not resolved through potential links.
    if '..' in path.parts:
        raise Refused('use a direct path without parent traversal')
    path = path.absolute()
    if os.name == 'nt':
        if path.drive.startswith('\\\\') or any(':' in p or p.endswith(('.', ' ')) or (os.path.isreserved(p) if hasattr(os.path, 'isreserved') else Path(p).is_reserved())
                                                  for p in path.parts[1:]):
            raise Refused('use ordinary local paths, not network, device or stream paths')
    for parent in reversed(path.parents):
        s = parent.lstat()
        if not stat.S_ISDIR(s.st_mode) or getattr(s, 'st_file_attributes', 0) & 0x400:
            raise Refused('use trusted local directories without symlinks or reparse points')
    return path


def read_input(path):
    path = safe_path(path)
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or getattr(before, 'st_file_attributes', 0) & 0x400:
        raise Refused('input must be a regular local file, not a link or device')
    if before.st_size > LIMIT:
        raise Refused('input exceeds 2 MiB; select a smaller excerpt')
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0) | getattr(os, 'O_BINARY', 0)
    with os.fdopen(os.open(path, flags), 'rb') as f:
        if not os.path.samestat(before, os.fstat(f.fileno())):
            raise Refused('input changed; retry with a stable local copy')
        data = f.read(LIMIT + 1)
    return data


def save_new(path, data):
    path = safe_path(path)
    if os.path.lexists(path):
        raise Refused('destination already exists; choose an unused filename')
    fd, tmp = tempfile.mkstemp(prefix='.support-outline-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as dest:
            dest.write(data)
            dest.flush()
            os.fsync(dest.fileno())
        # Same-directory hard link is exclusive and never replaces any existing file or symlink.
        # If the filesystem cannot do this (e.g. exFAT), fail without publishing a partial file.
        os.link(tmp, path)
    finally:
        os.unlink(tmp)


def main():
    parser = QuietArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('source', type=Path)
    parser.add_argument('--out', type=Path, required=True, help='new output in a trusted local directory')
    args = parser.parse_args()
    try:
        save_new(args.out, outline(read_input(args.source)))
    except Refused as e:
        print(f'Refused: {e}', file=sys.stderr)
        return 2
    except OSError:
        print('Refused: local file operation failed; check paths, permissions and filesystem support.', file=sys.stderr)
        return 2
    print('Wrote diagnostic outline. Review locally before sharing.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
