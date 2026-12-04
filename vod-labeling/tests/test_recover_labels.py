import base64
from hashlib import sha256
from io import BytesIO
import unittest
from zipfile import ZipFile

from recover_labels import recover_labels


class RecoveryTests(unittest.TestCase):
    def test_zip_transport_preserves_original_bytes_and_requires_both_hashes(self):
        data = '{"observations":[],"events":[],"note":"\u0111"}\r\n'.encode()
        wrapped = BytesIO()
        with ZipFile(wrapped, "w") as archive:
            archive.writestr("labels.json", data)
        digest = sha256(data).hexdigest()
        blob = wrapped.getvalue()
        transfer = {"encoding": "base64", "zip_sha256": sha256(blob).hexdigest(),
                    "base64": base64.b64encode(blob).decode("ascii")}
        self.assertEqual(recover_labels(transfer, digest), data)
        with self.assertRaisesRegex(ValueError, "original response"):
            recover_labels(transfer, "0" * 64)
        with self.assertRaisesRegex(ValueError, "transfer artifact"):
            recover_labels(dict(transfer, zip_sha256="0" * 64), digest)
