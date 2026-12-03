"""A05 module-local schema. No Riot behavior or shared A00 contract is claimed."""
import argparse
import copy
import datetime as dt
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

SCHEMA = 'tft.patch-data.v1'
ENVELOPE = 'tft.patch-data.sealed.v1'
STATES = ('unknown', 'candidate', 'known', 'verified')
IDENTITY_KEYS = {'set', 'patch', 'build', 'mode', 'region'}
MAX = 1_000_000_000  # representation bound, not a game limit
RULES = {
    'roster': dict(name='text', cost='uint', shop_eligible='bool', trait_ids='refs:traits', ability_ids='refs:abilities'),
    'stars': dict(champion_id='ref:roster', star='positive', hp_m='positive', ad_m='uint', armor='int', mr='int', range_hex='positive', attack_speed_m='positive', mana_start_m='uint', mana_cap_m='uint', crit_bp='bp', crit_mult_bp='uint', ap_m='int'),
    'pool': dict(champion_id='ref:roster', copies='uint'),
    'levels': dict(level='positive', xp_to_next='uint', board_cap='uint'),
    'shop_odds': dict(level_id='ref:levels', costs='positive_list', odds_bp='bp_list'),
    'abilities': dict(name='text', champion_id='ref:roster', description='text'),
    'items': dict(name='text', category='text', recipe_ids='refs:items', description='text'),
    'traits': dict(name='text', thresholds='positive_list', description='text'),
    'augments': dict(name='text', tier='text', description='text'),
}
PARAM_SECTIONS = {'abilities', 'items', 'traits', 'augments'}
FIELD_KEYS = {'value', 'status', 'confidence_bp', 'source', 'locator', 'reason'}
SOURCE_KEYS = {'kind', 'identity', 'version', 'url', 'captured', 'rights', 'sha256'}
ID_RE = re.compile(r'[A-Za-z0-9_.:-]{1,160}\Z')
SHA_RE = re.compile(r'[0-9a-f]{64}\Z')
PARAM_RE = re.compile(r'param\.[A-Za-z0-9_.:-]{1,150}\Z')


class ValidationError(ValueError):
    pass


def check(condition, path, reason):
    if not condition:
        raise ValidationError(f'{path}: {reason}')


def exact_keys(obj, keys, path):
    check(type(obj) is dict and set(obj) == keys, path, 'missing or unexpected keys')


def text_value(x):
    return type(x) is str and bool(x.strip()) and len(x) <= 10000


def integer(x, lo=-MAX, hi=MAX):
    return type(x) is int and lo <= x <= hi


def valid_id(x):
    return type(x) is str and ID_RE.fullmatch(x) is not None


def sha(x):
    return type(x) is str and SHA_RE.fullmatch(x) is not None


def identity_valid(obj, path):
    exact_keys(obj, IDENTITY_KEYS, path)
    for key, val in obj.items():
        check(valid_id(val) and val.lower() not in {'latest', 'unknown', 'null', 'none'}, path+'/'+key, 'explicit pinned identifier required')


def check_source(s, identity, kind, path):
    exact_keys(s, SOURCE_KEYS, path)
    identity_valid(s['identity'], path+'/identity')
    check(s['identity'] == identity, path+'/identity', 'cross-patch identity mismatch')
    check(s['kind'] in ('synthetic', 'official', 'authorized', 'observation'), path, 'unsupported source kind')
    check((s['kind'] == 'synthetic') == (kind == 'synthetic'), path, 'real/synthetic source mismatch')
    for key in ('version', 'url', 'rights', 'captured'):
        check(text_value(s[key]), path+'/'+key, 'nonempty text required')
    check(s['version'].strip().lower() != 'latest', path, 'unversioned source')
    u = urlsplit(s['url'])
    check('latest' not in u.path.lower().split('/'), path, 'mutable latest URL rejected')
    check(not u.username and not u.password and not u.query and not u.fragment, path, 'no credentials, signed URL or fragment')
    check((u.scheme == 'https' and bool(u.hostname)) or (kind == 'synthetic' and u.scheme == 'urn'), path, 'HTTPS source URL required for real data')
    try:
        date = dt.date.fromisoformat(s['captured'])
    except ValueError as e:
        raise ValidationError(path+': capture date must be YYYY-MM-DD') from e
    check(date.isoformat() == s['captured'], path, 'capture date must be YYYY-MM-DD')
    check(sha(s['sha256']), path, 'source artifact SHA256 required')


