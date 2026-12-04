"""A22 local single-coordinator fake-worker prototype; no network or engine calls."""
import copy
import hashlib
import json
import os
import re
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

SCHEMA = "tft.native-compute.mock.v1"
WORKER = "sha256-fake-v1"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def integer(value, low, high):
    return type(value) is int and low <= value <= high


def ident(value):
    return isinstance(value, str) and re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", value) is not None


def sealed(body):
    return {"body": copy.deepcopy(body), "sha256": digest(body)}


def unseal(doc):
    require(type(doc) is dict and set(doc) == {"body", "sha256"} and
            doc["sha256"] == digest(doc["body"]), "checksum mismatch")
    return copy.deepcopy(doc["body"])


@dataclass(frozen=True)
class JobSpec:
    engine_sha: str
    patch: str
    scenario_sha256: str
    seed_start: int
    seed_stop: int
    shard_size: int
    max_attempts: int

    def __post_init__(self):
        require(isinstance(self.engine_sha, str) and re.fullmatch(r"[0-9a-f]{40}", self.engine_sha), "engine SHA")
        require(isinstance(self.scenario_sha256, str) and re.fullmatch(r"[0-9a-f]{64}", self.scenario_sha256), "scenario SHA")
        require(ident(self.patch) and self.patch.startswith("synthetic-"), "synthetic patch required")
        require(integer(self.seed_start, 0, 2**63-1) and integer(self.seed_stop, self.seed_start+1, 2**63), "seed range")
        require(self.seed_stop-self.seed_start <= 10000 and integer(self.shard_size, 1, 10000), "local size limit")
        require(integer(self.max_attempts, 1, 10), "attempt limit")

    def manifest(self):
        return {"schema": SCHEMA, "worker": WORKER, "data_kind": "synthetic", **asdict(self)}

    @property
    def job_id(self):
        return digest(self.manifest())

    def shards(self):
        return [(i, min(i+self.shard_size, self.seed_stop))
                for i in range(self.seed_start, self.seed_stop, self.shard_size)]


def fake_receipt(spec, lease):
    # No engine execution; shard and worker do not influence per-seed values.
    require(lease["job_id"] == spec.job_id, "wrong job")
    a, b = spec.shards()[lease["shard"]]
    rows = []
    for seed in range(a, b):
        n = int(digest([WORKER, spec.engine_sha, spec.patch, spec.scenario_sha256, seed])[:8], 16)
        rows.append([seed, "sim_timeout" if n % 7 == 0 else "completed", n])
    return sealed({**lease, "rows": rows})


def receipt_body(spec, receipt):
    body = unseal(receipt)
    require(type(body) is dict and set(body) == {"job_id", "shard", "worker", "attempt", "until", "rows"}, "receipt fields")
    require(body["job_id"] == spec.job_id and integer(body["shard"], 0, len(spec.shards())-1), "wrong job or shard")
    require(ident(body["worker"]) and integer(body["attempt"], 1, spec.max_attempts) and integer(body["until"], 1, 2**63-1), "lease fields")
    a, b = spec.shards()[body["shard"]]
    rows = body["rows"]
    require(type(rows) is list and len(rows) == b-a, "incomplete rows")
    for seed, row in zip(range(a, b), rows):
        require(type(row) is list and len(row) == 3 and type(row[0]) is int and row[0] == seed and
                row[1] in ("completed", "sim_timeout") and integer(row[2], 0, 2**32-1), "invalid row or seed coverage")
    return body


