"""Supporting information assembled from the qualified structures in report order."""
import csv
import io
from ..energy.diagram import DISPLACEMENT_LABEL
from ..energy.pathway import FIELDS, H2K, difference, expression_name, resolve, terms


def names(values):
    return ', '.join(values[:-1])+' and '+values[-1] if len(values)>1 else values[0]


def methods(table, records, ref):
    atoms = any(s.get('frequency_kind')=='atom' for s in table['states'])
    if not records:
        return 'No structures qualified.'+(' '+ref['methods']['one_atom'] if atoms else ''), []
    text, citations = ref['methods'],ref['citations']
    p,c = table['protocol'],table['conventions']
    sentences, refs = [], []
    def cite(items):
        numbers = []
        for item in items:
            if item not in refs:
                refs.append(item)
            numbers.append(str(refs.index(item)+1))
        return ' ['+', '.join(numbers)+']'
    def say(sentence, subset, population=records):
        if subset:
            if len(subset) != len(population):
                sentence = 'For '+names([r['state']['name'] for r in subset])+', '+sentence[0].lower()+sentence[1:]
            sentences.append(sentence)
    revisions = {}
    for r in records:
        for version in r['revisions']:
            revisions.setdefault(version,[]).append(r)
    citation = next((r['citation'] for r in records if r['citation']),None)
    for revision,subset in revisions.items():
        marker = cite([citation or citations['gaussian'].format(revision=revision)])
        say(text['gaussian'].replace(' [1]',marker).format(revision=revision),subset)
    cited_methods = set()
    def level(key):
        f,b = p[key]['functional'],p[key]['basis']
        if f not in cited_methods:
            cited_methods.add(f)
            f += cite(p['citations']) if p['citations'] else ''
        items = list(citations['basis'].get(b,[citations['missing_basis'].format(basis=b)]))
        if b in citations['third_period'] and any(set(r['species']['atoms']) & set('Na Mg Al Si P S Cl Ar'.split()) for r in records):
            items.append(citations['third_period'][b])
        return f,b+cite(items)
    molecules = [r for r in records if r['kind']!='atom']
    f,b = level('opt_freq') if molecules else ('','')
    geometry = text['geometry']
    if p['solvent']['model']:
        geometry = geometry.replace('in the gas phase',text['solvent'].format(model=p['solvent']['model'],solvent=p['solvent']['name']))
    for grid in (p['grid'], 'SuperFine'):
        subset = [r for r in molecules if ('SuperFine' in r['state'].get('recovery_grid','')) == (grid == 'SuperFine')]
        say(geometry.format(functional=f,basis=b,grid=grid),subset)
    for r in molecules:
        if grid_note := r['state'].get('recovery_grid'):
            if 'SuperFine' in grid_note:
                grid_note += ' with the second-derivative grid set to UltraFine'
            sentences.append(f"{r['state']['name']} — {grid_note}.")
    radicals = [r for r in records if r['species'].get('multiplicity',1)>1]
    if radicals and 'unrestricted' in text:
        measured = [r for r in radicals if r['state'].get('s2_before') is not None]
        for expected in sorted({r['state']['s2_expected'] for r in measured}):
            group = [r for r in measured if r['state']['s2_expected']==expected]
            maximum = max(r['state']['s2_before'] for r in group)
            say(text['unrestricted'].format(max_s2=f'{maximum:.3f}',expected=f'{expected:.3f}'),group)
        say(text['stability'],[r for r in radicals if r['state']['stability']['status']=='PASS'])
    say(text['tight'],[r for r in records if r['tight']])
    minima = [r for r in records if r['kind']=='minimum']
    saddles = [r for r in records if r['kind']=='transition state']
    if minima:
        sentences.append(text['minimum'])
    if saddles:
        sentences.append(text['ts'])
    connected = [r for r in saddles if r['connected']]
    if connected:
        say(text['irc'].replace(' [4]',cite(citations['irc'])),connected,saddles)
    for step in table.get('steps', []):
        if step.get('path_evidence') == 'displacement' and step.get('path_connected'):
            sentences.append(text['displacement'].replace(' [n]', cite([citations['displacement']])).format(step=step['id']))
    followed = [r['state']['name'] for r in minima if r['state'].get('followed_imaginary_cm1')
                and not r['state'].get('recovery_grid')]
    if followed:
        sentences.append(text['followed'].format(names=names(followed)))
    f,b = level('single_point')
    sentences.append(text['electronic'].format(sp_functional=f,sp_basis=b))
    say(text['thermal'].format(temperature=c['temperature_k'],pressure=c['pressure_atm']),molecules)
    if atoms:
        sentences.append(text['one_atom'])
    if c.get('standard_state'):
        sentences.append(c['standard_state'])
    quasi = [r for r in molecules if r['state'].get('gq') is not None]
    if quasi:
        say(text['quasi'].replace(' [5]',cite([citations['quasi']])).format(reference_frequency=c['reference_frequency_cm1']),quasi)
    exprs = [s['id'] for s in table['states']] + [d[k] for d in table['differences'] for k in ('from','to')]
    states = {s['id']:s for s in table['states']}
    if any(len(g)>1 and resolve(states,'|'.join(g)) for e in exprs for g in terms(e)):
        sentences.append(text['shapes'])
    sentences.append(text['no_dispersion'] if p['dispersion']=='no added empirical dispersion' else text['dispersion'].format(**p))
    return ' '.join(sentences),refs


def csv_text(rows):
    buf = io.StringIO(newline='')
    csv.writer(buf,lineterminator='\n').writerows(rows)
    return buf.getvalue()


def md_row(values):
    return '| '+' | '.join(str(v).replace('|','\\|').replace('\n',' ') if v is not None else '' for v in values)+' |'


