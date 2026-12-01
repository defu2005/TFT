"""Live race on a fresh, explicitly selected scratch branch. No force push."""
import concurrent.futures
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
from types import SimpleNamespace
import uuid

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
from factory import Repo, act, git

def main(remote,branch):
    if not re.fullmatch(r"factory-race-[a-z0-9-]+",branch):
        raise ValueError("choose an unused factory-race-* scratch branch")
    url=git("remote","get-url","--push",remote)
    ref=f"refs/heads/{branch}"
    if git("ls-remote","--heads",url,ref): raise ValueError("branch already exists")
    # An orphan commit cannot fast-forward a competitor's independently created scratch branch.
    with tempfile.TemporaryDirectory() as seed:
        git("init","-q",cwd=seed)
        git("-c","user.name=Factory Test","-c","user.email=factory-test@example.invalid",
            "commit","--allow-empty","-qm","Race seed",cwd=seed)
        git("push","--",url,f"HEAD:{ref}",cwd=seed)
    def snapshot(fn):
        with tempfile.TemporaryDirectory() as d: return fn(Repo(remote,branch,Path(d)))
    def race(fn):
        gate=threading.Barrier(2,timeout=90)
        def runner(i):
            def test(r):
                gate.wait()
                try: return fn(r,f"test-{i}")
                except ValueError as e: return str(e)
            return snapshot(test)
        with concurrent.futures.ThreadPoolExecutor(2) as e: got=list(e.map(runner,range(2)))
        wins=[x for x in got if isinstance(x,dict)]
        misses=[x for x in got if isinstance(x,str) and "branch changed" in x]
        if len(wins)!=1 or len(misses)!=1: raise ValueError(f"unexpected race: {got}")
        return wins[0]
    source=race(lambda r,w:act(SimpleNamespace(command="register",platform="twitch",vod="123",worker_id=w),r))
    def seedjob(r):
        path="jobs/test.json"
        r.write(path,dict(status="queued",job_id="test",worker_id=None,attempt_id=None,lease_until=None),new=True)
        sha=git("hash-object",path,cwd=r.root)
        r.push("Seed race job")
        return sha
    sha=snapshot(seedjob)
    lease=race(lambda r,w:act(SimpleNamespace(command="claim",job_id="test",worker_id=w,expected_sha=sha,seconds=60),r))
    def verify(r):
        assert r.read("jobs/test.json")["attempt_id"]==lease["job"]["attempt_id"]
        assert r.blob("jobs/test.json")==lease["blob_sha"]
        assert r.read("sources/twitch/123.json")["source_id"]=="twitch/123"
    snapshot(verify)
    print(f"PASS {branch}: one register {source['commit']}; one claim {lease['commit']}. Scratch branch retained for audit.")
if __name__=="__main__":
    if len(sys.argv)!=3: sys.exit(f"usage: {sys.argv[0]} origin factory-race-YYYYMMDD")
    main(*sys.argv[1:])
