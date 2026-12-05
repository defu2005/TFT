"""New A05 R2 synthetic fixture; not the lost historical fixture."""
import hashlib
import json
from pathlib import Path

SOURCE = Path(__file__).resolve().parent / 'fixtures' / 'r2-source.json'
IDENTITY = dict(set='SYNTHETIC-R2', patch='R2-TEST-1', build='TEST-BUILD-1', mode='TEST', region='TEST')


def make_pack():
    raw = SOURCE.read_bytes()
    rows = json.loads(raw)
    def field(value, locator):
        return dict(value=value, status='known', confidence_bp=10000, source='r2-source', locator=locator, reason='Synthetic test only')
    return dict(schema='tft.patch-data.v1', kind='synthetic', identity=IDENTITY.copy(),
        pin=dict(kind='synthetic', reference='A05-R2-NEW-SUITE'),
        sources={'r2-source': dict(kind='synthetic', identity=IDENTITY.copy(), version='R2-1', url='urn:tft:a05:r2:source', captured='2026-12-03', rights='Original synthetic test fixture; authorized for project testing.', sha256=hashlib.sha256(raw).hexdigest())},
        inventory={g:field(False, 'inventory/'+g) for g in rows},
        records={g:{eid:{k:field(v, g+'/'+eid+'/'+k) for k,v in row.items()} for eid,row in entities.items()} for g,entities in rows.items()})
