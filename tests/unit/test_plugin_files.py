import hashlib
import json
import re
import tomllib
import unittest
from pathlib import Path
from urllib.parse import unquote, urlsplit

from tests import ROOT
from agentdft.scrub import EMAIL


PLUGIN = ROOT / 'plugins/agentic-dft'
MARKETPLACE = ROOT / '.claude-plugin/marketplace.json'
MANIFEST = PLUGIN / '.claude-plugin/plugin.json'
SKILL = PLUGIN / 'skills/agentic-dft/SKILL.md'
PLUGIN_README = PLUGIN / 'README.md'
QUICKSTART = ROOT / 'docs/QUICKSTART.md'


def read(path):
    return path.read_text(encoding='utf-8')


class PluginFilesTests(unittest.TestCase):
    def test_manifests(self):
        def check_keys(fields):
            self.assertNotIn('version', fields)
            return fields

        marketplace = json.loads(read(MARKETPLACE), object_hook=check_keys)
        manifest = json.loads(read(MANIFEST), object_hook=check_keys)
        self.assertIsInstance(marketplace['owner']['name'], str)
        self.assertTrue(marketplace['owner']['name'].strip())
        entry, = marketplace['plugins']
        source = Path(entry['source'])
        self.assertFalse(source.is_absolute())
        self.assertTrue((ROOT / source).is_dir())
        self.assertEqual((ROOT / source / '.claude-plugin/plugin.json').resolve(strict=True), MANIFEST)
        self.assertEqual(entry['name'], manifest['name'])
        for name in (marketplace['name'], manifest['name']):
            self.assertRegex(name, r'^[a-z0-9]+(?:-[a-z0-9]+)*\Z')
            self.assertFalse(name.startswith(('claude-', 'anthropic-', 'anthropics-', 'cc-plugin-')), name)

    def test_pointer_skill(self):
        def front_matter(path):
            content = read(path)
            self.assertTrue(content.startswith('---\n'))
            header, body = content[4:].split('\n---\n', 1)
            fields = dict(line.split(': ', 1) for line in header.splitlines())
            return fields, body

        fields, body = front_matter(SKILL)
        self.assertEqual(fields['name'], 'agentic-dft')
        self.assertTrue(fields['description'].strip())
        self.assertLessEqual(len(fields['description']), 1536)
        root_fields, _ = front_matter(ROOT / 'SKILL.md')
        self.assertEqual(root_fields['name'], 'agentic-cluster-dft-skill')
        for required in ('install.cmd', 'install.sh', 'dft site onboard', 'SKILL.md', root_fields['name']):
            self.assertIn(required, body)

    def test_plugin_contents(self):
        self.assertEqual({p for p in PLUGIN.rglob('*') if p.is_file()}, {MANIFEST, SKILL, PLUGIN_README})
        self.assertFalse(any(PLUGIN.rglob('references')))

    def test_relative_links(self):
        # Inline links (including images) and reference definitions.
        destinations = re.compile(
            r'(?:\]\(\s*|^ {0,3}\[[^\]\n]+\]:[ \t]*)(?:<([^>\n]+)>|([^\s)]+))', re.MULTILINE
        )
        for page in (QUICKSTART, PLUGIN_README):
            for bracketed, plain in destinations.findall(read(page)):
                link = urlsplit(bracketed or plain)
                if link.scheme or link.netloc:
                    continue
                with self.subTest(page=page.name, link=link.geturl()):
                    path = (page.parent / unquote(link.path)).resolve() if link.path else page
                    self.assertTrue(path.exists(), path)
                    if path.name == 'README.md' and link.fragment:
                        headings = re.findall(r'^#{1,6} +(.+)$', read(path), re.MULTILINE)
                        anchors = {re.sub(r'[^\w -]', '', h.lower()).replace(' ', '-') for h in headings}
                        self.assertIn(unquote(link.fragment), anchors)

    def test_profile_table(self):
        template = tomllib.loads(read(ROOT / 'profiles/site.template.toml'))
        table = read(QUICKSTART).split('| Fields |', 1)[1].split('\n\n', 1)[0]
        keys = set()
        for row in table.splitlines()[2:]:
            fields = row.split('|')[1].strip()
            self.assertRegex(fields, r'^`\w+`(?:,\s*`\w+`)*$')
            keys.update(re.findall(r'`(\w+)`', fields))
        self.assertEqual(keys, set(template))

    def test_public_content(self):
        # The digest lets the test check for the private site name without publishing it.
        site_digest = 'e320ed6db43c3d7d1165d05a79007a4e64ac5a569c25f29364f8da4b389dce23'
        for path in (QUICKSTART, MARKETPLACE, MANIFEST, SKILL, PLUGIN_README):
            with self.subTest(path=path.relative_to(ROOT)):
                content = read(path)
                self.assertNotRegex(content, EMAIL)
                self.assertNotRegex(content, r'(?i)[/\\](?:home|users)[/\\]+[^\s/\\]+')
                self.assertNotRegex(content, r'(?i)\b(?:[a-z0-9-]+\.)+edu\b')
                if path == QUICKSTART:
                    # The user approved naming the institution on this page on 13 December 2026.
                    # Host names stay out: the two checks above still apply.
                    continue
                # Include the name when it is embedded in a longer hostname.
                fragments = set(re.findall(r'(?=([a-z]{7}))', content.casefold()))
                digests = {hashlib.sha256(part.encode('ascii')).hexdigest() for part in fragments}
                self.assertNotIn(site_digest, digests)

    def test_clone_addresses(self):
        citation = re.search(r'^repository-code:\s*(.+)$', read(ROOT / 'CITATION.cff'), re.MULTILINE)
        self.assertIsNotNone(citation)
        repository = citation[1].strip().strip('"\'')
        for page in (QUICKSTART, SKILL):
            with self.subTest(page=page.name):
                self.assertEqual(set(re.findall(r'^git clone (\S+)$', read(page), re.MULTILINE)), {repository})

        links = re.findall(r'\[Agentic DFT for Organic Chemistry\]\(([^)]+)\)', read(PLUGIN_README))
        self.assertEqual(set(links), {repository})
        for page in (QUICKSTART, PLUGIN_README):
            entries = re.findall(r'^claude plugin marketplace add (\S+)$', read(page), re.MULTILINE)
            self.assertEqual(set(entries), {urlsplit(repository).path.strip('/')})
        entry, = json.loads(read(MARKETPLACE))['plugins']
        for record in (entry, json.loads(read(MANIFEST))):
            self.assertEqual(record['repository'], repository)
