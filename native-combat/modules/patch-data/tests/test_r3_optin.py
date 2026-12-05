"""F012 regression, new R3 only. No real patch or production adapter."""
import unittest

import patch_data as pd
from synthetic import make_pack


def envelope(kind, status):
    p = make_pack()
    if kind == 'real':
        # In-memory fictional metadata to exercise the non-synthetic branch.
        # Not a real TFT pack, observed patch, or authorized source claim.
        p['kind'] = 'real'
        p['pin'] = dict(kind='user_choice', reference='FICTIONAL R3 test only')
        p['sources']['r2-source'].update(kind='authorized',
            url='https://example.invalid/r3-fictional/v1',
            rights='Fictional fixture metadata for a local test only')
    if status == 'candidate':
        p['records']['roster']['r2-unit']['cost'].update(
            status='candidate', reason='Fictional hypothesis')
    return pd.seal(p), p['identity']


class F012(unittest.TestCase):
    def read(self, kind='synthetic', status='known', **flags):
        e, identity = envelope(kind, status)
        return pd.require_field(e, identity, 'roster', 'r2-unit', 'cost', **flags)

    def test_synthetic_default_denied(self):
        with self.assertRaises(pd.ValidationError): self.read()

    def test_candidate_default_denied(self):
        with self.assertRaises(pd.ValidationError):
            self.read(status='candidate', allow_synthetic=True)

    def test_non_synthetic_known_defaults_allowed(self):
        self.assertEqual(self.read(kind='real'), 1)

    def test_candidate_cannot_enable_synthetic(self):
        with self.assertRaises(pd.ValidationError):
            self.read(status='candidate', allow_candidate=True)

    def test_invalid_candidate_before_synthetic_gate(self):
        with self.assertRaisesRegex(pd.ValidationError, 'allow_candidate.*boolean'):
            self.read(status='candidate', allow_synthetic=False, allow_candidate='false')

    def test_invalid_synthetic_before_candidate_gate(self):
        with self.assertRaisesRegex(pd.ValidationError, 'allow_synthetic.*boolean'):
            self.read(kind='real', status='candidate', allow_synthetic=None, allow_candidate=False)


# Literal expected decisions, separate unittest method per case.
# Active and irrelevant flag paths: bypassing a data gate must not bypass type checks.
PATHS = (
    ('synthetic_active', 'synthetic', 'known', 'allow_synthetic', {}, True),
    ('synthetic_irrelevant', 'real', 'known', 'allow_synthetic', {}, False),
    ('candidate_active', 'synthetic', 'candidate', 'allow_candidate', {'allow_synthetic': True}, True),
    ('candidate_irrelevant', 'synthetic', 'known', 'allow_candidate', {'allow_synthetic': True}, False),
)
INVALID = (
    ('int_zero', 0), ('int_one', 1), ('int_negative', -1),
    ('string_empty', ''), ('string_false', 'false'), ('string_true', 'true'),
    ('none', None), ('list_empty', []), ('list_nonempty', [False]),
    ('dict_empty', {}), ('dict_nonempty', {'enabled': False}),
    ('tuple_empty', ()), ('float_one', 1.0),
)


def invalid_test(kind, status, flag, other, value):
    def test(self):
        with self.assertRaisesRegex(pd.ValidationError, flag + '.*boolean'):
            self.read(kind, status, **dict(other, **{flag: value}))
    return test


def boolean_test(kind, status, flag, other, value, active):
    def test(self):
        flags = dict(other, **{flag: value})
        if active and value is False:
            with self.assertRaises(pd.ValidationError): self.read(kind, status, **flags)
        else:
            self.assertEqual(self.read(kind, status, **flags), 1)
    return test


for path, kind, status, flag, other, active in PATHS:
    for name, value in INVALID:
        setattr(F012, 'test_' + path + '_' + name, invalid_test(kind, status, flag, other, value))
    for name, value in (('true', True), ('false', False)):
        setattr(F012, 'test_' + path + '_' + name, boolean_test(kind, status, flag, other, value, active))
