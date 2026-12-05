"""A04 independent comparator. No engine calls, fitting, or automatic alignment."""
import argparse
import hashlib
import json
import re
import subprocess
from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_FLOOR
from pathlib import Path

FIELDS = 'raw_mhp damage_mhp shield_mhp hp_before_mhp hp_after_mhp actor_mana_m critical col row'.split()
HEADER = ['ms', 'kind', 'actor', 'target'] + FIELDS
SCENARIO_HEADER = 'id team col row hp_m shield_m ad_m armor mr range period_ms windup_ms move_ms crit_bp crit_mult_bp mana_m mana_cap_m mana_attack_m mana_hit_m spell_m spell_delay_ms'.split()
KINDS = set('move wait cast attack_start attack_hit spell_hit cancel death'.split())
HITS = {'attack_hit', 'spell_hit'}
MAX_INT = 2**63 - 1
MAX_FILE = 64 * 1024 * 1024
RUN_KEYS = ('set', 'patch', 'engine_commit', 'seed', 'max_ms', 'scenario_sha256')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def keys(obj, required, optional=()):
    require(type(obj) is dict, 'expected object')
    require(set(required) <= obj.keys() <= set(required) | set(optional), 'missing or unknown object keys')


def integer(value, lo=0, hi=MAX_INT):
    require(type(value) is int and lo <= value <= hi, 'integer out of range or wrong type')
    return value


def nonempty(value):
    require(type(value) is str and bool(value.strip()), 'missing nonempty string')
    return value


def digest(data):
    return hashlib.sha256(data).hexdigest()


def hash_value(value, length=64):
    require(type(value) is str and re.fullmatch('[0-9a-f]{%d}' % length, value) is not None, 'invalid hash format')
    return value


def read(path):
    with Path(path).open('rb') as f:
        data = f.read(MAX_FILE + 1)
    require(len(data) <= MAX_FILE, 'input exceeds 64 MiB')
    return data


