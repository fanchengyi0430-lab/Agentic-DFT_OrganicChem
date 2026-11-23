"""Generate per-user watcher definitions as data. No OS registration operations."""
import plistlib
from pathlib import Path
import subprocess
from xml.etree import ElementTree as ET

from ..io import publish
from ..project import project_id


def generate(folder, project, executable, prefix=(), wake_file=None, lease_seconds=None, *, wake=False):
    folder = Path(folder)
    project = Path(project).resolve()
    if not Path(executable).is_absolute():
        raise ValueError('watch definition requires an absolute launcher')
    args = [*map(str, prefix), 'watch', 'tick', '--project', str(project)]
    if wake_file:
        args.extend(['--wake-argv', str(Path(wake_file).resolve())])
    elif wake:
        args.append('--wake')
    if lease_seconds is not None:
        if lease_seconds <= 0:
            raise ValueError('launch lease must be positive')
        args.extend(['--lease-seconds', str(lease_seconds)])
    label = 'org.agentdft.watch.' + project_id(project)
    return write_files(folder, label, str(executable), args)


def write_files(folder, label, executable, args):
    """Write configuration for a supplied argument vector, including template placeholders."""
    task = ET.Element('Task', version='1.2', xmlns='http://schemas.microsoft.com/windows/2004/02/mit/task')
    trigger = ET.SubElement(ET.SubElement(task, 'Triggers'), 'LogonTrigger')
    ET.SubElement(ET.SubElement(trigger, 'Repetition'), 'Interval').text = 'PT1M'
    ET.SubElement(trigger, 'Enabled').text = 'true'
    principal = ET.SubElement(ET.SubElement(task, 'Principals'), 'Principal', id='User')
    ET.SubElement(principal, 'LogonType').text = 'InteractiveToken'
    settings = ET.SubElement(task, 'Settings')
    ET.SubElement(settings, 'MultipleInstancesPolicy').text = 'IgnoreNew'
    action = ET.SubElement(ET.SubElement(task, 'Actions', Context='User'), 'Exec')
    ET.SubElement(action, 'Command').text = str(executable)
    ET.SubElement(action, 'Arguments').text = subprocess.list2cmdline(args)
    launch = {'Label': label, 'ProgramArguments': [str(executable), *args], 'StartInterval': 60, 'RunAtLoad': True}
    publish(folder / 'watch-task.xml', ET.tostring(task, encoding='utf-8', xml_declaration=True))
    publish(folder / 'watch-agent.plist', plistlib.dumps(launch))
    return {'files': ['watch-task.xml', 'watch-agent.plist'], 'registered': False}
