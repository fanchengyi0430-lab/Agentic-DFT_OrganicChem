"""Render verified levels, connected barriers and unresolved gaps from one reviewed table."""
from decimal import Decimal, InvalidOperation
from io import BytesIO
import json
import textwrap
from urllib.parse import quote

from ..io import digest, publish


DISPLACEMENT_LABEL = 'connected by displacement, not by IRC'


def end_name(ref):
    return 'displaced end' if ref.get('path_evidence') == 'displacement' else 'IRC end'


def review_digest(table):
    """Bind the original scientific table. IRC reference annotations describe those same levels."""
    excluded = {'review', 'zero_reference'}
    if isinstance(table.get('review'), str):
        excluded.update(('budget', 'reviewed_at', 'lead_decisions', 'verdict_history'))
    payload = {k: v for k, v in table.items() if k not in excluded}
    if 'steps' in payload:
        annotations = {'energy_reference', 'ts_passed', 'path_connected', 'missing_energy_reasons'}
        payload['steps'] = [{k:v for k,v in step.items() if k not in annotations or
                             (k == 'path_connected' and step.get('path_evidence') == 'displacement')}
                            for step in payload['steps']]
    if 'paths' in payload:
        payload['paths'] = [dict(path, highest_span={k:v for k,v in path['highest_span'].items() if k != 'energy_reference'})
                            if path.get('highest_span') else path for path in payload['paths']]
    return digest(json.dumps(payload, sort_keys=True, ensure_ascii=False, allow_nan=False,
                             separators=(',', ':')).encode('utf-8'))


def numeric(value):
    try:
        number = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError('invalid energy in reviewed table') from exc
    if not number.is_finite():
        raise ValueError('nonfinite table value')
    return number


def checked_paths(table, *, from_project=False):
    review = table.get('review')
    if not from_project and (not isinstance(review, dict) or review.get('status') != 'reviewed' or not review.get('decision')
            or review.get('table_sha256') != review_digest(table)):
        raise ValueError('reviewed table with matching fingerprint required')
    states = {s['id']: s for s in table['states']}
    steps = {s['id']: s for s in table['steps']}
    if not states or len(states) != len(table['states']) or len(steps) != len(table['steps']):
        raise ValueError('empty state list or duplicate table IDs')
    c = table['conventions']
    reference = c['reference_zero']
    if reference not in states or not c['units'] or numeric(c['temperature_k']) <= 0:
        raise ValueError('invalid diagram conventions')
    values = {}
    for key, s in states.items():
        if s['status'] == 'verified' and s.get('delta_g') is not None:
            values[key] = numeric(s['delta_g'])
        elif s['status'] not in ('unresolved','verified') or s.get('delta_g') is not None:
            raise ValueError('unsupported state status or quantitative unresolved state')
    if values and values.get(reference) != 0:
        raise ValueError('qualified table must share its declared zero')
    paths = table['paths']
    if not paths:
        if len(states) != 1 or steps:
            raise ValueError('ordered path required for a reaction table')
        paths = [dict(id='Single state', states=[reference], steps=[])]
    seen_states, seen_steps = set(), set()
    for p in paths:
        ids = p['states']
        if not ids or len(ids) != len(p['steps']) + 1 or any(i not in states for i in ids):
            raise ValueError('invalid ordered path')
        seen_states.update(ids)
        for a, b, step_id in zip(ids, ids[1:], p['steps']):
            step = steps[step_id]
            seen_steps.add(step_id)
            if (step['reactant'], step['product']) != (a, b):
                raise ValueError('path endpoints disagree with step')
            if step['status'] == 'unresolved':
                if step.get('ts') is not None or step.get('barrier') is not None:
                    raise ValueError('unresolved step carries a barrier')
            elif step['status'] == 'verified':
                t = step['ts']
                if from_project and not values:
                    seen_states.add(t)
                    continue
                if t not in values or a not in values or b not in values:
                    raise ValueError('missing qualified barrier lineage')
                seen_states.add(t)
                if not consistent(step['barrier'], values[t] - values[a]):
                    raise ValueError('barrier disagrees with reviewed state levels')
            else:
                raise ValueError('unknown step status')
            if a in values and b in values and not consistent(step['delta_g'], values[b] - values[a]):
                raise ValueError('step free energy disagrees with reviewed levels')
    if (not from_project and seen_states != set(states)) or seen_steps != set(steps):
        raise ValueError('unplaced table states or steps')
    return states, values, steps, paths