def typed(value, rule, records, path):
    if rule.startswith('ref:'):
        check(valid_id(value) and value in records[rule[4:]], path, 'dangling or invalid reference')
    elif rule.startswith('refs:'):
        check(type(value) is list, path, 'reference list required')
        for v in value:
            typed(v, 'ref:'+rule[5:], records, path)
        if not path.endswith('/recipe_ids'):
            check(len(set(value)) == len(value), path, 'duplicate reference')
    elif rule.endswith('_list'):
        check(type(value) is list and bool(value), path, 'nonempty list required')
        for v in value:
            typed(v, rule[:-5], records, path)
    elif rule == 'param':
        # Explicit suffix/parameter name is the unit convention; no floats or nested objects.
        check(integer(value) or text_value(value) or type(value) is bool or
              (type(value) is list and bool(value) and all(integer(v) for v in value)), path, 'parameter must be bounded integer, text, bool or integer vector')
    else:
        tests = {'text': text_value, 'bool': lambda x: type(x) is bool,
                 'int': integer, 'uint': lambda x: integer(x, 0),
                 'positive': lambda x: integer(x, 1), 'bp': lambda x: integer(x, 0, 10000)}
        check(tests[rule](value), path, 'invalid '+rule)


def validate_field(f, rule, sources, records, path):
    exact_keys(f, FIELD_KEYS, path)
    check(f['status'] in STATES, path, 'invalid status')
    check(valid_id(f['source']) and f['source'] in sources, path, 'missing provenance source')
    check(text_value(f['locator']), path, 'missing source locator')
    check(type(f['reason']) is str and len(f['reason']) <= 10000, path, 'invalid reason')
    if f['status'] == 'unknown':
        check(f['value'] is None and integer(f['confidence_bp'], 0, 0) and text_value(f['reason']), path, 'unknown requires null, confidence 0 and reason')
    else:
        check(f['value'] is not None and integer(f['confidence_bp'], 1, 10000), path, 'known value/confidence required')
        if f['status'] == 'candidate':
            check(text_value(f['reason']), path, 'candidate assumption requires reason')
        if f['status'] == 'verified':
            check(sources[f['source']]['kind'] == 'observation' and text_value(f['reason']), path, 'verified needs observation source and evidence note')
        typed(f['value'], rule, records, path)


def val(row, name):
    return row[name]['value']


def unique(rows, fields, path):
    seen = set()
    for row in rows.values():
        key = tuple(val(row, f) for f in fields)
        if None not in key:
            check(key not in seen, path, 'duplicate logical key '+str(key))
            seen.add(key)


