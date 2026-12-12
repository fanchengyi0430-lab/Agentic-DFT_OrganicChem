import re
import unittest
from pathlib import Path
from urllib.parse import unquote, urlsplit

from tests import ROOT


REFERENCES = Path('docs/REFERENCE-VALUES.md')
EXAMPLES = {
    'ts-pilot': ('claisen-rearrangement', ('31.4', '29.2')),
    'diels-alder': ('butadiene-and-ethylene', ('20.77', '19.64', '−43.13')),
    'radical-closure': ('5-hexenyl-ring-closure', ('11.92', '11.03')),
    'ion-pair': ('chloride-and-bromomethane', ('−8.35',)),
    'endo-exo': ('cyclopentadiene-and-maleic-anhydride', ('2.00', '0.32')),
}


def read(path):
    return (ROOT / path).read_text(encoding='utf-8')


def reference_sections():
    headings = re.split(r'^## (.+)$', read(REFERENCES), flags=re.MULTILINE)
    return {
        re.sub(r'[^\w -]', '', heading.lower()).replace(' ', '-'): body
        for heading, body in zip(headings[1::2], headings[2::2], strict=True)
    }


class ReferenceDocuments(unittest.TestCase):
    def test_relative_links_resolve(self):
        readme = read('README.md')
        start = readme.index('## Related work and references\n')
        end = readme.index('## How it was built\n', start)
        documents = {Path('README.md'): readme[start:end]}
        for path in (REFERENCES, Path('docs/RELATED-WORK.md'), Path('THIRD-PARTY-NOTICES.md')):
            documents[path] = read(path)
        # Include inline destinations and reference definitions, with optional angle brackets.
        link = re.compile(
            r'(?:\]\(\s*|^ {0,3}\[[^\]\n]+\]:[ \t]*)(?:<([^>\n]+)>|([^\s)]+))',
            re.MULTILINE,
        )
        for page, body in documents.items():
            for bracketed, plain in link.findall(body):
                target = urlsplit(bracketed or plain)
                if target.scheme or target.netloc:
                    continue
                with self.subTest(page=page, link=target.geturl()):
                    path = page.parent / unquote(target.path) if target.path else page
                    self.assertTrue((ROOT / path).exists(), path)

    def test_example_pointers_match_reference_headings(self):
        sections = reference_sections()
        for example, (anchor, _) in EXAMPLES.items():
            with self.subTest(example=example):
                page = read(f'examples/{example}/README.md')
                pointers = re.findall(r'\]\(\.\./\.\./docs/REFERENCE-VALUES\.md#([^)]+)\)', page)
                self.assertEqual(pointers, [anchor])
                self.assertIn(anchor, sections)

    def test_notices_table_matches_both_package_locks(self):
        pins = set()
        for system in ('windows-x64', 'macos-arm64'):
            lock = read(f'bootstrap/{system}.lock')
            entries = re.findall(r'^([\w.-]+)==([^\s\\]+)', lock, flags=re.MULTILINE)
            self.assertTrue(entries, system)
            pins.update(entries)
        notices = read('THIRD-PARTY-NOTICES.md')
        start = notices.index('| Package | Version |')
        rows = notices[start:].split('\n\n', 1)[0].splitlines()[2:]
        packages = [tuple(cell.strip() for cell in row.split('|')[1:3]) for row in rows]
        self.assertCountEqual(packages, pins)

    def test_cross_check_pins_and_notices(self):
        import json
        import tomllib

        extras = tomllib.loads(read('pyproject.toml'))['project']['optional-dependencies']['verify']
        pins = {}
        for system in ('windows-x64', 'macos-arm64'):
            lock = read(f'bootstrap/{system}-verify.lock')
            pins[system] = dict(re.findall(r'^([\w.-]+)==([^\s\\]+)', lock, flags=re.MULTILINE))
            requested = re.findall(r'^# [^\n]+ \(requested\)\n([\w.-]+)==([^\s\\]+)', lock, flags=re.MULTILINE)
            self.assertCountEqual(extras, [f'{name}=={version}' for name, version in requested])
            self.assertEqual(json.loads(read('references/verify.json'))['packages'], dict(requested))
        mac = pins['macos-arm64'].copy()
        self.assertIn('pymsym', mac)
        del mac['pymsym']
        self.assertEqual(mac, pins['windows-x64'])
        notices = read('THIRD-PARTY-NOTICES.md').split('## Packages installed for the optional cross-check\n')[1]
        rows = notices.split('| Package | Version |', 1)[1].split('\n\n', 1)[0].splitlines()[2:]
        packages = [tuple(cell.strip() for cell in row.split('|')[1:3]) for row in rows]
        self.assertCountEqual(packages, pins['windows-x64'].items() | pins['macos-arm64'].items())

    def test_cross_check_document_links(self):
        page = Path('docs/CROSS-CHECK.md')
        for link in re.findall(r'\]\(([^)]+)\)', read(page)):
            url = urlsplit(link)
            if not url.scheme and not url.netloc:
                self.assertTrue((ROOT / page.parent / unquote(url.path)).is_file(), link)

    def test_citation_keys_and_project_licence(self):
        fields = dict(re.findall(r'^([\w-]+):[ \t]*(.*)$', read('CITATION.cff'), flags=re.MULTILINE))
        required = {'cff-version', 'message', 'title', 'authors', 'license'}
        self.assertLessEqual(required, fields.keys())
        licence = fields['license'].strip().strip('\'"')
        self.assertEqual(licence, 'MIT')
        self.assertEqual(read('LICENSE').splitlines()[0], f'{licence} License')

    def test_computed_values_match_source_pages(self):
        sections = reference_sections()
        for example, (anchor, numbers) in EXAMPLES.items():
            source = f'examples/{example}/README.md'
            if example == 'diels-alder':
                source = 'docs/releases/2026-11-29-release-1.md'
            source_text = read(source)
            rows = sections[anchor].splitlines()
            computed = '\n'.join(row.split('|')[2] for row in rows if row.startswith('|'))
            for number in numbers:
                with self.subTest(source=source, number=number):
                    token = rf'(?<![\d.−-]){re.escape(number)}(?!\d|\.\d)'
                    self.assertRegex(computed, token)
                    self.assertRegex(source_text, token)


if __name__ == '__main__':
    unittest.main()
