# A01: native combat video ingest

Standalone, offline Python CLI for original local video bytes. It implements an additive `tft.combat.frames.v1` manifest compatible with the baseline fields (`video_sha256`, `stream.width/height`, `frames[].index/file/pts_ms/relative_ms`). It does not label game events, authenticate source rights, identify a patch from pixels, or certify evidence. A00 owns shared integration contracts; A02/A03/A04 may consume this manifest subject to their audit.

## Dependencies and use

Python >=3.11, FFmpeg and ffprobe on PATH, PNG encoder, H.264 (libx264) and FFV1 encoders for tests. Verified with Python 3.13.5 and FFmpeg/ffprobe 7.1.5. No pip packages or network access required.

```sh
cd native-combat/modules/media
python3 -m unittest discover -s tests -v
mkdir -p scratch
# A locally generated test pattern, NOT TFT evidence:
ffmpeg -v error -f lavfi -i 'testsrc2=size=64x48:rate=25:duration=0.12' -vf 'setpts=if(eq(N\,2)\,3\,N)' -fps_mode passthrough -c:v ffv1 scratch/vfr.mkv
sha256sum scratch/vfr.mkv
python3 ingest.py scratch/vfr.mkv scratch/example --sha256 "$(sha256sum scratch/vfr.mkv | cut -d' ' -f1)" --kind synthetic
```

For an authorized real clip, download original bytes on a machine with access (e.g. browser Download in Google Drive, without changing sharing). Record SHA-256 at the trusted source before transferring; compare it after download. Supply the exact set and patch and a non-secret source identifier plus the actual permission/license statement. Replace the placeholders with independently known values:

```sh
python3 ingest.py "$LOCAL_CLIP" scratch/clip-001 --sha256 "$EXPECTED_SHA256" \
  --kind video --source-url "$SOURCE_ID" --rights "$RIGHTS" \
  --set "$SET" --patch "$PATCH" --cut-offset-ms "$CUT_OFFSET_MS"
```

Omit `--cut-offset-ms` if unknown, not zero. If the clip is the original file and its first decoded frame defines source time zero, explicitly pass 0. If it is a contiguous unretimed excerpt, the offset is the source timeline ms of its first decoded frame. For cut/transcoded files record the derivative hash, original hash, cutting command and independently verified mapping outside Git. Do not use time-scaled, edited or concatenated footage as a contiguous excerpt. When exact patch/rights are unknown, leave the real ingest gate blocked; do not use `--kind synthetic` to disguise real footage. Do not commit source videos, frames, manifests with private metadata, credentials or signed URLs. Output to ignored `scratch/` or outside the repository. Existing output is never overwritten.

## Manifest semantics

- `video_sha256`, `video_size_bytes`: the exact input file, checked before and after decoding against expected SHA-256. Local self-computed expected hash proves repeatability, not authenticity of remote bytes; verify an independent source digest for transfers.
- `stream.index`, `width`, `height`, `codec_name`, `time_base`; only the first video stream, raw orientation (no autorotate), constant dimensions and declared dimensions must agree with decoded frames.
- `frames[].index`, `file`, `sha256`: zero-based presentation order, exact PNG bytes. `pts` is original integer frame PTS; `stream.time_base` is seconds per tick. These are the canonical exact rational representation. `pts_ms` and `relative_ms` are decimal strings (50 significant digits for repeating rational values); relative time starts at the first decoded frame, not combat zero. No constant-FPS interpolation. `source_ms` is cut offset + relative time, or null if offset unknown.
- `source.kind`, `url`, `rights`, `set`, `patch`: caller declarations; `eligible_for_real_evidence` is always false at ingest, because only independent provenance and labeling audit can establish eligibility. Real metadata is required but not independently validated by this module. Synthetic remains synthetic.
- `frame_count`, `format_duration_seconds`, `cut_offset_ms`: checked counts/duration and declared mapping.

## Fail-closed validation and limits

Local MP4/MOV/Matroska/WebM only. Limits: 512 MiB, 120 seconds, 14,400 frames, 4096*2160 pixels/frame, sufficient free disk for conservative 4 bytes/pixel/frame. Extract all frames, no resizing or FPS resampling. ffprobe must report no errors and supply original PTS equal to best-effort PTS; ffmpeg uses `-copyts`, `-fps_mode passthrough`, `-xerror`, `-err_detect explode`, and `showinfo`. Compare presentation index and exact timestamp fractions against ffprobe, compare decoded PNG sequence/count and any declared `nb_frames`, check PNG signatures and hashes, then publish manifest and frames as a directory only after success. Failed runs do not publish a partial output directory. Use short clips if limits fail; do not discard frames to pass. Stream declared resolution/PTS/count disagreements, including legitimate MP4 edit lists, are conservatively rejected until a separate supported policy is audited. A decoder can silently accept some damaged sources; a trusted original hash and/or independent count is essential. No reconstruction of hidden game state or combat-time alignment.

## Remote retrieval

This CLI deliberately does not embed credentials or download from URLs. Drive/GitHub connectors can discover project files and may return authenticated file references; if a file reference cannot be materialized by the session, download to local storage via the provider UI and run the CLI. Do not publish the reference or signed URL. See HANDOFF for the current observed connector tests and blockers. Do not infer raw download from a successful metadata lookup.