class Queue:
    """One trusted coordinator, explicit monotonic integer clock, explicit checkpoint."""
    def __init__(self, spec):
        self.spec = spec
        self.now = 0
        self.states = [dict(status="queued", attempts=0, lease=None, receipt=None) for _ in spec.shards()]
        self.events = []

    def claim(self, worker, ttl):
        require(ident(worker) and integer(ttl, 1, 86400) and self.now+ttl < 2**63, "worker or ttl")
        for i, state in enumerate(self.states):
            if state["status"] == "queued":
                state["attempts"] += 1
                lease = dict(job_id=self.spec.job_id, shard=i, worker=worker, attempt=state["attempts"], until=self.now+ttl)
                state.update(status="leased", lease=lease)
                self.events.append(["claim", worker, ttl])
                return copy.deepcopy(lease)
        return None

    def _retry(self, state):
        state.update(status="failed" if state["attempts"] >= self.spec.max_attempts else "queued", lease=None)

    def advance(self, now):
        require(integer(now, self.now, 2**63-1), "clock must be monotonic")
        self.now = now
        for state in self.states:
            if state["status"] == "leased" and state["lease"]["until"] <= now:
                self._retry(state)
        self.events.append(["advance", now])

    def _live(self, lease):
        require(type(lease) is dict and integer(lease.get("shard"), 0, len(self.states)-1), "invalid lease")
        state = self.states[lease["shard"]]
        require(state["status"] == "leased" and canonical(state["lease"]) == canonical(lease) and self.now < lease["until"], "stale lease")
        return state

    def fail(self, lease):
        self._retry(self._live(lease))
        self.events.append(["fail", copy.deepcopy(lease)])

    def submit(self, receipt):
        body = receipt_body(self.spec, receipt)
        state = self.states[body["shard"]]
        if state["status"] == "submitted":
            require(state["receipt"] == receipt, "conflicting receipt")
            return False
        lease = {k: v for k, v in body.items() if k != "rows"}
        self._live(lease)
        state.update(status="submitted", lease=None, receipt=copy.deepcopy(receipt))
        self.events.append(["submit", copy.deepcopy(receipt)])
        return True

    def aggregate(self):
        rows = [row for s in self.states if s["status"] == "submitted" for row in s["receipt"]["body"]["rows"]]
        missing = self.spec.seed_stop-self.spec.seed_start-len(rows)
        failed = sum(s["status"] == "failed" for s in self.states)
        return dict(status="failed" if failed else "pending" if missing else "complete",
                    accepted=len(rows), missing=missing, failed_shards=failed,
                    completed=sum(r[1] == "completed" for r in rows),
                    sim_timeouts=sum(r[1] == "sim_timeout" for r in rows),
                    result_sha256=None if missing or failed else digest(rows))

    def checkpoint(self, path):
        path = Path(path)
        doc = sealed(dict(manifest=self.spec.manifest(), events=self.events))
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
                tmp = f.name
                f.write(canonical(doc))
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
        finally:
            if tmp and os.path.exists(tmp):
                os.unlink(tmp)

    @classmethod
    def resume(cls, path):
        body = unseal(json.loads(Path(path).read_bytes()))
        require(type(body) is dict and set(body) == {"manifest", "events"}, "checkpoint fields")
        manifest = dict(body["manifest"])
        fields = {k: v for k, v in manifest.items() if k not in ("schema", "worker", "data_kind")}
        q = cls(JobSpec(**fields))
        require(manifest == q.spec.manifest() and type(body["events"]) is list, "checkpoint manifest")
        for e in body["events"]:
            require(type(e) is list and e and e[0] in ("claim", "advance", "fail", "submit"), "checkpoint operation")
            getattr(q, e[0])(*e[1:])
        require(q.events == body["events"], "noncanonical checkpoint history")
        return q


def queue_envelope(spec, receipt):
    """Pure mapping to existing queue's job/receipt envelope, not economy schema."""
    body = receipt_body(spec, receipt)
    i = body["shard"]
    name = "native-" + spec.job_id[:24] + "-" + str(i)
    attempt = digest([spec.job_id, i, body["attempt"], body["worker"]])
    summary = dict(schema=SCHEMA, fingerprint=spec.job_id, **{"from": i, "to": i+1}, receipt=copy.deepcopy(receipt))
    require(len(canonical(summary)) <= 64 * 1024, "summary exceeds legacy 64 KiB limit")
    envelope = dict(job=name, worker=body["worker"], attempt=attempt, summary=summary, sha256=digest(summary))
    job = dict(id=name, **{"from": i, "to": i+1}, status="submitted", worker=body["worker"],
               attempt=attempt, lease_until=None, receipt_sha256=envelope["sha256"])
    return job, envelope


def from_envelope(spec, job, envelope):
    require(type(envelope) is dict and type(envelope.get("summary")) is dict, "invalid envelope")
    receipt = envelope["summary"].get("receipt")
    expected_job, expected_envelope = queue_envelope(spec, receipt)
    require(job == expected_job and envelope == expected_envelope, "envelope mismatch")
    return copy.deepcopy(receipt)


def demo():
    scenario = b"A22 synthetic scenario v1\n"
    spec = JobSpec("6536691da6d5f6b3810454b05938f1968756df29", "synthetic-v1",
                   hashlib.sha256(scenario).hexdigest(), 10, 27, 4, 2)
    q = Queue(spec)
    a, b = q.claim("worker-a", 5), q.claim("worker-b", 5)
    q.submit(fake_receipt(spec, b))
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "checkpoint.json"
        q.checkpoint(path)
        q = Queue.resume(path)
    q.advance(a["until"])
    while (lease := q.claim("worker-b", 5)) is not None:
        q.submit(fake_receipt(spec, lease))
    return {"manifest": spec.manifest(), "job_id": spec.job_id, "aggregate": q.aggregate()}


if __name__ == "__main__":
    print(json.dumps(demo(), indent=2, sort_keys=True))
