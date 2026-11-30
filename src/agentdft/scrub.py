"""Check a Git checkout and, on request, the history reachable from HEAD."""
import codecs
import os
from pathlib import Path
import re
import subprocess


KEY = re.compile(r'-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----', re.I)
EMAIL = re.compile(r"[\w.!#$%&'*+/=?^_{|}~`-]+@[\w-]+(?:\.[\w-]+)+")
HOME = re.compile(r'/(?:home|Users)/([^/]+)/|C:\\+Users\\+([^\\]+)\\+', re.I)
JOB = re.compile(r'\bSubmitted[ \t]+batch[ \t]+job[ \t]+[0-9]+\b', re.I)
PATTERNS = {'private-key', 'email', 'home-path', 'slurm-job'}


def patterns(line):
    if '-----' in line and KEY.search(line):
        yield 'private-key'
    if '@' in line:
        for match in EMAIL.finditer(line):
            address = match[0].lower()
            if address.startswith("'") and line[match.end():].startswith("'"):
                address = address[1:]
            if address != 'noreply@anthropic.com' and not address.endswith(
                    ('@users.noreply.github.com', '@example.com', '@example.org')):
                yield 'email'
                break
    if '/' in line or '\\' in line:
        if any((m[1] or m[2]).casefold() not in ('you', 'user', 'name', 'example') for m in HOME.finditer(line)):
            yield 'home-path'
    if JOB.search(line):
        yield 'slurm-job'


def allowances(root):
    path = root/'docs/SCRUB-ALLOW.txt'
    allowed = set()
    if path.is_file():
        for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
            if not line or line.startswith('#'):
                continue
            fields = line.split('\t', 2)
            if len(fields) != 3 or not fields[1].startswith('scrub: allow ') or not fields[2].strip():
                raise ValueError(f'Invalid scrub allowance on line {number}.')
            name = fields[1].removeprefix('scrub: allow ')
            if name not in PATTERNS or not fields[0]:
                raise ValueError(f'Invalid scrub allowance on line {number}.')
            allowed.add((fields[0], name))
    return allowed


def git(*args, cwd=None):
    result = subprocess.run(['git', *args], cwd=cwd, capture_output=True)
    if result.returncode:
        raise ValueError(f'Git could not complete {args[0]} for the scrub.')
    return result.stdout


def decoded(raw):
    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return raw.decode('utf-16', errors='replace')
    return raw.decode('utf-8-sig', errors='surrogateescape')


def scan_history(root, scan):
    log = git('log', '-z', '--format=%H%x00%B', 'HEAD', cwd=root).split(b'\0')[:-1]
    blobs = {}
    for oid, message in zip(log[::2], log[1::2], strict=True):
        commit = oid.decode('ascii')
        scan(message, commit=commit)
        tree = git('ls-tree', '-r', '-z', commit, cwd=root)
        for entry in tree.split(b'\0')[:-1]:
            info, path = entry.split(b'\t', 1)
            _, kind, blob = info.split()
            if kind == b'blob':
                blobs.setdefault(blob, (commit, os.fsdecode(path)))

    # Request one object at a time so even a long history only buffers one blob.
    with subprocess.Popen(['git', 'cat-file', '--batch'], cwd=root, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
        for oid, (commit, path) in blobs.items():
            proc.stdin.write(oid + b'\n')
            proc.stdin.flush()
            header = proc.stdout.readline().split()
            if len(header) != 3 or header[:2] != [oid, b'blob']:
                raise ValueError('Git could not read a reachable blob.')
            raw = proc.stdout.read(int(header[2]))
            if proc.stdout.read(1) != b'\n':
                raise ValueError('Git returned an incomplete blob.')
            scan(raw, path=path, commit=commit)
        proc.stdin.close()
        if proc.wait():
            raise ValueError('Git could not complete the history scrub.')
    return len(log)//2, len(blobs)


def scrub(terms_file, history=False):
    try:
        terms = {i: term.casefold() for i, term in
                 enumerate(terms_file.read_text(encoding='utf-8-sig').splitlines(), 1) if term}
    except (OSError, UnicodeError):
        raise ValueError('Could not read the private term list as UTF-8.') from None
    root = Path(os.fsdecode(git('rev-parse', '--show-toplevel').rstrip(b'\n')))
    allowed = allowances(root)
    hits = []

    def scan(raw, *, path=None, commit=None, tracked=False, staged=False):
        text = decoded(raw)
        folded = text.casefold()
        present = {i: term for i, term in terms.items() if term in folded}
        if not present and not tracked:
            return
        where = {}
        if path is not None:
            sensitive = any(term in path.casefold() for term in terms.values()) or any(patterns(path))
            where['path'] = '[redacted]' if sensitive else path
        if commit is not None:
            where['commit'] = commit
        if staged:
            where['staged'] = True
        for number, line in enumerate(text.splitlines(), 1):
            if present:
                folded_line = line.casefold()
                hits.extend(dict(term_number=i, **where, line=number)
                            for i, term in present.items() if term in folded_line)
            if tracked:
                hits.extend(dict(pattern=name, **where, line=number) for name in patterns(line)
                            if (path, name) not in allowed and (f'{path}:{number}', name) not in allowed)

    tracked = set(git('ls-files', '--cached', '-z', cwd=root).split(b'\0')[:-1])
    modified = set(git('ls-files', '--modified', '-z', cwd=root).split(b'\0')[:-1])
    others = git('ls-files', '--others', '--exclude-standard', '-z', cwd=root).split(b'\0')[:-1]
    files = 0
    for name in sorted(tracked.union(others)):
        path = os.fsdecode(name)
        item = root/path
        try:
            raw = os.fsencode(os.readlink(item)) if item.is_symlink() else item.read_bytes()
        except FileNotFoundError:
            if name not in tracked:
                raise ValueError('A new file disappeared during the scrub. Run it again.') from None
            raw = None
        except OSError:
            raise ValueError('Could not read a file in the checkout.') from None
        if raw is not None:
            scan(raw, path=path, tracked=name in tracked)
        if raw is None or name in modified:
            # A later edit or deletion on disk must not hide what would be committed.
            indexed = git('cat-file', 'blob', ':' + path, cwd=root)
            if indexed != raw:
                scan(indexed, path=path, tracked=True, staged=True)
        files += 1
    commits, blobs = scan_history(root, scan) if history else (0, 0)
    result = dict(terms=len(terms), files=files, commits=commits, blobs=blobs, hits=hits)
    if hits:
        result.update(exit_code=1, error='Scrub found matches.')
    return result
