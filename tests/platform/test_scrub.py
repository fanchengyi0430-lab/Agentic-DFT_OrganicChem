import codecs
import json
import subprocess
import sys

from tests import ROOT
from tests.support import ProjectCase


class ScrubTests(ProjectCase):
    def setUp(self):
        super().setUp()
        self.root.mkdir()
        self.terms = self.root.parent/'private list'
        self.needle = 'Project.[Seven]'
        self.terms.write_text('\n' + self.needle + '\n', encoding='utf-8')
        self.git('init', '-q')

    def git(self, *args):
        return subprocess.check_output(['git', '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.com',
                                        '-c', 'commit.gpgsign=false', '-c', 'core.hooksPath=unused-hooks',
                                        *args], cwd=self.root).decode().strip()

    def scrub(self, *args, ok=False):
        result = subprocess.run([sys.executable, '-B', str(ROOT/'dft'), 'dev', 'scrub',
                                 '--terms', self.terms, *args], cwd=self.root, capture_output=True)
        self.assertEqual(result.stderr, b'')
        self.assertNotIn(self.needle.casefold(), result.stdout.decode().casefold())
        envelope = json.loads(result.stdout)
        self.assertEqual((result.returncode, envelope['schema'], envelope['ok']), (0 if ok else 1, 1, ok))
        return envelope['result']

    def test_worktree_messages_and_old_blobs(self):
        old = self.root/'earlier.txt'
        old.write_bytes(codecs.BOM_UTF16_LE + ('public\n'+self.needle.upper()).encode('utf-16-le'))
        (self.root/'.gitignore').write_text('ignored\n')
        self.git('add', '.')
        self.git('commit', '-qm', 'First version')
        first = self.git('rev-parse', 'HEAD')
        old.write_text('public\n')
        self.git('commit', '-qam', 'Second version', '-m', 'mention '+self.needle.lower())
        second = self.git('rev-parse', 'HEAD')
        (self.root/'ignored').write_text(self.needle)
        current = self.root/'new file'
        current.write_text('ProjectXS\n'+self.needle)
        hit = dict(term_number=2, path=current.name, line=2)
        self.assertEqual(self.scrub(), dict(terms=1, files=3, commits=0, blobs=0, hits=[hit],
                                           exit_code=1, error='Scrub found matches.'))
        history = self.scrub('--history')
        self.assertEqual((history['files'], history['commits'], history['blobs']), (3, 2, 3))
        self.assertCountEqual(history['hits'], [hit, dict(term_number=2, commit=second, line=3),
                                               dict(term_number=2, path=old.name, commit=first, line=2)])
        current.rename(self.root/self.needle)
        self.assertEqual(self.scrub()['hits'], [dict(hit, path='[redacted]')])

    def test_patterns_and_precise_allowance(self):
        public = ["'noreply@anthropic.com'", '123+abc@users.noreply.github.com', 'one@example.org', 'two@example.com']
        users = ('YOU', 'USER', 'NAME', 'example')
        public += ['/'.join(('/Users', user, 'work')) for user in users]
        content = ['-----BEGIN '+kind+' PRIVATE KEY-----' for kind in ('OPENSSH', 'RSA')]
        content += [f'{user}@{domain}' for user, domain in [('fixture','invalid.test'), ('noreply','anthropic.com.test')]]
        content += [sep.join((base, user, 'work')) for base, user, sep in
                    [('/home', 'guest', '/'), ('/Users', 'demo user', '/'), ('C:\\Users', 'guest', '\\')]]
        content.append('Submitted batch job ' + str(4567))
        path = self.root/'fixture'
        path.write_text('\n'.join(content + public))
        (self.root/'untracked').write_text('\n'.join(content))
        self.git('add', path.name)
        names = ['private-key'] * 2 + ['email'] * 2 + ['home-path'] * 3 + ['slurm-job']
        hits = [dict(pattern=name, path=path.name, line=i) for i, name in enumerate(names, 1)]
        self.assertEqual(self.scrub()['hits'], hits)
        docs = self.root/'docs'
        docs.mkdir()
        (docs/'SCRUB-ALLOW.txt').write_text('fixture:1\tscrub: allow private-key\tSynthetic header.\n')
        self.assertEqual(self.scrub()['hits'], hits[1:])
        path.write_text('\n'.join(public))
        self.assertEqual(self.scrub()['hits'], [dict(hit, staged=True) for hit in hits[1:]])
        self.git('add', path.name)
        self.assertEqual(self.scrub(ok=True)['hits'], [])
        # A sparse checkout can omit a tracked file without listing it as modified.
        path.write_text(self.needle)
        self.git('add', path.name)
        self.git('update-index', '--skip-worktree', path.name)
        path.unlink()
        self.assertEqual(self.scrub()['hits'], [dict(term_number=2, path=path.name, staged=True, line=1)])
