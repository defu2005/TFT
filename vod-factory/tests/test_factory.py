import concurrent.futures as cf
import datetime as dt
import hashlib
import json
from pathlib import Path
import subprocess
import shutil
import sys
import tempfile
import threading
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import factory as f

class Remote(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root=Path(d.name)
        self.remote=self.root/"origin.git"
        f.git("init","-q","--bare","--initial-branch=main",str(self.remote))
        self.seed=self.root/"seed"; self.seed.mkdir()
        f.git("init","-q","-b","main",cwd=self.seed)
        f.git("-c","user.name=Fixture","-c","user.email=test@example.invalid","commit","-q","--allow-empty","-m","Seed",cwd=self.seed)
        f.git("remote","add","origin",str(self.remote),cwd=self.seed)
        f.git("push","-q","origin","main",cwd=self.seed)

    def repo(self,key):
        d=self.root/key; d.mkdir()
        # Use real remote fetch/push; route URL lookup to the fixture checkout.
        return self.real_repo(d)

    def real_repo(self,d):
        r=f.Repo.__new__(f.Repo); r.root=d; r.ref="refs/heads/main"; r.url=str(self.remote)
        f.git("init","-q",cwd=d)
        f.git("fetch","-q",r.url,r.ref,cwd=d)
        r.head=f.git("rev-parse","FETCH_HEAD",cwd=d)
        f.git("checkout","-q","--detach",r.head,cwd=d)
        return r

    def race(self,func):
        barrier=threading.Barrier(2)
        def run(i):
            r=self.repo(f"race-{i}")
            barrier.wait(timeout=10)
            try: return func(r,i)
            except (ValueError,FileExistsError) as e: return e
        with cf.ThreadPoolExecutor() as pool:
            results=list(pool.map(run,range(2)))
        self.assertEqual(sum(not isinstance(x,Exception) for x in results),1,results)
        self.assertRegex(str(next(x for x in results if isinstance(x,Exception))),"branch changed")
        return next(x for x in results if not isinstance(x,Exception))

    def args(self,**kw):
        from types import SimpleNamespace
        return SimpleNamespace(job_id="test",seconds=60,**kw)

    def test_two_registration_pushes_same_path(self):
        win=self.race(lambda r,i:f.act(self.args(command="register",platform="twitch",vod="123",worker_id=f"worker-{i}"),r))
        r=self.repo("check")
        self.assertEqual(win["commit"],r.head)
        self.assertEqual(len(list((r.root/"sources").rglob("*.json"))),1)
        with self.assertRaises(FileExistsError):
            f.act(self.args(command="register",platform="twitch",vod="123",worker_id="third"),r)

    def seedjob(self,expired=False):
        r=self.repo("jobsetup")
        job=dict(job_id="test",status="leased" if expired else "queued",worker_id="old",attempt_id="attempt-old",
            lease_until=(f.now()-dt.timedelta(seconds=10)).isoformat(),skill_sha256="a"*64,accepted_result=None)
        r.write("jobs/test.json",job,new=True)
        r.write("manifests/test.json",dict(clip_start_ns=0,clip_end_ns=230,core_start_ns=30,core_end_ns=200,
            frames=23,media_sha256="b"*64),new=True)
        sha=f.git("hash-object","jobs/test.json",cwd=r.root)
        r.push("Create test job")
        return sha

    def test_competing_claims_and_stale_update(self):
        initial=self.seedjob()
        win=self.race(lambda r,i:f.act(self.args(command="claim",worker_id=f"worker-{i}",expected_sha=initial),r))
        r=self.repo("check")
        with self.assertRaisesRegex(ValueError,"stale blob"):
            f.act(self.args(command="claim",worker_id="third",expected_sha=initial),r)
        j=win["job"]
        self.assertEqual(r.read("jobs/test.json"),j)
        with self.assertRaisesRegex(ValueError,"live lease"):
            f.act(self.args(command="renew",worker_id="third",attempt_id=j["attempt_id"],expected_sha=win["blob_sha"]),r)

    def test_reclaim_and_atomic_submission(self):
        init=self.seedjob(expired=True)
        win=f.act(self.args(command="claim",worker_id="new",expected_sha=init),self.repo("reclaim"))
        r=self.repo("check")
        with self.assertRaisesRegex(ValueError,"live lease"):
            f.act(self.args(command="fail",worker_id="old",attempt_id="attempt-old",expected_sha=win["blob_sha"],reason="late"),r)
        out=self.root/"submission";out.mkdir()
        ev=dict(id="e",asset="frame-3.png",frame=3,asset_sha256="a"*64,vod_ns=30)
        b=dict(decoded_frames=23,decode_scan_s=2,semantic_review_s=None,wall_s=4,measurement_notes="test",accuracy="not_measured")
        for name,data in {"evidence.json":[ev],"benchmark.json":b,"feedback.json":[]}.items():
            (out/name).write_text(f.obj(data))
        (out/"events.jsonl").write_text("")
        line=dict(id="sample",vod_ns=200,status="observed",evidence_ids=["e"])
        (out/"timeline.jsonl").write_text(json.dumps(line)+"\n")
        submit=self.args(command="submit",worker_id="new",attempt_id=win["job"]["attempt_id"],
                         expected_sha=win["blob_sha"],directory=out)
        with self.assertRaisesRegex(ValueError,"outside owned core"):
            f.act(submit,r)
        line["vod_ns"]=30
        (out/"timeline.jsonl").write_text(json.dumps(line)+"\n")
        new=f.act(submit,r)
        self.assertEqual(new["job"]["status"],"submitted")
        check=self.repo("done")
        accepted=check.read("jobs/test.json")["accepted_result"]
        self.assertEqual(check.read(f"{accepted}/submission.json")["hashes"]["timeline.jsonl"],hashlib.sha256((out/"timeline.jsonl").read_bytes()).hexdigest())
        self.assertTrue((check.root/f"feedback/test/{submit.attempt_id}.json").exists())
        with self.assertRaisesRegex(ValueError,"stale blob"):
            f.act(submit,check)


class Cutter(unittest.TestCase):
    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"requires FFmpeg")
    def test_default_180_and_context(self):
        root=Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as d:
            source=Path(d)/"sample.mp4"; target=Path(d)/"cut"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","testsrc2=size=32x32:rate=1",
                "-t","185","-c:v","libx264","-threads:v","1",str(source)],check=True)
            subprocess.run([sys.executable,str(root/"tools/clip.py"),str(source),"twitch/123","0","0","185",
                str(target),"--anchor-note","test"],check=True,capture_output=True)
            a,b=[json.loads(p.read_text()) for p in sorted(target.glob("*.json"))]
            self.assertEqual((a["frames"],b["frames"]),(183,8))
            self.assertEqual((a["core_end_ns"],b["core_start_ns"]),(180*10**9,180*10**9))
            self.assertEqual((a["clip_end_ns"],b["clip_start_ns"]),(183*10**9,177*10**9))
            self.assertTrue(a["exact_pts_and_pixels_verified"] and b["exact_pts_and_pixels_verified"])

if __name__=="__main__": unittest.main(verbosity=2)
