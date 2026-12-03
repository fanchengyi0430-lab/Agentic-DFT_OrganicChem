"""Manage one per-user scheduler registration for a project."""
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

from ..io import DATA, publish
from .definitions import generate


class RegistrationError(ValueError):
    def __init__(self, message, command, action='install'):
        super().__init__(message)
        self.command = command
        self.action = action


def run_scheduler(argv):
    return subprocess.run(argv,capture_output=True,text=True,errors='replace',stdin=subprocess.DEVNULL,
                          timeout=30,check=False,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))


def command_line(argv, platform):
    if platform!='win32':
        return shlex.join(argv)
    # Ordinary paths work in either Windows shell. Quote PowerShell metacharacters literally.
    return ' '.join(subprocess.list2cmdline([arg]) if re.fullmatch(r'[\w .:/\\-]+',arg) else
                    "'"+arg.replace("'","''")+"'" for arg in argv)


def registration(ctrl, action, *, platform=None, uid=None, home=None, wake=False, lease_seconds=None, max_running=None,
                 no_notice=False):
    platform = platform or sys.platform
    label = 'org.agentdft.watch.'+ctrl.project
    folder = ctrl.root/'watch'
    if platform == 'win32':
        commands = dict(install=['schtasks','/Create','/TN',label,'/XML',str(folder/'watch-task.xml')],
                        uninstall=['schtasks','/Delete','/TN',label,'/F'], status=['schtasks','/Query','/TN',label])
    elif platform == 'darwin':
        domain = 'gui/'+str(os.getuid() if uid is None else uid)
        plist = (home or Path.home())/'Library/LaunchAgents'/(label+'.plist')
        commands = dict(install=['launchctl','bootstrap',domain,str(plist)],
                        uninstall=['launchctl','bootout',domain+'/'+label], status=['launchctl','print',domain+'/'+label])
    else:
        if action=='status':
            return dict(task_name=label,registered='unknown')
        raise ValueError('watch registration requires Windows or macOS')
    argv = commands[action]
    if action=='install':
        generate(folder,ctrl.root,Path(sys.executable),('-B',DATA/'dft'),lease_seconds=lease_seconds,wake=wake,
                 max_running=max_running,no_notice=no_notice)
        if platform=='darwin':
            publish(plist,(folder/'watch-agent.plist').read_bytes())
    try:
        completed = run_scheduler(argv)
        message = (completed.stderr or completed.stdout).strip()
        absent = (platform=='darwin' and (completed.returncode==113 or 'could not find service' in message.lower() or 'no such process' in message.lower()) or
                  platform=='win32' and 'the system cannot find the file specified' in message.lower())
        if completed.returncode and not (action!='install' and absent):
            raise ValueError(message or f'{argv[0]} exited {completed.returncode}')
        registered = completed.returncode==0 and action!='uninstall'
        already_absent = action=='uninstall' and completed.returncode!=0
        if platform=='darwin' and action=='uninstall':
            try:
                plist.unlink(missing_ok=True)
            except OSError as exc:
                raise RegistrationError(str(exc),shlex.join(['rm','-f',str(plist)]),action) from None
    except RegistrationError:
        raise
    except (OSError,ValueError,subprocess.TimeoutExpired) as exc:
        if action!='status':
            command = command_line(argv,platform)
            if platform=='darwin' and action=='uninstall':
                command += ' && '+shlex.join(['rm','-f',str(plist)])
            raise RegistrationError(str(exc),command,action) from None
        registered = 'unknown'
        already_absent = False
    result = dict(task_name=label,registered=registered)
    if already_absent:
        result['already_absent'] = True
    return result
