"""Generate per-user watcher definitions as data. No OS registration operations."""
import codecs
import getpass
import os
import plistlib
from pathlib import Path
import subprocess
from xml.etree import ElementTree as ET

from ..io import publish
from ..project import project_id


def generate(folder, project, executable, prefix=(), wake_file=None, lease_seconds=None, *, wake=False, max_running=None,
             no_notice=False):
    folder = Path(folder)
    project = Path(project).resolve()
    if not Path(executable).is_absolute():
        raise ValueError('watch definition requires an absolute launcher')
    args = [*map(str, prefix), 'watch', 'tick', '--project', str(project)]
    if no_notice:
        args.append('--no-notice')
    if wake_file:
        args.extend(['--wake-argv', str(Path(wake_file).resolve())])
    elif wake:
        args.append('--wake')
    if lease_seconds is not None:
        if lease_seconds <= 0:
            raise ValueError('launch lease must be positive')
        args.extend(['--lease-seconds', str(lease_seconds)])
    if max_running is not None:
        if type(max_running) != int or max_running < 0:
            raise ValueError('max-running must be a nonnegative integer')
        args.extend(['--max-running', str(max_running)])
    label = 'org.agentdft.watch.' + project_id(project)
    return write_files(folder, label, str(executable), args)


def write_files(folder, label, executable, args):
    """Write configuration for a supplied argument vector, including template placeholders."""
    task = ET.Element('Task', version='1.2', xmlns='http://schemas.microsoft.com/windows/2004/02/mit/task')
    user = os.environ.get('USERNAME') or getpass.getuser()
    if os.environ.get('USERDOMAIN'):
        user = os.environ['USERDOMAIN'] + '\\' + user
    triggers = ET.SubElement(task, 'Triggers')
    registration = ET.SubElement(triggers, 'RegistrationTrigger')
    logon = ET.SubElement(triggers, 'LogonTrigger')
    for trigger in (registration, logon):
        ET.SubElement(ET.SubElement(trigger, 'Repetition'), 'Interval').text = 'PT1M'
        ET.SubElement(trigger, 'Enabled').text = 'true'
    ET.SubElement(logon, 'UserId').text = user
    principal = ET.SubElement(ET.SubElement(task, 'Principals'), 'Principal', id='User')
    ET.SubElement(principal, 'UserId').text = user
    ET.SubElement(principal, 'LogonType').text = 'InteractiveToken'
    ET.SubElement(principal, 'RunLevel').text = 'LeastPrivilege'
    settings = ET.SubElement(task, 'Settings')
    ET.SubElement(settings, 'MultipleInstancesPolicy').text = 'IgnoreNew'
    for key, value in [('DisallowStartIfOnBatteries','false'), ('StopIfGoingOnBatteries','false'),
                       ('StartWhenAvailable','true'), ('Enabled','true'), ('ExecutionTimeLimit','PT30M')]:
        ET.SubElement(settings, key).text = value
    action = ET.SubElement(ET.SubElement(task, 'Actions', Context='User'), 'Exec')
    python = Path(executable)
    windowless = python.with_name('pythonw.exe')
    ET.SubElement(action, 'Command').text = str(windowless if python.name.lower() == 'python.exe' and windowless.is_file() else executable)
    ET.SubElement(action, 'Arguments').text = subprocess.list2cmdline(args)
    launch = {'Label': label, 'ProgramArguments': [str(executable), *args], 'StartInterval': 60, 'RunAtLoad': True}
    xml = '<?xml version="1.0" encoding="UTF-16"?>\n' + ET.tostring(task, encoding='unicode')
    publish(folder / 'watch-task.xml', codecs.BOM_UTF16_LE + xml.encode('utf-16-le'))
    publish(folder / 'watch-agent.plist', plistlib.dumps(launch))
    return {'files': ['watch-task.xml', 'watch-agent.plist'], 'registered': False}