def consistent(value, calculated):
    from math import isclose
    return isclose(float(numeric(value)), float(calculated), abs_tol=1e-9)


def one_decimal(value):
    return f'{value:.1f}'.replace('-', '−')


def _state_name(state):
    return state.get('name') or state['id']


def _wrap_text(artist, renderer, width, *, whole_words=False):
    lines = []
    for line in artist.get_text().splitlines():
        count = max(1, len(line))
        while True:
            pieces = textwrap.wrap(line, width=count, break_long_words=not whole_words,
                                   break_on_hyphens=not whole_words) or ['']
            if whole_words and any(len(piece) > count for piece in pieces):
                # A single overlong word already has its own line. Split it there so its label stays attached.
                pieces = [chunk for piece in pieces for chunk in textwrap.wrap(piece, width=count, break_on_hyphens=False)]
            measured = max(renderer.get_text_width_height_descent(piece, artist.get_fontproperties(), False)[0]
                           for piece in pieces)
            if measured <= width or count == 1:
                break
            count = max(1, min(count - 1, int(count * width / measured)))
        lines.extend(pieces)
    wrapped = '\n'.join(lines)
    artist.set_text(wrapped.replace('\xa0', ' ') if whole_words else wrapped)


def _level(ax, x, state, values, renderer, width, *, below=False):
    key = state['id']
    name = _state_name(state).replace(' (lowest of ', '\n(lowest of ')
    if state['origin'] == 'agent-proposed':
        name += '\n(agent-proposed)'
    if key not in values:
        status = 'relative level unavailable' if state['status'] == 'verified' else 'unresolved'
        artist = ax.text(x, 0.45, name + '\n' + status, transform=ax.get_xaxis_transform(), ha='center')
        _wrap_text(artist, renderer, width)
        return
    y = float(values[key])
    ax.plot([x - .14, x + .14], [y, y], color='#2a78d6', linewidth=2.6, solid_capstyle='butt')
    harmonic = one_decimal(y)
    quasi = state.get('delta_gq')
    label = harmonic if quasi is None else harmonic + ' [' + one_decimal(quasi) + ']'
    artist = ax.annotate(name + '\n' + label, (x, y), xytext=(0, -7 if below else 7), textcoords='offset points',
                         ha='center', va='top' if below else 'bottom', fontsize=9)
    artist.set_in_layout(False)
    _wrap_text(artist, renderer, width)


