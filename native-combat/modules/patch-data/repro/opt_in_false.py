"""Minimal R2 reproducer. Exit 1 if nonboolean permission is accepted."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from patch_data import require_field, seal, ValidationError
from synthetic import make_pack, IDENTITY

p = make_pack()
cases = [('synthetic', seal(p), {'allow_synthetic': 'false'})]
p['records']['roster']['r2-unit']['cost'].update(status='candidate', reason='Hypothesis')
cases.append(('candidate', seal(p), {'allow_synthetic': True, 'allow_candidate': 'false'}))
failed = 0
for name, envelope, flags in cases:
    try:
        result = require_field(envelope, IDENTITY, 'roster', 'r2-unit', 'cost', **flags)
    except (ValidationError, TypeError):
        print(name + ': rejected (expected)')
    else:
        print(f'{name}: accepted {flags!r}, returned {result!r}; expected rejection')
        failed += 1
print(f'{failed}/{len(cases)} permission checks failed')
raise SystemExit(int(failed != 0))