def validate(p):
    exact_keys(p, {'schema','kind','identity','pin','sources','inventory','records'}, 'pack')
    check(p['schema'] == SCHEMA, 'schema', 'unsupported schema version')
    check(p['kind'] in ('synthetic', 'real'), 'kind', 'invalid data kind')
    identity_valid(p['identity'], 'identity')
    exact_keys(p['pin'], {'kind','reference'}, 'pin')
    allowed = ('synthetic',) if p['kind'] == 'synthetic' else ('user_choice', 'verified_clip')
    check(p['pin']['kind'] in allowed and text_value(p['pin']['reference']), 'pin', 'explicit selection or verified clip required')
    sources, records = p['sources'], p['records']
    check(type(sources) is dict and bool(sources), 'sources', 'nonempty source registry required')
    for sid, s in sources.items():
        check(valid_id(sid), 'sources', 'invalid source ID')
        check_source(s, p['identity'], p['kind'], 'sources/'+sid)
    exact_keys(records, set(RULES), 'records')
    exact_keys(p['inventory'], set(RULES), 'inventory')
    for section, entities in records.items():
        check(type(entities) is dict, section, 'entity map required')
        for eid in entities:
            check(valid_id(eid), section, 'invalid entity ID')
    for section, required in RULES.items():
        validate_field(p['inventory'][section], 'bool', sources, records, 'inventory/'+section)
        for eid, row in records[section].items():
            path = f'records/{section}/{eid}'
            check(type(row) is dict and set(required) <= set(row), path, 'missing required field; declare unknown explicitly')
            for field, f in row.items():
                rule = required.get(field)
                if rule is None:
                    check(section in PARAM_SECTIONS and type(field) is str and PARAM_RE.fullmatch(field), path, 'unsupported field '+str(field))
                    rule = 'param'
                validate_field(f, rule, sources, records, path+'/'+field)
    for sec, keys in [('stars', ['champion_id','star']), ('pool',['champion_id']), ('levels',['level']), ('shop_odds',['level_id'])]:
        unique(records[sec], keys, sec)
    for row in records['stars'].values():
        a,b = val(row,'mana_start_m'), val(row,'mana_cap_m')
        check(a is None or b is None or a <= b, 'stars', 'starting mana exceeds cap')
    for row in records['shop_odds'].values():
        costs, odds = val(row,'costs'), val(row,'odds_bp')
        if costs is not None:
            check(costs == sorted(set(costs)), 'shop_odds', 'costs must be sorted and unique')
        if odds is not None:
            check(sum(odds) == 10000, 'shop_odds', 'probabilities must sum to 10000 basis points')
        if costs is not None and odds is not None:
            check(len(costs) == len(odds), 'shop_odds', 'cost/odds length mismatch')
    for row in records['traits'].values():
        v = val(row,'thresholds')
        check(v is None or v == sorted(set(v)), 'traits', 'thresholds must be sorted unique')
    for cid, row in records['roster'].items():
        cost, eligible = val(row,'cost'), val(row,'shop_eligible')
        check(eligible is not True or cost is None or cost > 0, 'roster/'+cid, 'shop-eligible cost must be positive')
        for aid in val(row,'ability_ids') or []:
            owner = val(records['abilities'][aid], 'champion_id')
            check(owner is None or owner == cid, 'roster/'+cid, 'ability owner mismatch')
    for row in records['pool'].values():
        cid, copies = val(row,'champion_id'), val(row,'copies')
        if cid is not None and copies is not None:
            eligible = val(records['roster'][cid],'shop_eligible')
            check(eligible is not False or copies == 0, 'pool/'+cid, 'nonshop unit has positive pool')
            check(eligible is not True or copies > 0, 'pool/'+cid, 'shop unit has empty initial pool')
    # Completeness is a sourced assertion, not inferred from number of records.
    # A complete dependent inventory must cover known parent IDs when membership is known.
    for section, parent, key in [('stars','roster','champion_id'),('pool','roster','champion_id'),('shop_odds','levels','level_id')]:
        f = p['inventory'][section]
        if f['value'] is True and f['status'] in ('known','verified'):
            expected = {eid for eid,row in records[parent].items() if section != 'pool' or val(row,'shop_eligible') is True}
            seen = {val(row,key) for row in records[section].values()}
            check(expected <= seen, 'inventory/'+section, 'complete inventory missing parent records')
    return p


def canonical_bytes(p):
    # All data fields validated as JSON primitives; arrays preserve semantic order.
    return json.dumps(p, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False).encode('ascii')


def seal(p):
    validate(p)
    payload = copy.deepcopy(p)
    return {'schema': ENVELOPE, 'sha256': hashlib.sha256(canonical_bytes(payload)).hexdigest(), 'payload': payload}


def verify(e, *, expected_identity=None, expected_sha256=None):
    exact_keys(e, {'schema','sha256','payload'}, 'envelope')
    check(e['schema'] == ENVELOPE and sha(e['sha256']), 'envelope', 'invalid envelope schema/hash')
    p = validate(e['payload'])
    check(hashlib.sha256(canonical_bytes(p)).hexdigest() == e['sha256'], 'envelope', 'content hash mismatch')
    if expected_sha256 is not None:
        check(e['sha256'] == expected_sha256, 'envelope', 'external hash pin mismatch')
    if expected_identity is not None:
        identity_valid(expected_identity, 'expected_identity')
        check(p['identity'] == expected_identity, 'identity', 'consumer patch identity mismatch')
    return copy.deepcopy(p)


