"""Gaussian 16 inputs and native output evidence."""
import re

from .parser import parse

# Gaussian 16 stops in its input reader ("Wanted a floating point number as input.
# Found an integer") when a Cartesian coordinate is written without a decimal point.
# Seen on the first live ethylene pilot, 21 November 2026.
CARTESIAN = re.compile(rb'[A-Z][a-z]?(?: +-?[0-9]+\.[0-9]+){3}')


def render(kind, plan, protocol, geometry):
    if not geometry.strip() or any(not CARTESIAN.fullmatch(line) for line in geometry.splitlines()):
        raise ValueError('each geometry line needs an element and three coordinates with decimal points')
    from .inputs import make_input
    job = dict(kind={'minimum':'min', 'single_point':'sp'}[kind], species=plan['species'][0].get('id'),
               input=dict(type='parent'))
    rows = [line.split() for line in geometry.decode('ascii').splitlines()]
    species = dict(plan['species'][0], atoms=[r[0] for r in rows])
    return make_input(job, dict(plan, species=[species]), protocol, roles={}, rows=rows,
                      title='Ethylene pilot ' + kind)
