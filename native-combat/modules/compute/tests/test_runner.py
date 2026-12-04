import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from runner import JobSpec, Queue, fake_receipt, digest, queue_envelope, from_envelope

BASE = "6536691da6d5f6b3810454b05938f1968756df29"
SCENARIO = b"A22 synthetic scenario v1\n"


def spec(start=10, stop=27, size=4, attempts=2):
    return JobSpec(BASE, "synthetic-v1", hashlib.sha256(SCENARIO).hexdigest(),
                   start, stop, size, attempts)


def finish(q):
    while (lease := q.claim("worker-b", 5)) is not None:
        q.submit(fake_receipt(q.spec, lease))
    return q.aggregate()


class RunnerTests(unittest.TestCase):
    def test_shard_disjoint_complete(self):
        for size in (1, 4, 17, 30):
            s = spec(size=size)
            self.assertEqual([i for a, b in s.shards() for i in range(a, b)], list(range(10, 27)))
        self.assertEqual(finish(Queue(spec(size=1))), finish(Queue(spec(size=7))))

    def test_duplicate_receipt_idempotent(self):
        q = Queue(spec())
        lease = q.claim("worker-a", 5)
        receipt = fake_receipt(q.spec, lease)
        self.assertTrue(q.submit(receipt))
        before = q.aggregate()
        q.advance(5)
        self.assertFalse(q.submit(receipt))
        self.assertEqual(q.aggregate(), before)
        conflict = copy.deepcopy(receipt)
        conflict["body"]["rows"][0][2] += 1
        conflict["sha256"] = digest(conflict["body"])
        with self.assertRaises(ValueError):
            q.submit(conflict)
        self.assertEqual(q.aggregate(), before)

    def test_stale_lease_reject(self):
        q = Queue(spec())
        old = q.claim("worker-a", 5)
        q.advance(5)
        new = q.claim("worker-a", 5)
        self.assertEqual(old["shard"], new["shard"])
        self.assertNotEqual(old["attempt"], new["attempt"])
        with self.assertRaises(ValueError):
            q.submit(fake_receipt(q.spec, old))
        self.assertTrue(q.submit(fake_receipt(q.spec, new)))

    def test_hash_tamper_reject(self):
        q = Queue(spec())
        receipt = fake_receipt(q.spec, q.claim("worker-a", 5))
        changed = copy.deepcopy(receipt)
        changed["body"]["rows"][0][2] += 1
        with self.assertRaises(ValueError):
            q.submit(changed)
        changed["sha256"] = digest(changed["body"])
        changed["body"]["rows"][0][0] += 1
        changed["sha256"] = digest(changed["body"])
        with self.assertRaises(ValueError):
            q.submit(changed)
        self.assertTrue(q.submit(receipt))

    def test_resume_equivalent(self):
        q = Queue(spec())
        q.submit(fake_receipt(q.spec, q.claim("worker-a", 5)))
        lost = q.claim("worker-a", 5)
        q.advance(3)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "checkpoint.json"
            q.checkpoint(p)
            resumed = Queue.resume(p)
            self.assertEqual(resumed.aggregate(), q.aggregate())
            resumed.advance(5)
            with self.assertRaises(ValueError):
                resumed.submit(fake_receipt(resumed.spec, lost))
            self.assertEqual(finish(resumed), finish(Queue(spec())))
            damaged = json.loads(p.read_text())
            damaged["body"]["events"][0][1] = "worker-x"
            p.write_text(json.dumps(damaged))
            with self.assertRaises(ValueError):
                Queue.resume(p)

    def test_partial_failure_not_success(self):
        q = Queue(spec(attempts=1))
        lost = q.claim("worker-a", 1)
        q.advance(1)
        report = finish(q)
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["missing"], 4)
        self.assertEqual(report["accepted"], 13)
        self.assertIsNone(report["result_sha256"])
        self.assertEqual(report["failed_shards"], 1)
        with self.assertRaises(ValueError):
            q.submit(fake_receipt(q.spec, lost))

    def test_adapter_roundtrip(self):
        q = Queue(spec())
        lease = q.claim("worker-a", 5)
        receipt = fake_receipt(q.spec, lease)
        job, envelope = queue_envelope(q.spec, receipt)
        self.assertEqual((job["from"], job["to"]), (0, 1))
        self.assertEqual(job["receipt_sha256"], envelope["sha256"])
        self.assertEqual(from_envelope(q.spec, job, envelope), receipt)
        envelope["summary"]["from"] = 99
        with self.assertRaises(ValueError):
            from_envelope(q.spec, job, envelope)

    def test_adapter_size_limit(self):
        q = Queue(spec(0, 3000, 3000))
        receipt = fake_receipt(q.spec, q.claim("worker-a", 5))
        with self.assertRaises(ValueError):
            queue_envelope(q.spec, receipt)
        self.assertTrue(q.submit(receipt))

    def test_fail_retry_and_pending(self):
        q = Queue(spec())
        self.assertEqual(q.aggregate()["status"], "pending")
        lease = q.claim("worker-a", 5)
        q.fail(lease)
        with self.assertRaises(ValueError):
            q.fail(lease)
        retry = q.claim("worker-b", 5)
        self.assertEqual(retry["attempt"], 2)
        self.assertEqual(retry["shard"], lease["shard"])
        q.submit(fake_receipt(q.spec, retry))
        self.assertEqual(finish(q), finish(Queue(spec())))

    def test_invalid_and_boundary(self):
        for args in ((-1, 4, 1, 2), (3, 3, 1, 2), (0, 2, 0, 2),
                     (0, 2, 1, 0), (True, 2, 1, 2), (0, 2**63+1, 1, 2)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                spec(*args)
        s = spec(2**63-2, 2**63, 1)
        self.assertEqual(finish(Queue(s))["accepted"], 2)
        q = Queue(spec())
        for worker, ttl in (("Bad ID", 5), ("ok", 0), ("ok", True)):
            with self.assertRaises(ValueError):
                q.claim(worker, ttl)
        q.advance(1)
        with self.assertRaises(ValueError):
            q.advance(0)

    def test_manifest_identity_and_unknown(self):
        s = spec()
        self.assertEqual(s.job_id, spec().job_id)
        self.assertNotEqual(s.job_id, spec(size=5).job_id)
        with self.assertRaises(ValueError):
            JobSpec(BASE, "unknown", s.scenario_sha256, 0, 1, 1, 1)
        q = Queue(s)
        receipt = fake_receipt(s, q.claim("worker-a", 5))
        self.assertEqual(receipt["body"]["job_id"], s.job_id)
        self.assertEqual(q.aggregate()["completed"], 0)
        self.assertIsNone(q.aggregate()["result_sha256"])

    def test_two_workers_out_of_order(self):
        q = Queue(spec())
        a, b = q.claim("worker-a", 5), q.claim("worker-b", 5)
        q.submit(fake_receipt(q.spec, b))
        q.submit(fake_receipt(q.spec, a))
        self.assertEqual(finish(q), finish(Queue(spec())))


if __name__ == "__main__":
    unittest.main()
