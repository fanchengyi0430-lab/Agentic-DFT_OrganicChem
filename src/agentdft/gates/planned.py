"""Per-execution-step spin evidence for a planned open-shell species."""
from decimal import Decimal


def spin(gate, links, multiplicity, rule, direction=None):
    s = Decimal(multiplicity - 1) / 2
    expected = s * (s + 1)
    tolerance = Decimal(str(rule['max_relative_deviation']))
    limit = dict(expected=float(expected), max_relative_deviation=float(tolerance))
    for step, link in enumerate(links, 1):
        observation = link.get('spin_before') or link.get('spin_expectation')
        evidence = dict(step=step, **(observation or dict(value=None, line=None)))
        if direction is not None:
            evidence['attempt'] = direction
        ok = observation and abs(Decimal(str(observation['value'])) - expected) <= expected * tolerance
        gate.check('spin contamination', ok, evidence, limit,
                   rule['failure_reason'] if observation else rule['missing_reason'],
                   rule['on_failure'] if observation else rule['on_missing'])