def md_table(header, rows):
    return [md_row(header),md_row(['---']*len(header)),*(md_row(row) for row in rows)]


def relative_energies(table):
    states = {s['id']:s for s in table['states']}
    zero = table['conventions']['reference_zero']
    ref = states[zero]
    headers = ['ΔE','ΔH','ΔG harmonic','ΔG quasi-harmonic']
    def values(row):
        return [f"{row['delta_'+k]:.2f}" if row['delta_'+k] is not None else '' for k in FIELDS]
    rows = []
    for state in states.values():
        if state['status']!='verified':
            continue
        for k in FIELDS:
            delta = state['delta_'+k]
            if delta is not None and delta != (state[k]-ref[k])*H2K:
                raise ValueError('SI relative energy disagrees with reviewed table: '+state['id'])
        rows.append([expression_name(states,state['id']),*values(state)])
    lines = [f'Relative energies (kcal/mol). Reference zero {expression_name(states,zero)}.', '',
             *md_table(['State',*headers],rows)]
    if ref['status']=='unresolved':
        lines.extend(['',f"The relative columns are blank because the reference zero ({expression_name(states,zero)}) is unresolved."])
    rows = []
    for d in table['differences']:
        if d['delta_g'] is None:
            continue
        calculated = difference(states,d)
        if any(calculated['delta_'+k]!=d['delta_'+k] for k in FIELDS):
            raise ValueError('SI difference disagrees with reviewed table: '+d['name'])
        rows.append([d['name']+(' ('+d['note']+')' if d.get('note') else ''),expression_name(states,d['from']),expression_name(states,d['to']),*values(d),d.get('path_label', d['status']) if d['status']=='verified' else d['status']])
    if rows:
        lines.extend(['',*md_table(['Difference','From','To',*headers,'Status'],rows)])
    return lines


def supporting_information(table, records, ref, title, date, omitted, evidence):
    paragraph,refs = methods(table,records,ref)
    lines = ['# Supporting information: computational details','',title,'',date,'',table['review'],'','## Computational methods','',paragraph,
             '','## References','',*[f'{i}. {v}' for i,v in enumerate(refs,1)],'','## Energies','',
             'Absolute energies and corrections in hartree. Frequencies in cm⁻¹.','']
    header = ['structure','kind','electronic_energy','zero_point_correction','enthalpy_correction','gibbs_correction',
              'enthalpy','gibbs_energy','quasi_harmonic_gibbs_energy','imaginary_frequency_count','imaginary_frequency_cm1']
    spin_column = any(r['species'].get('multiplicity',1)>1 for r in records)
    if spin_column:
        header.append('s2_before')
    energies, freq, xyz, coordinates = [], [['structure','mode','frequency_cm1']], [], []
    for r in records:
        s = r['state']
        n = s['name']
        imaginary = r['imaginary']
        energies.append([n,r['kind'],r['e_printed'],*r['corrections'],s['h'],s['g'],s['gq'],len(imaginary),
                         f'{imaginary[0]:.1f}' if imaginary else ''])
        if spin_column:
            energies[-1].append(f"{s['s2_before']:.3f}" if s.get('s2_before') is not None else '')
        freq.extend([n,i,f] for i,f in enumerate(r['frequencies'],1))
        atoms = [' '.join([row[0],*(f'{float(x):.6f}' for x in row[1:])]) for row in r['geometry']]
        charge,m = r['species']['charge'],r['species']['multiplicity']
        xyz.extend([str(len(atoms)),f"{n} | charge {charge} multiplicity {m} | E = {r['e_printed']} hartree | G = {s['g']:.6f} hartree | imaginary frequencies {len(imaginary)}",*atoms])
        real = sorted(f for f in r['frequencies'] if f>0)[:3]
        coordinates.extend(['### '+n,'',f"Charge {charge}, multiplicity {m}, point group {r['group']}, rotational symmetry number {r['symmetry']}.",
                            'Single atom. Thermal terms computed from ideal-gas translation.' if r['kind']=='atom' else
                            'Lowest real frequencies (cm⁻¹): '+', '.join(f'{f:.1f}' for f in real)+'.','','```text',*atoms,'```',''])
    lines.extend(md_table(['Structure','Kind','E (single point)','Zero-point correction','Thermal correction to H','Thermal correction to G',
                           'H','G','Quasi-harmonic G','Imaginary frequencies','Imaginary frequency (cm⁻¹)'] + (['S²'] if spin_column else []),
                          # Sums carry the six decimals of the printed thermal corrections; energies.csv keeps every digit.
                          [[*e[:6],*('' if v is None else f'{v:.6f}' for v in e[6:9]),*e[9:]] for e in energies]))
    if records:
        lines.extend(['',*relative_energies(table)])
        for step in table.get('steps', []):
            if step.get('path_evidence') == 'displacement' and step.get('path_connected'):
                lines.extend(['', f"{step['id']} — {DISPLACEMENT_LABEL}."])
    lines.extend(['','## Cartesian coordinates','',*coordinates,*omitted])
    if table.get('reviewed_at'):
        lines.append(f'Generated from the reviewed energy table of {date}. File fingerprints and the checks behind every number are in evidence.csv.')
    else:
        lines.append('Table review status: '+table['review']+'. File fingerprints and the checks behind every number are in evidence.csv.')
    return {'si/supporting-information.md':'\n'.join(lines)+'\n','si/energies.csv':csv_text([header,*energies]),
            'si/frequencies.csv':csv_text(freq),'si/coordinates.xyz':''.join(x+'\n' for x in xyz),
            'si/evidence.csv':csv_text([['structure','job','attempt','log_sha256','verdict','gate','review_answers'],*evidence])}
