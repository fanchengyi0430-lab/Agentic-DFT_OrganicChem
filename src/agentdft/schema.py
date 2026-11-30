"""Validate the JSON Schema keywords used by the repository's plan and its local references."""
from functools import lru_cache
import json
import math
import re

from .io import DATA, read_json


@lru_cache(maxsize=None)
def _document(name):
    return read_json(DATA/'schemas'/name)


def issues(value, rule=None, document='plan.schema.json', place=''):
    if rule is None:
        rule = _document(document)
    if '$ref' in rule:
        name, _, fragment = rule['$ref'].partition('#')
        document = name or document
        target = _document(document)
        for token in fragment.split('/')[1:]:
            target = target[token]
        yield from issues(value,target,document,place)
        return
    kind = {dict:'object',list:'array',str:'string',int:'integer',float:'number',bool:'boolean',type(None):'null'}[type(value)]
    types = rule.get('type', [])
    if isinstance(types,str):
        types = [types]
    if types and kind not in types and not (kind == 'integer' and 'number' in types):
        yield place, 'expected ' + ' or '.join(types)
        return
    if 'const' in rule and (value != rule['const'] or type(value) != type(rule['const'])):
        yield place, 'expected ' + repr(rule['const'])
    if 'enum' in rule and not any(value == v and type(v) == type(value) for v in rule['enum']):
        yield place, 'expected one of ' + ', '.join(map(str,rule['enum']))
    if 'not' in rule and not list(issues(value,rule['not'],document,place)):
        yield place, 'excluded value'
    for key in ('anyOf','oneOf'):
        if key in rule:
            count = sum(not list(issues(value,r,document,place)) for r in rule[key])
            if not count or (key == 'oneOf' and count != 1):
                yield place, 'value does not match a permitted form'
    if kind == 'object':
        for key in rule.get('required', []):
            if key not in value:
                yield place+'/'+key, 'required field is missing'
        if len(value) < rule.get('minProperties',0):
            yield place, 'expected a nonempty object'
        for key, item in value.items():
            path = place+'/'+key.replace('~','~0').replace('/','~1')
            if 'propertyNames' in rule:
                yield from issues(key,rule['propertyNames'],document,path)
            sub = rule.get('properties',{}).get(key)
            if sub is None:
                sub = next((s for p,s in rule.get('patternProperties',{}).items() if re.search(p,key)),
                           rule.get('additionalProperties',True))
            if sub is False:
                yield path, 'unknown field'
            elif isinstance(sub,dict):
                yield from issues(item,sub,document,path)
    elif kind == 'array':
        if not rule.get('minItems',0) <= len(value) <= rule.get('maxItems',len(value)):
            yield place, 'invalid number of items'
        if rule.get('uniqueItems') and len(set(json.dumps(v,sort_keys=True) for v in value)) != len(value):
            yield place, 'repeated item'
        for i,item in enumerate(value):
            yield from issues(item,rule.get('items',{}),document,place+'/'+str(i))
    elif kind == 'string':
        if len(value) < rule.get('minLength',0) or ('pattern' in rule and not re.search(rule['pattern'],value)):
            yield place, 'invalid string'
    elif kind in ('integer','number'):
        if (kind == 'number' and not math.isfinite(value) or value < rule.get('minimum',value)
                or 'exclusiveMinimum' in rule and value <= rule['exclusiveMinimum']):
            yield place, 'number outside the allowed range'