def _path(ax, path, states, values, steps, renderer, offset=None):
    ids = path['states']
    axis_width = ax.get_window_extent(renderer).width
    level_width = axis_width * .8 / (len(ids) - .2)
    for x, key in enumerate(ids):
        _level(ax, x, states[key], values, renderer, level_width, below=bool(path['steps']))
    notes, spans = [], []
    complete = True
    for i, step_id in enumerate(path['steps']):
        step = steps[step_id]
        a, b = step['reactant'], step['product']
        labels = []
        if a in values and b in values:
            labels.append(f'ΔG\xa0{_state_name(states[a])} → {_state_name(states[b])} = {one_decimal(step["delta_g"])}')
        if step['status'] == 'unresolved':
            complete = False
            label = 'barrier unresolved'
            if step.get('ts_sought') is False and not step.get('closed') and a in values and b in values:
                ax.plot([i+.14,i+.86], [float(values[a]),float(values[b])], linestyle=(0,(4,3)), color='#52514e')
                label = 'no transition state sought'
            ax.text(i + .5, .45, label, transform=ax.get_xaxis_transform(),
                    ha='center', va='center', fontsize=9, color='#573d30')
        elif not values:
            complete = False
            ax.text(i+.5, .65, 'reference zero unresolved', transform=ax.get_xaxis_transform(), ha='center')
        else:
            t = step['ts']
            _level(ax, i + .5, states[t], values, renderer, level_width)
            for x1, x2, k1, k2 in [(i + .14, i + .36, a, t), (i + .64, i + .86, t, b)]:
                ax.plot([x1, x2], [float(values[k1]), float(values[k2])], linestyle=(0,(1,2)),
                        color='#526c76', gid=f'connection-{quote(path["id"], safe="")}-{i}-{k1}-{k2}')
            labels.append(f'ΔG‡\xa0{_state_name(states[a])} → {_state_name(states[t])} = {one_decimal(step["barrier"])}')
            for prior in ids[:i+1]:
                if prior in values:
                    spans.append((values[t] - values[prior], prior, t))
        if step.get('path_evidence') == 'displacement' and step.get('path_connected'):
            labels.append(DISPLACEMENT_LABEL)
        notes.extend(f'{step_id}   ' + label for label in labels)
    if complete and spans:
        span, start, end = max(spans, key=lambda item: item[0])
        notes.append(f'Highest\xa0forward\xa0span\xa0{_state_name(states[start])} → {_state_name(states[end])} = {one_decimal(span)}')
    if offset:
        notes.append(offset)
    ax.set_title(path['id'], loc='left', fontweight='bold', fontsize=11)
    xlabel = ax.set_xlabel('\n'.join(['Reaction coordinate', *notes]))
    _wrap_text(xlabel, renderer, axis_width, whole_words=True)
    ax.set_xlim(-.4, max(len(ids)-1, 0) + .4)
    ax.set_xticks([])
    ax.spines[['top', 'right']].set_visible(False)
    if values:
        ax.axhline(0, color='#888888', linewidth=.6, linestyle=':', zorder=0)
    else:
        ax.yaxis.set_visible(False)
        ax.spines['left'].set_visible(False)
    return xlabel.get_text().count('\n')


def _fit_level_labels(fig, renderer):
    """Reserve the measured label heights inside the shared energy axis."""
    from matplotlib.text import Annotation
    labels = [(ax, a) for ax in fig.axes for a in ax.texts if isinstance(a, Annotation)]
    if not labels:
        return
    # Include the offset from the level and a gap to the spine in physical units.
    gap = renderer.points_to_pixels(13)
    fig.get_layout_engine().execute(fig)
    pads = {side:max((a.get_window_extent(renderer).height + gap for ax,a in labels
                      if (a.get_va() == 'top') == side), default=0) for side in (True,False)}
    height = min(ax.bbox.height for ax in fig.axes)
    needed = sum(pads.values()) + renderer.points_to_pixels(50)
    if height < needed:
        fig.set_figheight(fig.get_figheight() + len(fig.axes)*(needed-height)/fig.dpi)
        fig.get_layout_engine().execute(fig)
        height = min(ax.bbox.height for ax in fig.axes)
    lo, hi = min(a.xy[1] for _,a in labels), max(a.xy[1] for _,a in labels)
    if lo == hi:
        lo, hi = fig.axes[0].get_ylim()
    scale = (hi-lo)/(height-sum(pads.values()))
    fig.axes[0].set_ylim(lo-scale*pads[True], hi+scale*pads[False])


def _irc_offset(ref):
    gap = ref['gap_kcal']
    if gap is None:
        return f'The {end_name(ref)} has no qualified energy.'
    if ref['chosen']['id'] == ref['irc_end']['id']:
        return f'The {end_name(ref)} is the zero (gap 0.00 kcal/mol).'
    return f"The {end_name(ref)} lies {abs(gap):.2f} kcal/mol {'below' if gap < 0 else 'above'} it."