def require_field(e, expected_identity, section, entity, field, *, expected_sha256=None, allow_synthetic=False, allow_candidate=False):
    check(type(allow_synthetic) is bool, 'allow_synthetic', 'boolean required')
    check(type(allow_candidate) is bool, 'allow_candidate', 'boolean required')
    check(expected_identity is not None, 'identity', 'consumer must pin identity')
    p = verify(e, expected_identity=expected_identity, expected_sha256=expected_sha256)
    check(p['kind'] != 'synthetic' or allow_synthetic is True, 'kind', 'synthetic requires explicit opt-in')
    try:
        f = p['records'][section][entity][field]
    except KeyError as err:
        raise ValidationError('required field missing') from err
    check(f['status'] != 'unknown', field, 'required field unknown: '+f['reason'])
    check(f['status'] != 'candidate' or allow_candidate is True, field, 'candidate requires explicit opt-in')
    return copy.deepcopy(f['value'])


def coverage(p):
    validate(p)
    report = {}
    for section, entities in sorted(p['records'].items()):
        counts = dict.fromkeys(STATES,0)
        for row in entities.values():
            for f in row.values():
                counts[f['status']] += 1
        inv = p['inventory'][section]
        report[section] = {'entities':len(entities), 'statuses':counts, 'inventory_complete':inv['value'] if inv['status'] in ('known','verified') else None, 'inventory_status':inv['status']}
    return report


def diff(a,b):
    validate(a); validate(b)
    changes = []
    missing = object()
    def walk(x,y,path):
        if type(x) is dict and type(y) is dict:
            for k in sorted(set(x)|set(y)):
                walk(x.get(k,missing),y.get(k,missing),path+'/'+k if path else k)
        elif x is missing or y is missing or type(x) is not type(y) or x != y:
            changes.append({'path':path, 'before_present':x is not missing, 'after_present':y is not missing,
                            'before':None if x is missing else copy.deepcopy(x), 'after':None if y is missing else copy.deepcopy(y)})
    walk(a,b,'')
    return changes


def verify_source_file(e, source_id, path):
    p = verify(e)
    check(source_id in p['sources'], 'source', 'unknown source ID')
    with Path(path).open('rb') as f:
        actual = hashlib.file_digest(f, 'sha256').hexdigest()
    check(actual == p['sources'][source_id]['sha256'], 'source', 'source hash mismatch')
    return actual


def read_json(path):
    def pairs(xs):
        obj = {}
        for k,v in xs:
            check(k not in obj, k, 'duplicate JSON key')
            obj[k] = v
        return obj
    def invalid(token):
        raise ValidationError('unsupported JSON numeric token: '+token)
    return json.loads(Path(path).read_text(encoding='utf-8'), object_pairs_hook=pairs, parse_constant=invalid, parse_float=invalid)


def write_pack(path, p):
    e = seal(p)
    # Exclusive create: revisions use new paths/hash; no in-place updates.
    with Path(path).open('xb') as f:
        f.write(canonical_bytes(e)+b'\n')
    return e['sha256']


def read_pack(path, **pins):
    return verify(read_json(path), **pins)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest='cmd', required=True)
    for cmd, args in [('seal',['input','output']),('validate',['pack']),('coverage',['pack']),('diff',['before','after']),('synthetic',['output'])]:
        sub = subs.add_parser(cmd)
        for name in args: sub.add_argument(name)
        if cmd in ('validate','coverage'): sub.add_argument('--sha256')
    source = subs.add_parser('source-check')
    for name in ('pack','source_id','file'): source.add_argument(name)
    a = parser.parse_args(argv)
    try:
        if a.cmd == 'seal': result = {'sha256':write_pack(a.output, read_json(a.input))}
        elif a.cmd == 'synthetic':
            from synthetic import make_pack
            result = {'sha256':write_pack(a.output,make_pack())}
        elif a.cmd == 'source-check': result = {'sha256':verify_source_file(read_json(a.pack), a.source_id, a.file)}
        elif a.cmd == 'diff': result = diff(read_pack(a.before),read_pack(a.after))
        else:
            p = read_pack(a.pack, expected_sha256=a.sha256)
            result = coverage(p) if a.cmd == 'coverage' else {'valid':True,'identity':p['identity'],'kind':p['kind'],'sha256':seal(p)['sha256']}
        print(json.dumps(result, sort_keys=True, indent=2))
        return 0
    except (ValueError, OSError, TypeError, KeyError) as e:
        print(json.dumps({'valid':False,'error':str(e)}))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
