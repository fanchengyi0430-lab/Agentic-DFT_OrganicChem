"""JSON command interface, shared by the source launcher and installed dft."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys

from .controller import Controller, WATCHER_ONLY
from .controller.questions import CHOICE_GUIDANCE
from .io import SIM_SITE
from .ledger import require_attended_review, unattended
from .project import initialize, approve, check_plan
from .site.onboarding import onboard, named
from .transport.ssh import SshTransport
from .report import write
from .site import load
from .transport.simulated import FAULTS
from .watch import acknowledge, tick
from .watch.definitions import generate
from .watch.registration import registration, RegistrationError


class Parser(argparse.ArgumentParser):
    def error(self, message):
        if message.startswith('the following arguments are required:') and '--choice-file' in message:
            message += '. ' + CHOICE_GUIDANCE
        raise ValueError(message)


def parser():
    top = Parser(prog='dft')
    commands = top.add_subparsers(dest='command', required=True)

    from .intake.commands import add_commands
    add_commands(commands)
    dev = commands.add_parser('dev', help='tools for maintainers', description='Tools for maintainers.')
    scrub = dev.add_subparsers(dest='action', required=True).add_parser('scrub', help='check for private data')
    scrub.add_argument('--terms', type=Path, required=True)
    scrub.add_argument('--history', action='store_true')

    def action(group, name):
        p = group.add_parser(name)
        p.add_argument('--project', type=Path, default=Path('.'))
        return p

    project = commands.add_parser('project').add_subparsers(dest='action', required=True)
    init = action(project, 'init')
    init.add_argument('--replay-dir', type=Path)
    init.add_argument('--plan', type=Path, dest='plan_file')
    init.add_argument('--site', help='private site alias or rehearsal TOML path')
    init.add_argument('--large-file-bytes', type=int)
    init.add_argument('--no-archive-raw', action='store_true')
    init.add_argument('--cap-core-seconds', type=int)
    site = commands.add_parser('site').add_subparsers(dest='action', required=True)
    setup = site.add_parser('onboard')
    setup.add_argument('--site', required=True)
    setup.add_argument('--file', required=True, type=Path)
    plan = commands.add_parser('plan').add_subparsers(dest='action', required=True)
    check = plan.add_parser('check')
    check.add_argument('--file',required=True,type=Path)
    check.add_argument('--site')
    gate = action(commands.add_parser('gate').add_subparsers(dest='action',required=True),'check')
    gate.add_argument('--attempt',required=True)
    gate.add_argument('--rules',choices=('pinned','current'),default='pinned')
    consent = action(plan, 'approve')
    consent.add_argument('--user-confirmation-file', required=True, type=Path)
    consent.add_argument('--cap-core-hours', type=float, required=True)
    site.add_parser('validate').add_argument('--file', required=True, type=Path)
    sessions = commands.add_parser('session').add_subparsers(dest='action', required=True)
    for name in ('open', 'status', 'close'):
        sessions.add_parser(name).add_argument('--site', required=True)
    cluster = commands.add_parser('cluster').add_subparsers(dest='action', required=True)
    action(cluster, 'preflight').add_argument('--site')
    sub = action(cluster, 'submit')
    sub.add_argument('--task', '--job', required=True)
    sub.add_argument('--fault', action='append', choices=sorted(FAULTS), default=[])
    for name in ('status', 'collect', 'cancel'):
        p = action(cluster, name)
        p.add_argument('--attempt', required=True)
        if name == 'cancel':
            p.add_argument('--reason', required=True)
    sim = commands.add_parser('sim').add_subparsers(dest='action', required=True)
    action(sim, 'advance').add_argument('--seconds', type=int, required=True)
    decide = action(commands, 'decide')
    decide.add_argument('--recovery-file', type=Path, help='recipe, named step or changed resources as JSON')
    decide.add_argument('--attempt', required=True)
    decide.add_argument('--verdict', required=True, choices=['minimum', 'single_point', 'constrained','transition_state','irc','scan','stability','comparison'])
    decide.add_argument('--kind', required=True, choices=['retry', 'close', 'explained-difference'])
    decide.add_argument('--reason-file', required=True, type=Path)
    action(commands, 'next')
    action(commands, 'status')
    questions = commands.add_parser('escalation').add_subparsers(dest='action', required=True)
    opening = action(questions, 'open')
    opening.add_argument('--kind', required=True, choices=['chemistry'])
    opening.add_argument('--job', action='append', required=True)
    opening.add_argument('--found-file', type=Path, required=True)
    opening.add_argument('--choice-file', type=Path, action='append', required=True,
                         help='A choice and its cost in core-hours. ' + CHOICE_GUIDANCE)
    action(questions, 'show').add_argument('--id', type=int, required=True)
    answer = action(questions, 'answer')
    answer.add_argument('--id', type=int, required=True)
    answer.add_argument('--user-confirmation-file', type=Path, required=True)
    search = commands.add_parser('search').add_subparsers(dest='action', required=True)
    advance = action(search, 'advance')
    advance.add_argument('--step', required=True)
    advance.add_argument('--rung', type=int, required=True)
    advance.add_argument('--because', required=True, choices=['exhausted','not-applicable','no-reason-to-continue'])
    advance.add_argument('--reason-file', type=Path, required=True)
    jobs = commands.add_parser('job').add_subparsers(dest='action', required=True)
    action(jobs, 'show').add_argument('--job', required=True)
    review = action(jobs, 'review')
    review.add_argument('--job', required=True)
    review.add_argument('--reason-file', type=Path, required=True)
    assess = action(jobs, 'assess')
    assess.add_argument('--step', required=True)
    assess.add_argument('--reason-file', type=Path, required=True)
    select = action(jobs, 'select-point')
    select.add_argument('--job', required=True)
    select.add_argument('--point', type=int, required=True)
    select.add_argument('--reason-file', type=Path, required=True)
    reviews = commands.add_parser('review').add_subparsers(dest='action', required=True)
    close = action(reviews, 'close')
    close.description = "Close jobs as the lead after a reviewer's checkpoint objection."
    close.add_argument('--job', action='append', required=True, help='blocked checkpoint job (repeat for more jobs)')
    close.add_argument('--reason-file', required=True, type=Path, help='written reason the objection cannot be repaired')
    packet = action(reviews, 'packet').add_mutually_exclusive_group(required=True)
    packet.add_argument('--plan', action='store_true')
    packet.add_argument('--table', action='store_true')
    packet.add_argument('--job', action='append')
    run = action(reviews, 'run')
    run.add_argument('--timeout-seconds', type=int, default=1800)
    record = action(reviews, 'record')
    record.add_argument('--answer-file', type=Path, required=True)
    agent = commands.add_parser('agent').add_subparsers(dest='action', required=True)
    configure = agent.add_parser('configure')
    configure.add_argument('--argv-file', type=Path, required=True)
    agent.add_parser('show')
    check = agent.add_parser('check')
    check.add_argument('--try', dest='trial', action='store_true')
    check.add_argument('--timeout-seconds', type=int, default=600)
    for p in (configure, check):
        p.add_argument('--role', choices=('lead','reviewer'), required=True)
    wake = action(agent, 'wake')
    run.add_argument('--agent-argv', type=Path)
    wake.add_argument('--agent-argv', type=Path)
    target = run.add_mutually_exclusive_group(required=True)
    target.add_argument('--request', type=int)
    target.add_argument('--packet', type=Path)
    for p in (wake, record):
        p.add_argument('--packet', type=Path, required=True)
    energies = action(commands, 'energies')
    energies.add_argument('--cross-check', action='store_true',
                          help='also compare the table with cclib and GoodVibes (optional packages; see docs/CROSS-CHECK.md)')
    table_review = action(commands, 'review-table')
    table_review.add_argument('--answer', required=True, choices=('agree', 'disagree', 'cannot-tell'))
    table_review.add_argument('--reason-file', type=Path, required=True)
    report = action(commands, 'report')
    for flag in ('--si','--structures','--plain-decisions'):
        report.add_argument(flag, action='store_true')
    diagram = commands.add_parser('diagram')
    source = diagram.add_mutually_exclusive_group(required=True)
    source.add_argument('--project', type=Path)
    source.add_argument('--table', type=Path)
    diagram.add_argument('--output', type=Path)
    action(commands, 'budget')
    action(commands, 'resume')
    watch = commands.add_parser('watch').add_subparsers(dest='action', required=True)
    tick = action(watch, 'tick')
    tick.add_argument('--lease-seconds', type=int, default=3600)
    ack = action(watch, 'ack')
    ack.add_argument('--event', type=int, action='append', required=True)
    ack.add_argument('--token', required=True)
    ack.add_argument('--handoff', required=True)
    defs = action(watch, 'definitions')
    defs.add_argument('--output', type=Path, required=True)
    defs.add_argument('--executable', type=Path, required=True)
    defs.add_argument('--prefix', action='append', default=[])
    install = action(watch,'install')
    for p in (install, defs, tick):
        p.add_argument('--no-notice', action='store_true', help='turn off desktop notices for open questions')
    install.add_argument('--lease-seconds',type=int)
    install.add_argument('--wake',action='store_true')
    install.add_argument('--max-running',type=int)
    action(watch,'uninstall')
    action(watch,'status')
    for p in (defs, tick):
        p.add_argument('--max-running', type=int)
        delivery = p.add_mutually_exclusive_group()
        delivery.add_argument('--wake-argv', type=Path)
        delivery.add_argument('--wake', action='store_true')
    defs.add_argument('--lease-seconds', type=int)
    return top


def dispatch(a):
    action = getattr(a, 'action', None)
    if a.command == 'dev':
        from .scrub import scrub
        return scrub(a.terms, a.history)
    if unattended():
        if (a.command, action) == ('escalation','answer'):
            raise ValueError("an unattended lead cannot record the user's answer")
        if (a.command,action) == ('plan','approve'):
            raise ValueError("Plan approval is the user's; an unattended lead cannot record it.")
        if (a.command in ('session','site','project','sim') or
                (a.command == 'cluster' and action != 'submit') or (a.command == 'watch' and action in ('tick','install','uninstall')) or
                (a.command == 'agent' and (action == 'wake' or (action == 'check' and a.trial))) or
                (a.command == 'review' and action == 'run' and a.request is not None)):
            raise ValueError(WATCHER_ONLY)
    if a.command == 'watch' and action == 'tick':
        return tick(a.project, configured_lead=a.wake, lease_seconds=a.lease_seconds, max_running=a.max_running,
                    wake_file=a.wake_argv, no_notice=a.no_notice)
    if a.command == 'review' and action == 'run' and a.request is not None:
        if a.agent_argv is not None or a.timeout_seconds != 1800:
            raise ValueError('a review request uses the configured reviewer and its fixed timeout')
        from .watch.requests import run_review
        return run_review(a.project, a.request)
    if a.command == 'review-table' or (a.command, getattr(a, 'action', None)) in (('job', 'review'), ('review', 'record')):
        require_attended_review()
    if a.command == 'structures':
        from .intake.commands import execute
        return execute(a)
    if a.command == 'agent' and a.action != 'wake':
        from .agent.config import check, configure, show
        if a.action == 'configure':
            return configure(a.role, a.argv_file)
        if a.action == 'check':
            return check(a.role, a.trial, a.timeout_seconds)
        return show()
    if a.command == 'session':
        from .session import manage, open_broker
        site = named(a.site)
        return open_broker(site) if a.action == 'open' else manage(site, a.action)
    if a.command == 'diagram':
        from .energy.diagram import render
        if a.table:
            if not a.output:
                raise ValueError('an external table requires an output filename')
            return render(json.loads(a.table.read_bytes()), a.output)
        from .report import project_diagram
        return project_diagram(Controller(a.project),a.output)
    if (a.command,action)==('plan','check'):
        return check_plan(a.file,a.site)
    if a.command == 'gate':
        return Controller(a.project,readonly=True).check_gate(a.attempt,a.rules)
    if a.command == 'project':
        if a.site and not Path(a.site).is_file():
            return initialize(a.project, cap=a.cap_core_seconds, site_name=a.site,
                              large_file_bytes=a.large_file_bytes, archive_raw=not a.no_archive_raw, plan_path=a.plan_file, replay_dir=a.replay_dir)
        return initialize(a.project, a.site or SIM_SITE, a.cap_core_seconds,
                          large_file_bytes=a.large_file_bytes, archive_raw=not a.no_archive_raw, plan_path=a.plan_file, replay_dir=a.replay_dir)
    if a.command == 'site':
        if a.action == 'onboard':
            return onboard(a.site, a.file)
        return {'site': load(a.file)['id'], 'valid': True}
    if a.command == 'cluster' and a.action == 'preflight' and a.site:
        return SshTransport(named(a.site)).preflight()
    if a.command == 'energies':
        from .energy.pathway import export
        packages = None
        if a.cross_check:
            from .verify import load_packages
            packages = load_packages()
        return export(Controller(a.project), packages=packages)
    ctrl = Controller(a.project,readonly=True) if a.command=='watch' and action in ('status','install','uninstall') else Controller(a.project)
    if a.command == 'escalation':
        from .controller import questions
        if action == 'open':
            return questions.chemistry(ctrl,a.job,a.found_file.read_text(encoding='utf-8-sig'),
                                       [p.read_text(encoding='utf-8-sig') for p in a.choice_file])
        if action == 'show':
            return questions.show(ctrl,a.id)
        return questions.answer(ctrl,a.id,a.user_confirmation_file)
    if a.command == 'search':
        from .search import advance
        return advance(ctrl,a.step,a.rung,a.because,a.reason_file.read_text(encoding='utf-8-sig'))
    if a.command in ('next', 'status'):
        return ctrl.job_status(a.command == 'next')
    if a.command == 'job':
        if a.action == 'show':
            return ctrl.show_job(a.job)
        if a.action == 'assess':
            reason = a.reason_file.read_text(encoding='utf-8-sig')
            if not reason.strip() or a.step not in [s['id'] for s in ctrl.plan['steps']]:
                raise ValueError('a planned step and written assessment are required')
            with ctrl.ledger.transaction() as db:
                from .energy.pathway import project_table
                from .search import allowances, closures
                from .controller.questions import questions
                _, unresolved = closures(ctrl, db, allowances(ctrl, db), questions(ctrl, db))
                if a.step in unresolved:
                    if reason.splitlines()[0] not in ('LEAN: CONTINUE','LEAN: STOP'):
                        raise ValueError('the first line must be exactly LEAN: CONTINUE or LEAN: STOP')
                    question = 'Assess closed step'
                elif reason.splitlines()[0].startswith('LEAN:'):
                    raise ValueError('this step is not unresolved: write the note without a LEAN line')
                elif 'energy' in ctrl.plan or ctrl.plan.get('pilot') == 'ethylene':
                    table = project_table(ctrl, db)
                    step, = [s for s in table['steps'] if s['id'] == a.step]
                    question = 'Assess unresolved step' if step['status'] == 'unresolved' else 'Lead note on resolved step'
                else:
                    question = 'Assess unresolved step'
                decision = ctrl.ledger.decision(db, 'lead', question,
                    [ctrl.plan['id']], 'assess', reason.strip(), a.step, 'review on new evidence')
            return {'decision':decision}
        if a.action == 'select-point':
            return ctrl.select_scan_point(a.job, a.point, a.reason_file.read_text(encoding='utf-8-sig'))
        from .review import answer_text
        return ctrl.review_checkpoint(a.job, answer_text(a.reason_file.read_bytes()))
    if a.command == 'plan':
        return approve(ctrl, a.user_confirmation_file, a.cap_core_hours)
    if a.command == 'review':
        from .review import answer_text, build_packet, record
        if a.action == 'close':
            return ctrl.close_checkpoint(a.job, a.reason_file.read_text(encoding='utf-8-sig'))
        if a.action == 'packet':
            return build_packet(ctrl, 'plan' if a.plan else 'table' if a.table else 'job', a.job or [])
        if a.action == 'record':
            return record(ctrl, a.packet, answer_text(a.answer_file.read_bytes()))
        from .agent import invoke_reviewer
        return invoke_reviewer(ctrl, a.packet, a.agent_argv, a.timeout_seconds)
    if a.command == 'agent':
        from .agent import wake
        return wake(ctrl, a.packet, a.agent_argv)
    if a.command == 'resume':
        return tick(ctrl, inbox=True)
    if a.command == 'watch':
        if action=='install':
            return registration(ctrl,action,wake=a.wake,lease_seconds=a.lease_seconds,max_running=a.max_running,no_notice=a.no_notice)
        if action=='uninstall':
            return registration(ctrl,action)
        if action=='status':
            from .watch.status import status
            return status(ctrl,registration(ctrl,action))
        if a.action == 'ack':
            return acknowledge(ctrl, a.event, a.token, a.handoff)
        if a.action == 'definitions':
            return generate(a.output, a.project, a.executable, a.prefix, a.wake_argv, a.lease_seconds, wake=a.wake,
                            max_running=a.max_running, no_notice=a.no_notice)
    if a.command == 'sim':
        if ctrl.live:
            raise ValueError('simulation clock requires simulator')
        return {'clock_seconds': ctrl.transport.advance(a.seconds)}
    if a.command == 'decide':
        recovery = json.loads(a.recovery_file.read_bytes()) if a.recovery_file else None
        if a.kind == 'retry' and a.recovery_file and not isinstance(recovery, dict):
            raise ValueError('recovery selection must be a JSON object')
        return ctrl.decide(a.attempt, a.verdict, a.kind, a.reason_file.read_text(encoding='utf-8-sig'), recovery)
    if a.command == 'review-table':
        from .energy.pathway import review_table
        return review_table(ctrl, a.answer, a.reason_file.read_text(encoding='utf-8-sig'))
    if a.command == 'report':
        return write(ctrl, {k for k,on in [('si',a.si),('structure_images',a.structures),('plain_decisions',a.plain_decisions)] if on})
    if a.command == 'budget':
        return ctrl.budget()
    if a.action == 'preflight':
        return ctrl.preflight()
    if a.action == 'submit':
        return ctrl.submit(a.task, faults=a.fault)
    if a.action == 'cancel':
        return ctrl.cancel(a.attempt, a.reason)
    return ctrl.poll(a.attempt)


def main(argv=None):
    try:
        result = dispatch(parser().parse_args(argv))
        if isinstance(result,dict) and result.get('ok') is False and 'errors' in result:
            print(json.dumps(dict(schema=1,ok=False,result=result)))
            return 2
        if isinstance(result,str):  # The user copies confirmation lines directly from escalation show.
            print(result)
            return 0
        escalations = [r['escalation'] for r in [result, *result.get('observations', [])] if 'escalation' in r]
        if 'exit_code' in result and 'error' in result:
            escalations.append(result['error'])
        response = dict(schema=1, ok=not escalations, result=result)
        if escalations:
            response['error'] = escalations[0]
    except RegistrationError as exc:
        print(json.dumps(dict(schema=1,ok=False,error=str(exc))))
        print(('The watcher is still registered.' if exc.action=='uninstall' else 'The watcher is not registered.')+' Run this in your own terminal:')
        print(exc.command)
        return 3
    except (OSError, ValueError, KeyError, ImportError, sqlite3.Error, NotImplementedError) as exc:
        response = dict(schema=1, ok=False, error=str(exc))
    if sys.stdout is not None:
        print(json.dumps(response))
    return int(not response['ok'])