def render(table, output, *, from_project=False):
    states, values, steps, paths = checked_paths(table, from_project=from_project)
    import matplotlib as mpl
    from matplotlib.figure import Figure

    c = table['conventions']
    with mpl.rc_context({'svg.fonttype': 'none', 'svg.hashsalt': 'agentdft', 'font.family': 'DejaVu Sans'}):
        width = max(7, 2.4 * max(len(p['states']) for p in paths))
        fig = Figure(figsize=(width, 3.4 * len(paths)), constrained_layout=True)
        proto = table.get('protocol', {})
        levels = [proto[k]['functional'] + '/' + proto[k]['basis'] for k in ('single_point','opt_freq') if k in proto]
        conditions = [f"{c['temperature_k']} K"]
        if 'pressure_atm' in c:
            conditions.append(f"{c['pressure_atm']} atm")
        zero = states[c['reference_zero']]
        heading = 'Free-energy profile relative to ' + _state_name(zero)
        lines = [heading]
        ref = table.get('zero_reference')
        offsets = {}
        if ref and ref['chosen']:
            for path in paths:
                if path['steps']:
                    start = steps[path['steps'][0]].get('energy_reference', {}).get('reactant')
                    if start and start['chosen'] == ref['chosen']:
                        offsets[path['id']] = start
        separate = len(offsets) > 1 and (ref['gap_kcal'] is None or
                                         any(side['irc_end'] != ref['irc_end'] for side in offsets.values()))
        if separate:
            lines.append(f"Zero is {ref['chosen']['name']}.")
        elif ref and ref['gap_kcal'] is not None:
            lines.append(f"Zero is {ref['chosen']['name']}. {_irc_offset(ref)}"
                         if ref['chosen']['id'] != ref['irc_end']['id'] else
                         f"Zero is {ref['chosen']['name']}, the {end_name(ref)} (gap 0.00 kcal/mol).")
        elif ref and ref['chosen'] and ('|' in ref['expression'] or ' + ' in ref['expression']):
            lines.append(f"Zero is {ref['chosen']['name']}. {_irc_offset(ref)}")
        lines += ['//'.join(levels), '   ·   '.join([*conditions,'harmonic [quasi-harmonic]'])]
        if c.get('standard_state'):
            lines.append(c['standard_state'])
        for comp in table.get('competitions', []):
            if comp['status'] == 'verified':
                lines.extend(f"{comp['lowest']} TS {b['difference']:.2f} kcal/mol below {b['label']} TS"
                             for b in comp['branches'] if b['label'] != comp['lowest'])
        if from_project:
            review = table.get('review')
            lines.append(review[:1].upper() + review[1:] if isinstance(review, str)
                         else 'Awaiting independent review')
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        renderer = FigureCanvasAgg(fig).get_renderer()
        title = fig.suptitle('\n'.join(filter(None, lines)))
        _wrap_text(title, renderer, fig.bbox.width * .94)
        axes = fig.subplots(len(paths), 1, sharey=True, squeeze=False)
        extra_lines = 0
        for i, path in enumerate(paths):
            ax = axes[i, 0]
            offset = _irc_offset(offsets[path['id']]) if separate and path['id'] in offsets else None
            extra_lines += _path(ax, path, states, values, steps, renderer, offset)
            if values:
                ax.set_ylabel(f'ΔG ({c["units"]})')
                ax.margins(y=.50 if path['steps'] else .30)
        fig.set_figheight(fig.get_figheight() + extra_lines * .20)
        _fit_level_labels(fig, renderer)
        if values and len(paths) > 1:
            # Shared panels can have ticks beyond the fitted range after reserving saddle-label space.
            axis = axes[0, 0]
            lo, hi = axis.get_ylim()
            axis.set_yticks([v for v in axis.get_yticks() if lo <= v <= hi])
        result = {'table_sha256':review_digest(table)}
        formats = [output.suffix[1:].lower()] if output.suffix else ['svg','png']
        for kind in formats:
            if kind not in ('svg','png'):
                raise ValueError('diagram format must be SVG or PNG')
            image = BytesIO()
            metadata = {'Date':None} if kind == 'svg' else {}
            fig.savefig(image, format=kind, dpi=200, metadata=metadata, facecolor='#fcfcfb')
            dest = output.with_suffix('.'+kind)
            publish(dest, image.getvalue())
            result[kind] = dest.name
    return result
