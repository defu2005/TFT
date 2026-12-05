"""Offline evidence ingestion, preserving decoded presentation timestamps.
No network access, source authentication, game labeling, or combat-time inference.
"""
import argparse
from decimal import Decimal, InvalidOperation, localcontext
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

MAX_BYTES = 512 * 1024 * 1024
MAX_SECONDS = 120
MAX_FRAMES = 14400
MAX_PIXELS = 4096 * 2160
# Only local video containers; do not follow playlists or network protocols.
INPUT_OPTIONS = ['-protocol_whitelist', 'file', '-format_whitelist', 'mov,matroska,webm']


class MediaError(ValueError):
    pass


def fail(code, detail):
    raise MediaError(f'{code}: {detail}')


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def decimal_string(fraction):
    # Receipt-only declared source offset/mapping; not the canonical PTS oracle.
    with localcontext() as ctx:
        ctx.prec = 50
        return format(Decimal(fraction.numerator) / Decimal(fraction.denominator), 'f')


def run(args, timeout):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        fail('TOOL_FAILED', f'{args[0]}: {type(e).__name__}')


def probe(src, *options):
    result = run(['ffprobe', '-v', 'error', *INPUT_OPTIONS, '-err_detect', 'explode',
                  '-select_streams', 'v:0', *options, '-of', 'json', str(src)], 120)
    if result.returncode or result.stderr.strip():
        fail('DECODE_FAILED', 'ffprobe reported an error')
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        fail('DECODE_FAILED', 'ffprobe output is not JSON')


