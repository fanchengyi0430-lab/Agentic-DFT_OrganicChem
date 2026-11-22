"""Scientific checks awaiting an authored rule and evaluator."""
from . import verdict


def _unavailable(kind):
    return dict(verdict(kind, 'ERROR', ['rule_not_authored']),
                detail=f'{kind} gate not implemented (spec §7)')


def spin(evidence):
    """Evaluate spin evidence when the open-shell rule is authored."""
    return _unavailable('spin')
