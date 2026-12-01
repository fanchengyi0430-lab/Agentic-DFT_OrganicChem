"""Local structure commands. Each output directory is a complete new preparation."""
from pathlib import Path
import re
import shutil
from uuid import uuid4

from . import endpoint, survey, validate_reaction_mapping
from ..io import digest, encoded, read_json


def add_commands(commands):
    group = commands.add_parser('structures').add_subparsers(dest='action',required=True)
    survey_cmd = group.add_parser('survey')
    survey_cmd.add_argument('--cdxml',type=Path,required=True)
    for action in ('read','prepare'):
        cmd = group.add_parser(action)
        cmd.add_argument('--request',type=Path,required=True)
        cmd.add_argument('--output',type=Path,required=True)
    exact = group.add_parser('symmetrize')
    exact.add_argument('--xyz',type=Path,required=True)
    exact.add_argument('--output',type=Path,required=True)
    exact.add_argument('--tolerance',type=float,default=0.005)
    screen_cmd = group.add_parser('screen')
    screen_cmd.add_argument('--seed',required=True,type=Path)
    coords = screen_cmd.add_mutually_exclusive_group(required=True)
    coords.add_argument('--fchk',type=Path)
    coords.add_argument('--log',type=Path)
    screen_cmd.add_argument('--element-pair',nargs=2,action='append',default=[])
    screen_cmd.add_argument('--output',type=Path)


def structure_set(request,directory):
    molecules,records = {},{}
    for row in request['species']:
        key = row['id']
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]*',key) or key.casefold() in {k.casefold() for k in records}:
            raise ValueError('Invalid or duplicate species ID: '+key)
        molecules[key],records[key] = endpoint(row,directory)
    if not records:
        raise ValueError('No species requested')
    changes = [validate_reaction_mapping(molecules,s) for s in request.get('steps',[])]
    return molecules,records,changes


def execute(args):
    if args.action=='survey':
        return survey(args.cdxml)
    if args.action=='symmetrize':
        from ..conformers import read_xyz,write_xyz
        from ..conformers.symmetry import make_exact
        exists = f'{args.output.name} already exists. The output file is never overwritten.'
        if args.output.exists():
            raise FileExistsError(exists)
        raw = args.xyz.read_bytes()
        comment,elements,pos = read_xyz(raw)
        exact,record = make_exact(elements,pos,args.tolerance)
        if exact is None:
            raise ValueError(record)
        try:
            write_xyz(args.output,comment,elements,exact)
        except FileExistsError:
            raise FileExistsError(exists) from None
        return dict(record,input_sha256=digest(raw),output_sha256=digest(args.output.read_bytes()))
    if args.action=='screen':
        from ..conformers.screen import read_fchk,read_log,screen
        z,xyz = read_fchk(args.fchk) if args.fchk else read_log(args.log)
        result = screen(args.seed,z,xyz,args.element_pair)
        source = args.fchk or args.log
        result['fchk_sha256' if args.fchk else 'log_sha256'] = digest(source.read_bytes())
        if args.output:
            with args.output.open('xb') as stream:
                stream.write(encoded(result))
        return result
    request = read_json(args.request)
    molecules,records,changes = structure_set(request,args.request.parent)
    output = args.output
    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True,exist_ok=True)
    stage = output.parent/('.structures-'+uuid4().hex)
    stage.mkdir()
    try:
        if args.action=='read':
            from ..depict import markdown,read_back
            facts = []
            for key,mol in molecules.items():
                folder = stage/key
                folder.mkdir()
                annotations = [(s['id'],c) for s in request.get('steps',[]) if key in s['reactants']+s['products']
                               for c in s['changes']]
                facts.append(read_back(mol,records[key],folder,annotations))
            (stage/'readback.md').write_text(markdown(facts)+'\n',encoding='utf8',newline='\n')
            result = dict(species=[r['species'] for r in records.values()],reaction_changes=changes)
            (stage/'models.json').write_bytes(encoded(result))
        else:
            from ..conformers import prepare_3d
            result = {}
            for job in request.get('preparation',[dict(species=k) for k in molecules]):
                key = job['species']
                folder = stage/key
                folder.mkdir()
                result[key] = prepare_3d(job,molecules,records,folder)
        stage.rename(output)
    except BaseException:
        shutil.rmtree(stage)
        raise
    if args.action=='prepare':
        failed = [key for key,item in result.items() if item['selected'] is None]
        if failed:
            raise ValueError(f'No valid seed for {failed}. Candidate reviews saved in {output}')
    return dict(output=str(output),species=list(records) if args.action=='read' else result)