def extract(video, output, expected_sha256, *, kind, source_url=None, rights=None,
            set_id=None, patch=None, cut_offset_ms=None):
    src, out = Path(video).resolve(), Path(output).absolute()
    if not src.is_file():
        fail('MISSING_CLIP', 'input must be an existing local file')
    if out.exists() or out.is_symlink():
        fail('OUTPUT_EXISTS', 'refusing to overwrite output')
    if not re.fullmatch(r'[0-9a-fA-F]{64}', expected_sha256):
        fail('HASH_MISMATCH', 'expected SHA-256 must have 64 hex characters')
    if kind not in ('synthetic', 'video'):
        fail('PROVENANCE_REQUIRED', 'kind must be synthetic or video')
    if kind == 'video' and any(not isinstance(x, str) or not x.strip() or
                               x.strip().lower() in ('unknown', 'unverified', 'n/a')
                               for x in (source_url, rights, set_id, patch)):
        fail('PROVENANCE_REQUIRED', 'video needs source URL/ID, rights, set and patch')
    try:
        offset = None if cut_offset_ms is None else Fraction(Decimal(str(cut_offset_ms)))
        if offset is not None and offset < 0:
            raise ValueError('negative')
    except (InvalidOperation, ValueError, OverflowError):
        fail('INVALID_OFFSET', 'offset must be finite and nonnegative, or omitted')
    size = src.stat().st_size
    if not 0 < size <= MAX_BYTES:
        fail('CLIP_LIMIT', 'input must be nonempty and <= 512 MiB')
    digest = sha(src)
    if digest != expected_sha256.lower():
        fail('HASH_MISMATCH', 'local file differs from expected SHA-256')

    meta = probe(src, '-show_streams', '-show_format')
    try:
        streams = meta['streams']
        if len(streams) != 1:
            raise ValueError('no selected stream')
        stream = streams[0]
        w, h = int(stream['width']), int(stream['height'])
        tb = Fraction(stream['time_base'])
        duration = Decimal(meta['format']['duration'])
        if not duration.is_finite() or tb <= 0 or w <= 0 or h <= 0:
            raise ValueError('invalid')
        if stream.get('disposition', {}).get('attached_pic', 0):
            raise ValueError('attached cover art')
        count = int(stream['nb_frames']) if stream.get('nb_frames') not in (None, 'N/A') else None
    except (KeyError, ValueError, TypeError, InvalidOperation, ZeroDivisionError):
        fail('DECODE_FAILED', 'missing or invalid video stream metadata')
    if not 0 < duration <= MAX_SECONDS or w * h > MAX_PIXELS or (count is not None and count > MAX_FRAMES):
        fail('CLIP_LIMIT', 'limit 120 seconds, 14400 frames and 4096x2160 pixels')

    rows = probe(src, '-show_frames', '-show_entries',
                 'frame=pts,best_effort_timestamp,best_effort_timestamp_time,width,height')['frames']
    if not rows or len(rows) > MAX_FRAMES:
        fail('CLIP_LIMIT' if rows else 'DECODE_FAILED', 'no frames or frame limit exceeded')
    if count is not None and count != len(rows):
        fail('DECODE_FAILED', 'declared frame count differs from probed count')
    try:
        ticks = [int(f['pts']) for f in rows]
        if any(int(f['best_effort_timestamp']) != t or
               (int(f['width']), int(f['height'])) != (w, h) for f, t in zip(rows, ticks)):
            raise ValueError('estimated PTS or varying resolution')
        if ticks != sorted(ticks):
            raise ValueError('nonmonotonic')
        # Canonical V1 uses the actual FFprobe decimal representation, not
        # a separately rounded rational conversion. Preserve both in receipt.
        printed_times = [f['best_effort_timestamp_time'] for f in rows]
        if any(not isinstance(t, str) for t in printed_times):
            raise ValueError('missing decimal timestamp')
        pts_ms = [Decimal(t) * 1000 for t in printed_times]
        if any(not t.is_finite() for t in pts_ms) or pts_ms != sorted(pts_ms):
            raise ValueError('invalid decimal timestamp')
    except (KeyError, TypeError, ValueError, InvalidOperation):
        fail('DECODE_FAILED', 'missing/estimated/nonmonotonic PTS or changing dimensions')
    times = [Fraction(t) * tb for t in ticks]
    if times[-1] - times[0] > MAX_SECONDS:
        fail('CLIP_LIMIT', 'presentation time span exceeds 120 seconds')

    out.parent.mkdir(parents=True, exist_ok=True)
    # Conservative preflight for PNG data, rather than silently downsampling.
    if shutil.disk_usage(out.parent).free < w * h * len(ticks) * 4 + 1024 * 1024:
        fail('CLIP_LIMIT', 'insufficient disk for lossless frames; use a shorter clip')
    with tempfile.TemporaryDirectory(prefix='.a01-', dir=out.parent) as temp:
        temp = Path(temp)
        frames_dir = temp / 'frames'
        frames_dir.mkdir()
        result = run(['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'info', '-xerror',
                      '-err_detect', 'explode', '-copyts', *INPUT_OPTIONS, '-noautorotate',
                      '-i', str(src), '-map', '0:v:0', '-an', '-sn', '-dn',
                      '-filter_threads', '1', '-vf', 'showinfo=checksum=0',
                      '-fps_mode', 'passthrough', '-c:v', 'png', '-threads', '1',
                      '-start_number', '0', str(frames_dir / 'frame-%06d.png')], 600)
        if result.returncode:
            fail('DECODE_FAILED', 'ffmpeg exited unsuccessfully')
        # Verify that ffmpeg's presentation order and time base agree with ffprobe.
        bases = re.findall(r'config in time_base: (\d+/\d+)', result.stderr)
        seen = re.findall(r'\bn:\s*(\d+)\s+pts:\s*(-?\d+)\s+pts_time:', result.stderr)
        if len(bases) != 1 or len(seen) != len(ticks):
            fail('DECODE_FAILED', 'missing or ambiguous decoder timestamps')
        decoded_tb = Fraction(bases[0])
        if any(int(n) != i or Fraction(int(t)) * decoded_tb != times[i]
               for i, (n, t) in enumerate(seen)):
            fail('DECODE_FAILED', 'decoder/probe PTS disagreement')
        paths = sorted(frames_dir.glob('frame-*.png'))
        if [p.name for p in paths] != [f'frame-{i:06d}.png' for i in range(len(ticks))]:
            fail('DECODE_FAILED', 'decoded frame sequence is incomplete')
        if sha(src) != digest or src.stat().st_size != size:
            fail('HASH_MISMATCH', 'input changed during decoding')
        frames, receipt_frames = [], []
        for i, p in enumerate(paths):
            with p.open('rb') as f:
                if f.read(8) != b'\x89PNG\r\n\x1a\n':
                    fail('DECODE_FAILED', 'invalid PNG header')
            relative = pts_ms[i] - pts_ms[0]
            frames.append({'index': i, 'file': p.name,
                           'pts_ms': format(pts_ms[i], 'f'),
                           'relative_ms': format(relative, 'f')})
            receipt_frames.append({'index': i, 'file': p.name, 'pts': ticks[i],
                                   'ffprobe_best_effort_timestamp_time': printed_times[i],
                                   'source_ms': None if offset is None else decimal_string(offset + Fraction(relative)),
                                   'sha256': sha(p)})
        doc = {'schema': 'tft.combat.frames.v1', 'video_sha256': digest,
               'stream': {'width': w, 'height': h}, 'frames': frames}
        manifest = frames_dir / 'manifest.json'
        manifest.write_text(json.dumps(doc, indent=2) + '\n', encoding='utf-8')
        receipt = {'schema': 'a01.media_ingest.receipt.v1', 'video_sha256': digest,
                   'manifest_sha256': sha(manifest),
                   'video_size_bytes': size, 'frame_count': len(frames),
                   'stream': {k: stream[k] for k in ('width', 'height', 'codec_name', 'time_base', 'index')},
                   'format_duration_seconds': str(duration),
                   'source': {'kind': kind, 'url': source_url, 'rights': rights, 'set': set_id,
                              'patch': patch, 'eligible_for_real_evidence': False},
                   'cut_offset_ms': None if offset is None else decimal_string(offset),
                   'source_mapping': {'kind': 'unknown' if offset is None else 'declared_contiguous_offset',
                                      'verified': False},
                   'frames': receipt_frames}
        (frames_dir / 'receipt.json').write_text(json.dumps(receipt, indent=2) + '\n', encoding='utf-8')
        if out.exists() or out.is_symlink():
            fail('OUTPUT_EXISTS', 'output appeared during decoding')
        frames_dir.rename(out)
    return doc


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('video'); p.add_argument('output')
    p.add_argument('--sha256', required=True)
    p.add_argument('--kind', required=True, choices=['synthetic', 'video'])
    p.add_argument('--source-url'); p.add_argument('--rights'); p.add_argument('--set', dest='set_id')
    p.add_argument('--patch'); p.add_argument('--cut-offset-ms')
    a = p.parse_args()
    try:
        doc = extract(a.video, a.output, a.sha256, kind=a.kind, source_url=a.source_url,
                      rights=a.rights, set_id=a.set_id, patch=a.patch, cut_offset_ms=a.cut_offset_ms)
        receipt = json.loads((Path(a.output) / 'receipt.json').read_text(encoding='utf-8'))
    except (MediaError, OSError, KeyError, ValueError) as e:
        print(str(e), file=sys.stderr)
        return 1
    print(json.dumps({'schema': doc['schema'], 'video_sha256': doc['video_sha256'],
                      'video_size_bytes': receipt['video_size_bytes'], 'frame_count': receipt['frame_count'],
                      'stream': receipt['stream'], 'source_kind': receipt['source']['kind']}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
