"""Per-execution-step spin evidence for a planned open-shell species."""
from decimal import Decimal


def spin(gate, links, multiplicity, rule, direction=None):
    s = Decimal(multiplicity - 1) / 2
    expected = s * (s + 1)
    tolerance = Decimal(str(rule['max_relative_deviation']))
    limit = dict(expected=float(expected), max_relative_deviation=float(tolerance))
    for step, link in enumerate(links, 1):
        observation = link.get('spin_before') or link.get('spin_expectation')
        if not observation and rule['revision']>=2 and not link.get('normal') and 'energy' not in link:
            continue
        evidence = dict(step=step, **(observation or dict(value=None, line=None)))
        if direction is not None:
            evidence['attempt'] = direction
        ok = observation and abs(Decimal(str(observation['value'])) - expected) <= expected * tolerance
        if rule['revision']>=2 and direction is None:
            gate.rec['measurements'].update(s2_before=evidence['value'],s2_expected=float(expected),
                                            s2_limit=float(expected*(1+tolerance)))
        gate.check('spin contamination', ok, evidence, limit,
                   rule['failure_reason'] if observation else rule['missing_reason'],
                   rule['on_failure'] if observation else rule['on_missing'])


def density_rows(link, species):
    rows = link.get('spin_densities',[])
    if [r['element'] for r in rows]!=species['atoms']:
        return []
    labels = species.get('atom_ids')
    return [dict(r,map=label) for r,label in zip(rows,labels,strict=True)] if labels else rows


def spin_density(gate, link, species, rule, minimum):
    rows = density_rows(link,species)
    m = gate.rec['measurements']
    m['largest_spin_densities'] = sorted(rows,key=lambda r:-r['density'])[:3]
    centres = species.get('radical_centres',[])
    if minimum and centres:
        labels = set(map(str,centres))
        value = sum(Decimal(str(r['density'])) for r in rows if str(r.get('map',r['atom'])) in labels) if rows else None
        limit = Decimal(str(rule['min_sum_per_unpaired_electron'])) * (species['multiplicity']-1)
        ok = value is not None and value >= limit
        m['spin_location'] = dict(centres=centres,sum=float(value) if rows else None,passed=ok)
        gate.check('spin location',ok,m['spin_location'],float(limit),
                   rule['failure_reason'] if rows else rule['missing_reason'],
                   rule['on_failure'] if rows else rule['on_missing'])
