import contextlib
import io
import json
import shutil
import stat
from pathlib import Path

from agentdft import cli
from agentdft.io import DATA, EXAMPLE, SIM_SITE, digest, read_json
from agentdft.project import initialize
from tests.support import ProjectCase


class PlanCheck(ProjectCase):
    def check(self, plan, site=None, rc=0):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(['plan','check','--file',str(plan),*(['--site',str(site)] if site else [])]),rc)
        response = json.loads(out.getvalue())
        self.assertEqual((response['schema'],response['ok']),(1,rc==0))
        return response['result']

    def test_examples_and_no_files_created(self):
        for path in (DATA/'examples').glob('*/plan.json'):
            with self.subTest(path=path):
                folder = self.root.parent/path.parent.name
                shutil.copytree(path.parent,folder)
                # The site comparison only accepts the repository's ethylene input.
                plan = path if path.parent==EXAMPLE else folder/'plan.json'
                site = folder/'rehearsal-site.toml' if path.parent!=EXAMPLE else SIM_SITE
                before = list(self.root.parent.rglob('*'))
                result = self.check(plan,site)
                self.assertEqual(before,list(self.root.parent.rglob('*')))
                self.assertEqual(result['errors'],[])
                self.assertEqual(result['plan_sha256'],digest(plan.read_bytes()))
                expected = ['guess','ts','irc_f','irc_r','ave_irc_min','pent_irc_min'] if path.parent.name=='ts-pilot' else []
                self.assertEqual(result['warnings'],[k+': no resource ceiling above the planned request, so this job cannot be repeated with more time or memory.' for k in expected])
                initialize(folder/'project',site,plan_path=plan)

    def test_gaussian_sources_are_pinned_evidence(self):
        folder = self.root.parent
        path = folder/'plan.json'
        sources = {'earlier.gjf': b'Input evidence\r\n', 'earlier.log': b'Output evidence\r\n'}
        plan = dict(read_json(EXAMPLE/'plan.json'), pilot='offline', structure_sources=list(sources))
        path.write_text(json.dumps(plan))
        shutil.copyfile(EXAMPLE/'ethylene.xyz', folder/'ethylene.xyz')
        for name, data in sources.items():
            (folder/name).write_bytes(data)
        self.assertTrue(self.check(path)['ok'])
        initialize(self.root, plan_path=path)
        packet = Path(self.command('review','packet','--plan')['packet'])
        files = {f['path']:f for f in read_json(packet/'manifest.json')['files']}
        for name, data in sources.items():
            target = 'plan/sources/'+name
            self.assertEqual(files[target], dict(path=target, size=len(data), sha256=digest(data)))
            self.assertEqual((packet/target).read_bytes(), data)
            self.assertFalse((packet/target).stat().st_mode & stat.S_IWUSR)
        with (folder/'earlier.log').open('ab') as stream:
            stream.truncate(64 * 1024 * 1024 + 1)
        errors = self.check(path, rc=2)['errors']
        self.assertIn('structure source exceeds 64 MiB: earlier.log.', [e['message'] for e in errors])
        path.write_text(json.dumps(dict(plan, structure_sources=['earlier.chk'])))
        self.assertIn('invalid structure source path.', [e['message'] for e in self.check(path, rc=2)['errors']])

    def test_errors_are_collected_and_init_agrees(self):
        folder = self.root.parent
        path = folder/'plan.json'
        shutil.copyfile(EXAMPLE/'ethylene.xyz',folder/'ethylene.xyz')
        base = dict(read_json(EXAMPLE/'plan.json'),pilot='offline')
        def faults(plan):
            plan['protocol_revision'] = 12345
            plan['jobs']['minimum']['species'] = 'missing'
            plan['structure_sources'] = ['absent.md']
        for change in (faults,lambda p:p.update(schema=2),lambda p:p.update(protocol_id='../outside'),
                       lambda p:p['jobs']['single_point'].update(parent='missing'),lambda p:p['resources'].update(cores=20),
                       lambda p:p['species'][0].update(multiplicity=3),lambda p:p['jobs']['minimum'].update(resource_ceiling={})):
            plan = json.loads(json.dumps(base))
            change(plan)
            path.write_text(json.dumps(plan),encoding='utf8')
            with self.subTest(change=change):
                before = list(folder.rglob('*'))
                checked = self.check(path,SIM_SITE,2)
                if change==faults:
                    self.assertEqual({e['place'] for e in checked['errors']},{'/protocol_revision','minimum','/structure_sources/0'})
                with self.assertRaises(ValueError):
                    initialize(self.root,SIM_SITE,plan_path=path)
                self.assertEqual(before,list(folder.rglob('*')))

    def test_independent_graph_errors_on_one_job(self):
        plan = dict(read_json(EXAMPLE/'plan.json'),pilot='offline')
        plan['jobs']['single_point'].update(species='missing',step='unknown',max_attempts=0)
        path = self.root.parent/'plan.json'
        path.write_text(json.dumps(plan),encoding='utf8')
        shutil.copyfile(EXAMPLE/'ethylene.xyz',self.root.parent/'ethylene.xyz')
        messages = [e['message'] for e in self.check(path,SIM_SITE,2)['errors'] if e['place']=='single_point']
        for phrase in ('species','step','attempt limit'):
            self.assertTrue(any(phrase in message for message in messages),messages)

    def test_warnings_and_site_margin(self):
        src = DATA/'examples/diels-alder'
        shutil.copytree(src,self.root)
        path = self.root/'plan.json'
        plan = read_json(path)
        plan['steps'][0]['rungs'][0]['core_seconds'] = 1
        plan['jobs']['cplx_irc_min']['max_attempts'] = 2
        plan['cap_core_hours'] = 60
        path.write_text(json.dumps(plan),encoding='utf8')
        site = self.root/'rehearsal-site.toml'
        with site.open('a') as f:
            f.write('\novertime_seconds = 60\n')
        checked = self.check(path,site)
        bare = self.check(path)
        self.assertGreater(checked['estimate_core_hours'],bare['estimate_core_hours'])
        self.assertEqual(bare['estimate_basis'],'planned limits alone')
        self.assertTrue(any('rung 1' in w for w in checked['warnings']))
        self.assertTrue(any('follow-the-mode repair twice; the plan allows 2 attempts.' in w for w in checked['warnings']))
        self.assertTrue(any('repeats may not fit.' in w for w in checked['warnings']))
        for job in plan['jobs'].values():
            job.pop('rung',None)
        path.write_text(json.dumps(plan),encoding='utf8')
        self.assertIn('diels_alder: the search jobs carry no rung.',self.check(path,site)['warnings'])
