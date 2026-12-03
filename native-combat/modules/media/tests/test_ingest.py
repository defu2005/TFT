import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_video(path, *args):
    subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-y', *args, str(path)],
                   check=True, capture_output=True)
    return path


class MediaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.work = Path(self.tmp.name)
        self.video = make_video(self.work / 'vfr.mkv', '-f', 'lavfi', '-i',
                                'testsrc2=size=64x48:rate=25:duration=0.12',
                                '-vf', r'setpts=if(eq(N\,2)\,3\,N)',
                                '-fps_mode', 'passthrough', '-c:v', 'ffv1')
        self.out = self.work / 'frames'

    def cli(self, source=None, digest=None, extra=()):
        source = source if source is not None else self.video
        digest = digest if digest is not None else sha(source)
        return subprocess.run([sys.executable, str(ROOT / 'ingest.py'), str(source),
                               str(self.out), '--sha256', digest, '--kind', 'synthetic',
                               *extra], text=True, capture_output=True)

    def manifest(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads((self.out / 'manifest.json').read_text())

    def reject(self, result, code):
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(code, result.stderr)
        self.assertFalse(self.out.exists(), 'partial output was published')

    def test_vfr_pts(self):
        doc = self.manifest(self.cli())
        self.assertEqual(doc['schema'], 'tft.combat.frames.v1')
        self.assertEqual(doc['video_sha256'], sha(self.video))
        self.assertEqual(doc['frame_count'], 3)
        self.assertEqual([Decimal(f['pts_ms']) for f in doc['frames']], [0, 40, 120])
        self.assertEqual([Decimal(f['relative_ms']) for f in doc['frames']], [0, 40, 120])
        self.assertEqual([f['index'] for f in doc['frames']], [0, 1, 2])
        self.assertEqual([f['pts'] for f in doc['frames']], [0, 40, 120])
        self.assertEqual(doc['stream']['time_base'], '1/1000')
        for f in doc['frames']:
            image = self.out / f['file']
            self.assertEqual(image.read_bytes()[:8], b'\x89PNG\r\n\x1a\n')
            self.assertEqual(f['sha256'], sha(image))
        self.assertEqual(doc['source']['kind'], 'synthetic')
        self.assertFalse(doc['source']['eligible_for_real_evidence'])
        self.assertIsNone(doc['cut_offset_ms'])
        self.assertTrue(all(f['source_ms'] is None for f in doc['frames']))

    def test_cut_offset(self):
        video = make_video(self.work / 'shift.mkv', '-f', 'lavfi', '-i',
                           'testsrc2=size=64x48:rate=25:duration=0.12', '-vf',
                           r'setpts=if(eq(N\,2)\,5\,N+2)', '-fps_mode', 'passthrough',
                           '-c:v', 'ffv1')
        doc = self.manifest(self.cli(video, extra=('--cut-offset-ms', '1500')))
        self.assertEqual([Decimal(f['pts_ms']) for f in doc['frames']], [80, 120, 200])
        self.assertEqual([Decimal(f['source_ms']) for f in doc['frames']], [1500, 1540, 1620])
        self.assertEqual([Decimal(f['relative_ms']) for f in doc['frames']], [0, 40, 120])

    def test_bad_hash(self):
        self.reject(self.cli(digest='0' * 64), 'HASH_MISMATCH')

    def test_missing_clip(self):
        self.reject(self.cli(self.work / 'missing.mp4', '0' * 64), 'MISSING_CLIP')

    def test_oversized_clip(self):
        long = make_video(self.work / 'long.mkv', '-f', 'lavfi', '-i',
                          'color=black:size=16x16:rate=1:duration=121', '-c:v', 'ffv1')
        self.reject(self.cli(long), 'CLIP_LIMIT')

    def test_partial_decode(self):
        complete = make_video(self.work / 'full.mp4', '-f', 'lavfi', '-i',
                              'testsrc2=size=128x96:rate=25:duration=0.4',
                              '-c:v', 'libx264', '-movflags', '+faststart')
        damaged = self.work / 'truncated.mp4'
        damaged.write_bytes(complete.read_bytes()[:-250])
        self.reject(self.cli(damaged), 'DECODE_FAILED')

    def test_missing_decoded_frame(self):
        self.assertTrue((ROOT / "ingest.py").is_file(), "extractor not implemented")
        sys.path.insert(0, str(ROOT))
        self.addCleanup(sys.path.remove, str(ROOT))
        import ingest
        real_run = subprocess.run
        def lose_frame(args, *a, **kw):
            result = real_run(args, *a, **kw)
            if args[0] == 'ffmpeg' and result.returncode == 0:
                Path(args[-1].replace('%06d', '000001')).unlink()
            return result
        with patch.object(ingest.subprocess, 'run', side_effect=lose_frame):
            with self.assertRaisesRegex(ingest.MediaError, 'DECODE_FAILED'):
                ingest.extract(self.video, self.out, sha(self.video), kind='synthetic')
        self.assertFalse(self.out.exists())

    def test_missing_real_metadata(self):
        self.reject(self.cli(extra=('--kind', 'video')), 'PROVENANCE_REQUIRED')

    def test_existing_output(self):
        self.out.mkdir()
        keep = self.out / 'keep.txt'
        keep.write_text('untouched')
        result = self.cli()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('OUTPUT_EXISTS', result.stderr)
        self.assertEqual(list(self.out.iterdir()), [keep])
        self.assertEqual(keep.read_text(), 'untouched')

    def test_valid_mp4(self):
        mp4 = make_video(self.work / 'sample.mp4', '-f', 'lavfi', '-i',
                         'testsrc2=size=64x48:rate=25:duration=0.12',
                         '-c:v', 'libx264', '-movflags', '+faststart')
        doc = self.manifest(self.cli(mp4))
        self.assertEqual(doc['stream']['codec_name'], 'h264')
        self.assertEqual(doc['video_size_bytes'], mp4.stat().st_size)
        self.assertEqual([Decimal(f['pts_ms']) for f in doc['frames']], [0, 40, 80])


if __name__ == '__main__':
    unittest.main()