def file_hash(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def unique_pairs(pairs):
    result = {}
    for k, v in pairs:
        require(k not in result, 'duplicate JSON key: ' + k)
        result[k] = v
    return result


def bad_constant(value):
    raise ValueError('invalid JSON constant: ' + value)


def load_json(data):
    return json.loads(data.decode('utf-8'), object_pairs_hook=unique_pairs, parse_constant=bad_constant)


def seq(value):
    require(type(value) is list, 'expected array')
    return value


def number_text(value, lo=0, hi=MAX_INT):
    require(re.fullmatch(r'-?[0-9]+', value) is not None, 'bad TSV integer')
    return integer(int(value), lo, hi)


def parse_tsv(data, header, comments=False):
    lines = data.decode('utf-8').splitlines()
    require(bool(lines) and lines[0].split('\t') == header, 'wrong TSV header')
    for line in lines[1:]:
        if comments and (not line or line.startswith('#')):
            continue
        parts = line.split('\t')
        require(len(parts) == len(header), 'wrong TSV row length')
        yield dict(zip(header, parts))


def scenario_ids(data):
    ids, teams, cells = set(), set(), set()
    for row in parse_tsv(data, SCENARIO_HEADER, comments=True):
        x = {k: number_text(v, -10000 if k in {'armor', 'mr'} else 0, 1000000000) for k, v in row.items()}
        i = integer(x['id'], 0, 1000000)
        team = integer(x['team'], 0, 1)
        cell = (integer(x['col'], 0, 6), integer(x['row'], 0, 7))
        require(x['hp_m'] >= 1 and -10000 <= x['armor'] <= 10000 and -10000 <= x['mr'] <= 10000 and 1 <= x['range'] <= 14 and 0 <= x['windup_ms'] < x['period_ms'] and x['move_ms'] >= 1 and x['crit_bp'] <= 10000 and 10000 <= x['crit_mult_bp'] <= 100000 and x['mana_m'] <= x['mana_cap_m'] and x['spell_delay_ms'] <= 60000, 'invalid scenario stats')
        require(i not in ids and cell not in cells, 'duplicate scenario unit or cell')
        ids.add(i); teams.add(team); cells.add(cell)
    require(teams == {0, 1}, 'scenario must contain both teams')
    return ids


def trace_rows(data, ids, max_ms):
    rows, last = [], -1
    for i, row in enumerate(parse_tsv(data, HEADER)):
        require(row['kind'] in KINDS, 'unknown trace event kind')
        x = {k: (v if k == 'kind' else number_text(v, -1 if k == 'target' else 0)) for k, v in row.items()}
        require(last <= x['ms'] <= max_ms, 'trace time out of range or nonmonotonic')
        require(x['actor'] in ids and (x['target'] in ids or x['target'] == -1), 'unknown trace unit')
        integer(x['critical'], 0, 1); integer(x['col'], 0, 6); integer(x['row'], 0, 7)
        last = x['ms']; x['trace_index'] = i; rows.append(x)
    return rows


def decimal_text(value):
    require(type(value) is str and len(value) <= 64 and re.fullmatch(r'-?[0-9]+(?:\.[0-9]+)?', value) is not None, 'bad decimal PTS')
    d = Decimal(value)
    require(d.is_finite() and abs(d) <= Decimal('1000000000000'), 'PTS out of range')
    return d


def verify_frames(frozen, source, video, frames, events, scope_end):
    media_keys = {'video_sha256', 'frames_sha256', 'combat_zero_pts_ms', 'frame_ranges'}
    has_media = bool(media_keys & frozen.keys()) or video is not None or frames is not None or source['kind'] == 'video' or 'sha256' in source
    if not has_media:
        require(all('frame' not in e for e in events), 'frame without manifest')
        return
    require(media_keys <= frozen.keys() and video is not None and frames is not None, 'video and full frame binding required')
    video_sha = file_hash(video)
    require(video_sha == hash_value(frozen['video_sha256']) == hash_value(source.get('sha256')), 'video hash mismatch')
    raw = read(frames)
    require(digest(raw) == hash_value(frozen['frames_sha256']), 'frame manifest hash mismatch')
    doc = load_json(raw)
    keys(doc, ('schema', 'video_sha256', 'frames'), ('stream',))
    require(doc['schema'] == 'tft.combat.frames.v1' and doc['video_sha256'] == video_sha, 'wrong frame manifest binding')
    pts = []
    for i, frame in enumerate(seq(doc['frames'])):
        keys(frame, ('index', 'file', 'pts_ms', 'relative_ms'))
        require(integer(frame['index']) == i and frame['file'] == f'frame-{i:06d}.png', 'frame index/name mismatch')
        t = decimal_text(frame['pts_ms'])
        require(not pts or t >= pts[-1], 'nonmonotonic frame PTS')
        require(decimal_text(frame['relative_ms']) == t - (pts[0] if pts else t), 'relative PTS mismatch')
        pts.append(t)
    require(0 < len(pts) <= 14400, 'empty or oversized frame list')
    # Independent check against the original local file, not just its manifest.
    probe = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_frames', '-show_entries', 'frame=best_effort_timestamp_time', '-of', 'json', str(Path(video).resolve())], capture_output=True, check=True, timeout=120)
    require(len(probe.stdout) <= MAX_FILE, 'ffprobe output too large')
    actual = [decimal_text(f['best_effort_timestamp_time']) * 1000 for f in load_json(probe.stdout)['frames']]
    require(actual == pts and file_hash(video) == video_sha, 'video PTS or bytes disagree with manifest')
    zero = decimal_text(frozen['combat_zero_pts_ms'])
    require(pts[0] <= zero <= pts[-1], 'combat zero outside video')
    require(scope_end <= int((pts[-1]-zero).to_integral_value(rounding=ROUND_CEILING)), 'scope extends beyond video')
    ranges = seq(frozen['frame_ranges'])
    require(len(ranges) == len(events), 'frame ranges must cover every label')
    for e, pair in zip(events, ranges):
        require(len(seq(pair)) == 2, 'invalid frame range')
        lo, hi = (integer(n, 0, len(pts)-1) for n in pair)
        require(lo < hi and lo <= integer(e.get('frame'), 0, len(pts)-1) <= hi, 'invalid label frame range')
        a = int((pts[lo]-zero).to_integral_value(rounding=ROUND_FLOOR))
        b = int((pts[hi]-zero).to_integral_value(rounding=ROUND_CEILING))
        require(a < b and (e['min_ms'], e['max_ms']) == (a, b), 'label interval disagrees with PTS bracket')


def mismatch(label, row, index):
    errors = []
    def add(key, expected, actual):
        errors.append(dict(label_index=index, trace_index=row['trace_index'], field=key, expected=expected, actual=actual))
    for key in ('kind', 'actor', 'target'):
        if label[key] != row[key]:
            add(key, label[key], row[key])
    if not label['min_ms'] <= row['ms'] <= label['max_ms']:
        add('ms', [label['min_ms'], label['max_ms']], row['ms'])
    for key in FIELDS:
        v = label['fields'].get(key)
        if v is None:
            continue
        lo, hi = [v, v] if type(v) is int else v
        if not lo <= row[key] <= hi:
            add(key, [lo, hi], row[key])
    return errors


def assignment(matrix):
    """Perfect bipartite matching within one explicitly unordered group only."""
    owners = {}
    def augment(i, seen):
        for j, errors in enumerate(matrix[i]):
            if errors or j in seen:
                continue
            seen.add(j)
            if j not in owners or augment(owners[j], seen):
                owners[j] = i
                return True
        return False
    if all(augment(i, set()) for i in range(len(matrix))):
        return {i: j for j, i in owners.items()}
    return None


def compare(trace, evidence, scenario, freeze, run, expected_freeze_sha256, video=None, frames=None, allow_synthetic=False):
    raw = {k: read(p) for k, p in [('trace', trace), ('evidence', evidence), ('scenario', scenario), ('freeze', freeze), ('run', run)]}
    hashes = {k + '_sha256': digest(v) for k, v in raw.items()}
    require(hashes['freeze_sha256'] == hash_value(expected_freeze_sha256), 'freeze hash differs from externally pinned hash')
    f, r, doc = (load_json(raw[k]) for k in ('freeze', 'run', 'evidence'))
    keys(f, ('schema', 'source_kind', 'evidence_sha256', 'order_groups', 'exclusions', 'field_exclusions', *RUN_KEYS), ('video_sha256', 'frames_sha256', 'combat_zero_pts_ms', 'frame_ranges'))
    keys(r, ('schema', 'trace_schema', 'trace_sha256', 'freeze_sha256', *RUN_KEYS))
    keys(doc, ('schema', 'source', 'scenario_sha256', 'scope', 'events'))
    require(f['schema'] == 'tft.combat.freeze.a04.v1' and r['schema'] == 'tft.combat.run.a04.v1' and doc['schema'] == 'tft.combat.evidence.v1' and r['trace_schema'] == 'tft.combat.trace.v0.1.tsv', 'unsupported schema')
    for key in ('evidence_sha256', 'scenario_sha256'):
        require(hash_value(f[key]) == hashes[key], 'frozen input hash mismatch: ' + key)
    require(doc['scenario_sha256'] == hashes['scenario_sha256'], 'evidence scenario mismatch')
    for key in ('trace_sha256', 'freeze_sha256'):
        require(hash_value(r[key]) == hashes[key], 'run receipt hash mismatch: ' + key)
    for key in RUN_KEYS:
        require(type(f[key]) is type(r[key]) and f[key] == r[key], 'run metadata mismatch: ' + key)
    nonempty(f['set']); nonempty(f['patch']); hash_value(f['engine_commit'], 40)
    integer(f['seed']); max_ms = integer(f['max_ms'], 1, 600000)
    source = doc['source']; keys(source, ('kind',), ('notes', 'set', 'patch', 'url', 'rights', 'annotator', 'sha256'))
    kind = source['kind']
    require(kind in ('synthetic', 'video') and kind == f['source_kind'], 'source kind mismatch')
    if kind == 'synthetic':
        require(allow_synthetic, 'synthetic evidence requires explicit opt-in')
        nonempty(source.get('notes'))
    else:
        for key in ('set', 'patch', 'url', 'rights', 'annotator'):
            nonempty(source.get(key))
    for key in ('set', 'patch'):
        if key in source or kind == 'video':
            require(source.get(key) == f[key], 'source patch/set mismatch')
    ids = scenario_ids(raw['scenario'])
    s = doc['scope']; keys(s, ('start_ms', 'end_ms', 'actors', 'kinds'))
    start = integer(s['start_ms'], 0, max_ms); end = integer(s['end_ms'], start, max_ms)
    actors = seq(s['actors']); kinds = seq(s['kinds'])
    require(bool(actors) and bool(kinds) and all(integer(a) in ids for a in actors) and all(k in KINDS for k in kinds), 'invalid scope')
    require(len(set(actors)) == len(actors) and len(set(kinds)) == len(kinds), 'duplicate scope entry')
    def scoped(e):
        return start <= e['ms'] <= end and e['actor'] in actors and e['kind'] in kinds
    exclusions = seq(f['exclusions'])
    for i, ex in enumerate(exclusions):
        keys(ex, ('start_ms', 'end_ms', 'actor', 'kind', 'reason'))
        integer(ex['start_ms'], start, end); integer(ex['end_ms'], ex['start_ms'], end)
        require(integer(ex['actor']) in actors and ex['kind'] in kinds, 'exclusion outside scope'); nonempty(ex['reason'])
        require(not any(old['actor'] == ex['actor'] and old['kind'] == ex['kind'] and old['start_ms'] <= ex['end_ms'] and ex['start_ms'] <= old['end_ms'] for old in exclusions[:i]), 'overlapping exclusion windows')
    def excluded(actor, event_kind, lo, hi):
        return any(ex['actor'] == actor and ex['kind'] == event_kind and lo <= ex['end_ms'] and hi >= ex['start_ms'] for ex in exclusions)
    labels = seq(doc['events']); require(bool(labels), 'no labels')
    field_ex = f['field_exclusions']; require(type(field_ex) is dict, 'invalid field exclusions')
    require(set(field_ex) <= {str(i) for i in range(len(labels))}, 'unknown excluded label index')
    labelled = unknown = excluded_slots = 0
    for i, e in enumerate(labels):
        keys(e, ('min_ms', 'max_ms', 'kind', 'actor', 'target', 'fields'), ('frame',))
        lo = integer(e['min_ms'], start, end); hi = integer(e['max_ms'], lo, end)
        require(integer(e['actor']) in actors and e['kind'] in kinds, 'label outside scope')
        require(integer(e['target'], -1) in ids | {-1}, 'unknown label target')
        require(not excluded(e['actor'], e['kind'], lo, hi), 'label overlaps excluded window')
        fields = e['fields']; ex = field_ex.get(str(i), {})
        require(type(fields) is dict and type(ex) is dict and set(fields) | set(ex) <= set(FIELDS), 'unknown numeric field')
        for key, reason in ex.items():
            nonempty(reason); require(fields.get(key) is None, 'field both excluded and labelled')
        for key in FIELDS:
            v = fields.get(key)
            if key in ex:
                excluded_slots += 1; continue
            if v is None:
                unknown += 1; continue
            require(e['kind'] in HITS or key in {'actor_mana_m', 'col', 'row'}, 'numeric label has no semantics for event kind')
            cap = {'critical': 1, 'col': 6, 'row': 7}.get(key, MAX_INT)
            if type(v) is list:
                require(len(v) == 2, 'invalid numeric interval')
                integer(v[0], 0, cap); integer(v[1], v[0], cap)
            else:
                integer(v, 0, cap)
            labelled += 1
    groups = seq(f['order_groups']); flat = []
    for g in groups:
        require(0 < len(seq(g)) <= 32, 'empty or oversized order group')
        flat.extend(integer(i, 0, len(labels)-1) for i in g)
    require(flat == list(range(len(labels))), 'groups must partition consecutive label indexes')
    verify_frames(f, source, video, frames, labels, end)
    if 'video_sha256' in f:
        hashes.update(video_sha256=f['video_sha256'], frames_sha256=f['frames_sha256'])
    rows = trace_rows(raw['trace'], ids, max_ms)
    in_scope = [row for row in rows if scoped(row)]
    observed = [row for row in in_scope if not excluded(row['actor'], row['kind'], row['ms'], row['ms'])]
    errors, matches, compared, offset = [], [], 0, 0
    for g in groups:
        chunk = observed[offset:offset+len(g)]; offset += len(g)
        if len(chunk) != len(g):
            errors.append(dict(label_index=g[0], field='missing_events', expected=len(g), actual=len(chunk)))
            continue
        matrix = [[mismatch(labels[i], row, i) for row in chunk] for i in g]
        if len(g) == 1:
            errors.extend(matrix[0][0]); compared += sum(v is not None for v in labels[g[0]]['fields'].values())
            if not matrix[0][0]:
                matches.append(dict(label_index=g[0], trace_index=chunk[0]['trace_index']))
        else:
            mapping = assignment(matrix)
            if mapping is None:
                errors.append(dict(label_index=g[0], field='unordered_group', expected=g, actual=[row['trace_index'] for row in chunk], reason='no bijective match', pair_mismatches=[{'label_index': g[i], 'trace_index': chunk[j]['trace_index'], 'errors': matrix[i][j]} for i in range(len(g)) for j in range(len(g))]))
            else:
                for i, j in sorted(mapping.items()):
                    matches.append(dict(label_index=g[i], trace_index=chunk[j]['trace_index']))
                    compared += sum(v is not None for v in labels[g[i]]['fields'].values())
    if len(observed) > len(labels):
        errors.append(dict(field='extra_events', expected=len(labels), actual=len(observed), trace_index=observed[len(labels)]['trace_index']))
    if compared == 0:
        errors.append(dict(field='numeric_fields_compared', expected='at least one', actual=0))
    coverage = dict(expected_events=len(labels), actual_events=len(observed), matched_events=len(matches), missing_events=max(0, len(labels)-len(observed)), extra_events=max(0, len(observed)-len(labels)), numeric_fields_labelled=labelled, numeric_fields_compared=compared, unknown_field_slots=unknown, excluded_field_slots=excluded_slots, excluded_trace_events=len(in_scope)-len(observed), excluded_windows=len(exclusions), outside_scope_events=len(rows)-len(in_scope))
    return dict(schema='tft.combat.comparison.a04.v1', status='fail' if errors else 'match_within_declared_scope', source_kind=kind, real_fidelity='not_established', set=f['set'], patch=f['patch'], engine_commit=f['engine_commit'], seed=f['seed'], hashes=hashes, coverage=coverage, first_divergence=errors[0] if errors else None, mismatches=errors, matched_pairs=matches)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('trace', 'evidence', 'scenario'):
        p.add_argument(name)
    for name in ('freeze', 'run', 'freeze-sha256'):
        p.add_argument('--' + name, required=True)
    p.add_argument('--video'); p.add_argument('--frames'); p.add_argument('--allow-synthetic', action='store_true')
    a = p.parse_args()
    try:
        result = compare(a.trace, a.evidence, a.scenario, a.freeze, a.run, a.freeze_sha256, a.video, a.frames, a.allow_synthetic)
    except (ValueError, TypeError, KeyError, OSError, InvalidOperation, subprocess.SubprocessError, OverflowError, RecursionError) as e:
        result = dict(schema='tft.combat.comparison.a04.v1', status='invalid', real_fidelity='not_established', error=str(e))
    print(json.dumps(result, indent=2, allow_nan=False))
    return {'match_within_declared_scope': 0, 'fail': 1, 'invalid': 2}[result['status']]


if __name__ == '__main__':
    raise SystemExit(main())
