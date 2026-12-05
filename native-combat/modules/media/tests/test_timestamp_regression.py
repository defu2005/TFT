"""D002-F001 regression against the real A01 CLI.

No production helpers, no mocks, no TFT footage. Exact Decimal comparisons;
FFprobe's printed pts_time is the canonical oracle, not rational tick division.
"""
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def checked(args):
    result = subprocess.run(args, capture_output=True, text=True, timeout=60)
    if result.returncode or result.stderr.strip():
        raise RuntimeError(f'{args[0]} exit={result.returncode}: {result.stderr}')
    return result.stdout


class TimestampRegression(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.work = Path(self.tmp.name)

    def check_case(self, name, rate, timescale, expected_seconds, expected_ticks,
                   *, vf=None, shift=False):
        video = self.work / 'fixture.mp4'
        base = self.work / 'base.mp4' if shift else video
        args = ['ffmpeg', '-v', 'error', '-nostdin', '-y', '-f', 'lavfi', '-i',
                f'testsrc2=size=64x48:rate={rate}', '-frames:v', '4']
        if vf is not None:
            args += ['-vf', vf]
        # Avoid the unrelated MP4 edit-list frame-count issue during generation.
        # The shifted case uses stream copy below to retain all four frames.
        args += ['-fps_mode', 'passthrough', '-c:v', 'libx264', '-threads', '1',
                 '-bf', '0', '-video_track_timescale', str(timescale),
                 '-movie_timescale', str(timescale), '-use_editlist', '0', str(base)]
        checked(args)
        if shift:
            checked(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-copyts', '-i', str(base),
                     '-map', '0:v:0', '-c', 'copy', '-output_ts_offset', '0.041667',
                     '-video_track_timescale', str(timescale), '-movie_timescale', str(timescale),
                     '-avoid_negative_ts', 'disabled', str(video)])
        probe = json.loads(checked(['ffprobe', '-v', 'error', '-select_streams', 'v:0',
                                    '-show_frames', '-show_streams', '-show_entries',
                                    'frame=pts,pts_time,best_effort_timestamp_time:stream=time_base,width,height,nb_frames',
                                    '-of', 'json', str(video)]))
        rows = probe['frames']
        seconds = [f['pts_time'] for f in rows]
        ticks = [int(f['pts']) for f in rows]
        # Explicit literal preconditions verify the intended fixture, independent of CLI.
        self.assertEqual(seconds, expected_seconds, 'fixture FFprobe PTS changed')
        self.assertEqual([f['best_effort_timestamp_time'] for f in rows], seconds)
        self.assertEqual(ticks, expected_ticks, 'fixture ticks changed')
        self.assertEqual(probe['streams'][0]['time_base'], f'1/{timescale}')
        expected_pts = [Decimal(s) * 1000 for s in seconds]
        expected_rel = [p - expected_pts[0] for p in expected_pts]
        out = self.work / 'frames'
        result = subprocess.run([sys.executable, str(ROOT / 'ingest.py'), str(video),
                                 str(out), '--sha256', sha256(video), '--kind', 'synthetic'],
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, f'CLI failed before timestamp check: {result.stderr}')
        manifest = out / 'manifest.json'
        doc = json.loads(manifest.read_text())
        self.assertEqual(doc['schema'], 'tft.combat.frames.v1')
        self.assertEqual(doc['video_sha256'], sha256(video))
        self.assertEqual((doc['stream']['width'], doc['stream']['height']), (64, 48))
        self.assertEqual(len(doc['frames']), 4)
        self.assertEqual([f['index'] for f in doc['frames']], list(range(4)))
        self.assertEqual([f['file'] for f in doc['frames']], [f'frame-{i:06d}.png' for i in range(4)])
        for f in doc['frames']:
            self.assertTrue((out / f['file']).is_file())
            self.assertIsInstance(f['pts_ms'], str)
            self.assertIsInstance(f['relative_ms'], str)
        actual_pts = [f['pts_ms'] for f in doc['frames']]
        actual_rel = [f['relative_ms'] for f in doc['frames']]
        # Diagnostic receipt only: raw ticks/time_base never form the canonical oracle.
        print('F001_RECEIPT ' + json.dumps({
            'case': name, 'kind': 'synthetic', 'cli_exit': result.returncode,
            'video_sha256': sha256(video), 'manifest_sha256': sha256(manifest),
            'time_base': probe['streams'][0]['time_base'], 'ticks': ticks,
            'ffprobe_pts_time': seconds,
            'expected_pts_ms': [str(p) for p in expected_pts],
            'expected_relative_ms': [str(p) for p in expected_rel],
            'actual_pts_ms': actual_pts, 'actual_relative_ms': actual_rel,
        }, sort_keys=True), flush=True)
        # Independent assertions: a wrong absolute value must not hide wrong relative.
        with self.subTest(field='pts_ms'):
            self.assertEqual([Decimal(s) for s in actual_pts], expected_pts)
        with self.subTest(field='relative_ms'):
            self.assertEqual([Decimal(s) for s in actual_rel], expected_rel)
        with self.subTest(field='canonical_keys'):
            self.assertEqual(set(doc), {'schema', 'video_sha256', 'stream', 'frames'})
            self.assertEqual(set(doc['stream']), {'width', 'height'})
            for frame in doc['frames']:
                self.assertEqual(set(frame), {'index', 'file', 'pts_ms', 'relative_ms'})
        with self.subTest(field='receipt'):
            receipt_file = out / 'receipt.json'
            self.assertTrue(receipt_file.is_file(), 'missing separate receipt')
            receipt = json.loads(receipt_file.read_text())
            self.assertEqual(receipt['video_sha256'], sha256(video))
            self.assertEqual(receipt['manifest_sha256'], sha256(manifest))
            self.assertEqual(receipt['stream']['time_base'], f'1/{timescale}')
            self.assertEqual([f['pts'] for f in receipt['frames']], expected_ticks)
            self.assertEqual([f['ffprobe_best_effort_timestamp_time'] for f in receipt['frames']], seconds)
            for f in receipt['frames']:
                self.assertEqual(f['sha256'], sha256(out / f['file']))
            self.assertTrue(all(f['source_ms'] is None for f in receipt['frames']))

    def test_24_fps(self):
        self.check_case('24fps', 24, 12288,
                        ['0.000000', '0.041667', '0.083333', '0.125000'],
                        [0, 512, 1024, 1536])

    def test_60_fps(self):
        self.check_case('60fps', 60, 60000,
                        ['0.000000', '0.016667', '0.033333', '0.050000'],
                        [0, 1000, 2000, 3000])

    def test_vfr_fractional(self):
        self.check_case('vfr', 24, 12288,
                        ['0.000000', '0.041667', '0.125000', '0.166667'],
                        [0, 512, 1536, 2048], vf='setpts=N+floor(N/2)')

    def test_nonzero_first_pts(self):
        self.check_case('nonzero', 24, 12288,
                        ['0.041667', '0.083333', '0.125000', '0.166667'],
                        [512, 1024, 1536, 2048], shift=True)


if __name__ == '__main__':
    unittest.main()
