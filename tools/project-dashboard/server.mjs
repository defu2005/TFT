import { createServer } from 'node:http';
import { spawn } from 'node:child_process';
import { createHash, randomUUID } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const assets = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(assets, '../..');
const base = process.env.TFT_DASHBOARD_HOME || path.join(
  process.env.LOCALAPPDATA ?? path.resolve(root, '.local'), 'tft-coach',
);
const directory = path.join(base, 'dashboard');
const runs = path.join(base, 'live-normal-matches');
const checkpoint = path.join(base, 'hud-shared-v1', 'hud-student-aggregated.npz');
const teacher = path.join(base, 'combined-tool-v1', 'combined-student.npz');
const reference = process.env.TFT_DASHBOARD_REFERENCE || path.join(directory, 'planning-reference.png');
const python = process.env.TFT_DASHBOARD_PYTHON || 'python';
const engine = readJson(path.join(directory, 'training-runtime.json'));
const trainingPython = process.env.TFT_DASHBOARD_TRAIN_PYTHON || engine?.python;
const goat = process.env.TFT_GOAT_DIR || engine?.goat;
const host = '127.0.0.1';
const port = 8765;
const origin = 'http://' + host + ':' + port;
const token = randomUUID();
const liveEvidence = readJson(path.join(root, 'manifests/evidence/m1-live-normal-checkpoint-pilot.json'));
const jobs = new Map();

fs.mkdirSync(directory, { recursive: true });
fs.mkdirSync(runs, { recursive: true });

const routes = new Map([
  ['/', ['index.html', 'text/html; charset=utf-8']],
  ['/dashboard.css', ['dashboard.css', 'text/css; charset=utf-8']],
  ['/dashboard.js', ['dashboard.js', 'text/javascript; charset=utf-8']],
]);
const types = ['live', 'train'];
const file = (kind, suffix) => path.join(directory, kind + '.' + suffix);
const logFile = job => path.join(directory, job.id + '.log');
const stopFile = job => path.join(directory, job.id + '.stop');

function readJson(filename) {
  try { return JSON.parse(fs.readFileSync(filename, 'utf8')); } catch { return null; }
}

function save(filename, data) {
  fs.writeFileSync(filename + '.tmp', JSON.stringify(data));
  fs.renameSync(filename + '.tmp', filename);
}

function pidExists(pid) {
  if (!Number.isSafeInteger(pid) || pid < 1) return false;
  try { process.kill(pid, 0); return true; } catch (error) { return error.code !== 'ESRCH'; }
}

function finish(job, state, exitCode, message) {
  Object.assign(job, { state, exitCode, message, endedAt: new Date().toISOString() });
  try {
    save(file(job.kind, 'last.json'), job);
    fs.rmSync(file(job.kind, 'lock'), { force: true });
    jobs.delete(job.kind);
  } catch (error) {
    job.state = 'blocked';
    job.message = 'Không lưu được trạng thái phiên. Kiểm tra thư mục dashboard trước khi chạy lại.';
    console.error(error);
  }
}

function getJob(kind) {
  const own = jobs.get(kind)?.job;
  if (own) {
    if (busy(own) && own.state !== 'blocked' && fs.existsSync(stopFile(own))) own.state = 'stopping';
    return own;
  }
  const lockPath = file(kind, 'lock');
  const lock = readJson(lockPath);
  if (!lock && fs.existsSync(lockPath)) {
    return { kind, state: 'blocked', message: 'Không đọc được khóa phiên. Kiểm tra tệp ' + lockPath };
  }
  if (lock) {
    // The previous dashboard may have left its child running. PID reuse must
    // never let the dashboard kill a process or start a second runner.
    if (!lock.pid || pidExists(lock.pid)) {
      return { ...lock, state: fs.existsSync(stopFile(lock)) ? 'stopping' : 'unknown' };
    }
    finish(lock, 'unknown_exit', null, 'Dashboard trước mất kết nối. Xem log để xác nhận kết quả.');
  }
  return readJson(file(kind, 'last.json'));
}

function digest(filename) {
  return fs.existsSync(filename) ? createHash('sha256').update(fs.readFileSync(filename)).digest('hex') : null;
}

function prerequisites(kind) {
  const expected = liveEvidence?.runs?.[0]?.checkpointSha256;
  if (kind === 'live') {
    if (process.platform !== 'win32') return 'Runner Live cần Windows.';
    if (!fs.existsSync(checkpoint)) return 'Thiếu checkpoint HUD đã xác minh.';
    if (!expected || digest(checkpoint) !== expected) return 'Checkpoint không khớp bản đã kiểm thử trên Live.';
    if (!fs.existsSync(reference)) return 'Thiếu ảnh hiệu chuẩn bàn TFT 1920×1080.';
  } else {
    if (!fs.existsSync(teacher)) return 'Thiếu checkpoint teacher local.';
    if (!trainingPython || !fs.existsSync(trainingPython)) return 'Thiếu Python venv dùng cho mô phỏng.';
    if (!goat || !fs.existsSync(path.join(goat, 'src/tft_goat'))) return 'Thiếu checkout TFT_GOAT dùng cho mô phỏng.';
  }
  return null;
}

function busy(job) {
  return ['starting', 'running', 'stopping', 'unknown', 'blocked'].includes(job?.state);
}

function start(kind, resume = false) {
  const previous = getJob(kind);
  if (busy(previous)) return [409, 'Đã có phiên đang hoạt động.'];
  if (resume && !['stopped', 'failed'].includes(previous?.state)) return [409, 'Cần phiên Normal đã dừng để nối tiếp.'];
  const reason = prerequisites(kind);
  if (reason) return [409, reason];
  const id = kind + '-' + new Date().toISOString().replace(/[^0-9]/g, '').slice(0, 14) + '-' + randomUUID().slice(0, 8);
  const job = { id, kind, startedAt: new Date().toISOString(), state: 'starting',
    output: path.join(kind === 'live' ? runs : directory, id) };
  const lockPath = file(kind, 'lock');
  try {
    fs.writeFileSync(lockPath, JSON.stringify(job), { flag: 'wx' });
  } catch (error) {
    if (error.code === 'EEXIST') return [409, 'Đã có phiên đang hoạt động.'];
    throw error;
  }
  const args = kind === 'live' ? [
    '-u', 'scripts/live_normal_runner.py', '--output', job.output, '--foreground-timeout', '25',
    '--checkpoint', checkpoint, '--planning-reference', reference, '--stop-file', stopFile(job),
  ] : [
    '-u', 'tft-sim/scripts/distill_hud_student.py', teacher, job.output, '--shared-offers', '--progress', '--stop-file', stopFile(job),
  ];
  if (resume) args.push('--resume-normal-from', previous.output, '--resume-recovery');
  // Every labelled planning-reference-*.png in the dashboard folder (except the primary) is an
  // additional reference; the runner accepts a frame only when view and phase match the same one.
  const additionals = process.env.TFT_DASHBOARD_ADDITIONAL_REFERENCE
    ? [process.env.TFT_DASHBOARD_ADDITIONAL_REFERENCE]
    : fs.existsSync(directory)
      ? fs.readdirSync(directory)
        .filter(name => /^planning-reference-.+\.png$/.test(name))
        .map(name => path.join(directory, name))
        .filter(file => path.resolve(file) !== path.resolve(reference))
        .sort()
      : [];
  if (kind === 'live') {
    for (const additional of additionals) {
      if (fs.existsSync(additional)) args.push('--additional-planning-reference', additional);
    }
  }
  if (kind === 'live') {
    const lootManifest = path.join(directory, 'loot-templates-v1.json');
    if (fs.existsSync(lootManifest)) args.push('--loot-manifest', lootManifest);
    const loot = readJson(path.join(directory, 'loot-calibration.json'));
    const lootReference = path.join(directory, 'loot-blue-1920.png');
    const boxes = [loot?.referenceBox, loot?.searchBox];
    if (!fs.existsSync(lootManifest) && fs.existsSync(lootReference) && boxes.every(box => Array.isArray(box) && box.length === 4 && box.every(Number.isSafeInteger))) {
      args.push('--loot-reference', lootReference, '--loot-reference-box', ...loot.referenceBox.map(String),
        '--loot-search-box', ...loot.searchBox.map(String));
    }
  }
  let fd, child;
  try {
    fd = fs.openSync(logFile(job), 'wx');
    const env = { ...process.env, OPENBLAS_NUM_THREADS: '1', OMP_NUM_THREADS: '2', PYTHONIOENCODING: 'utf-8' };
    if (kind === 'train') {
      env.PYTHONPATH = [path.join(root, 'tft-sim/src'), path.join(goat, 'src')].join(path.delimiter);
      env.TFT_GOAT_DIR = goat;
      delete env.GPT_WEB_GATEWAY_API_KEY;
    }
    child = spawn(kind === 'live' ? python : trainingPython, args, {
      cwd: root, stdio: ['ignore', fd, fd], windowsHide: true, env,
    });
  } catch (error) {
    finish(job, 'failed', null, error.message);
    return [500, 'Không khởi chạy được tiến trình.'];
  } finally {
    if (fd !== undefined) fs.closeSync(fd);
  }
  jobs.set(kind, { child, job });
  child.on('spawn', () => {
    Object.assign(job, { pid: child.pid, state: job.state === 'stopping' ? 'stopping' : 'running' });
    try {
      save(lockPath, job);
    } catch (error) {
      console.error(error);
      job.message = 'Không lưu được PID. Giữ khóa phiên cho đến khi tiến trình kết thúc.';
    }
  });
  child.on('error', error => finish(job, 'failed', null, error.message));
  child.on('close', code => {
    if (jobs.get(kind)?.job !== job) return;
    const stopped = job.state === 'stopping' || fs.existsSync(stopFile(job));
    finish(job, code !== 0 ? 'failed' : stopped ? 'stopped' : 'completed', code);
  });
  return [202, kind === 'live' ? 'Đưa cửa sổ TFT Live lên trước trong 25 giây.' : 'Đã khởi chạy huấn luyện.'];
}

function stop(kind) {
  const job = getJob(kind);
  if (!busy(job) || job.state === 'blocked') return [409, 'Hiện không có phiên có thể dừng.'];
  if (job.state === 'stopping') return [202, 'Đang dừng.'];
  fs.writeFileSync(stopFile(job), '');
  job.state = 'stopping';
  return [202, 'Đã gửi yêu cầu dừng.'];
}

function tail(filename) {
  if (!filename) return '';
  let fd;
  try {
    fd = fs.openSync(filename, 'r');
    const size = fs.fstatSync(fd).size;
    const data = Buffer.alloc(Math.min(size, 6000));
    fs.readSync(fd, data, 0, data.length, size - data.length);
    const lines = data.toString('utf8').split(/\r?\n/);
    return (size > data.length ? lines.slice(1) : lines).slice(-20).join('\n').trimEnd();
  } catch { return ''; } finally { if (fd !== undefined) fs.closeSync(fd); }
}

function lastEvent(filename) {
  for (const row of tail(filename).split('\n').reverse()) {
    try { return JSON.parse(row); } catch { /* writer may be appending a row */ }
  }
  return null;
}

function card(kind) {
  const job = getJob(kind);
  const missing = prerequisites(kind);
  if (!job) return { state: 'idle', missing };
  if (job.state === 'blocked') return { ...job, missing };
  const log = tail(logFile(job));
  if (kind === 'train') {
    const report = readJson(path.join(job.output, 'report.json'));
    return { ...job, missing, log, report: report && {
      samples: report.train_rows, placements: report.fresh_eval?.aggregated?.placements,
    } };
  }
  const lobby = path.join(job.output, 'lobby.jsonl');
  const frame = lastEvent(path.join(job.output, 'runner/events.jsonl'));
  const summary = readJson(path.join(job.output, 'runner/summary.json'));
  return { ...job, missing, log, lobby: tail(lobby), frame: frame?.frame, halt: frame?.dispatchStoppedReason,
    result: summary && { placement: summary.placement, count: summary.executedActions,
      confirmed: summary.counts?.liveConfirmed, reason: summary.stopReason } };
}

function latestMatch() {
  const folders = fs.readdirSync(runs, { withFileTypes: true }).filter(entry => entry.isDirectory())
    .map(entry => path.join(runs, entry.name));
  const recent = folders.map(dir => {
    try { return { dir, time: fs.statSync(path.join(dir, 'audit-input.json')).mtimeMs }; }
    catch { return null; }
  }).filter(Boolean).sort((a, b) => b.time - a.time)[0];
  if (!recent) return null;
  const evidence = readJson(path.join(recent.dir, 'audit-input.json'));
  const gateway = readJson(path.join(recent.dir, 'gateway-audit.json'));
  return { folder: recent.dir, placement: evidence?.placement, stop: evidence?.dispatchStoppedReason,
    actions: evidence?.totalActions, unconfirmed: evidence?.unconfirmedActions, gateway: gateway?.status };
}

function reply(res, status, result) {
  res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8' });
  res.end(JSON.stringify(result));
}

const server = createServer((req, res) => {
  res.setHeader('Cache-Control', 'no-store');
  res.setHeader('X-Content-Type-Options', 'nosniff');
  res.setHeader('Content-Security-Policy',
    "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'");
  if (req.headers.host !== host + ':' + port ||
      (req.headers['sec-fetch-site'] && !['same-origin', 'none'].includes(req.headers['sec-fetch-site']))) {
    return reply(res, 403, { message: 'Chỉ truy cập từ dashboard trên máy này.' });
  }
  try {
    if (req.method === 'GET' && routes.has(req.url)) {
      const [filename, type] = routes.get(req.url);
      res.writeHead(200, { 'Content-Type': type });
      return res.end(fs.readFileSync(path.join(assets, filename)));
    }
    if (req.method === 'GET' && req.url === '/api/status') {
      const sha256 = digest(checkpoint);
      return reply(res, 200, { token, live: card('live'), train: card('train'), latestMatch: latestMatch(),
        model: { sha256, verified: Boolean(sha256 && sha256 === liveEvidence?.runs?.[0]?.checkpointSha256),
          bytes: sha256 ? fs.statSync(checkpoint).size : null } });
    }
    const mutation = /^\/api\/(live|train)\/(start|stop|resume)$/.exec(req.url);
    if (req.method === 'POST' && mutation) {
      if (req.headers.origin !== origin || req.headers['x-tft-control'] !== token ||
          req.headers['transfer-encoding'] || Number(req.headers['content-length'] ?? 0) !== 0) {
        return reply(res, 403, { message: 'Yêu cầu điều khiển không hợp lệ.' });
      }
      const [, kind, action] = mutation;
      if (action === 'resume' && kind !== 'live') return reply(res, 404, { message: 'Không tìm thấy.' });
      const [status, message] = action === 'stop' ? stop(kind) : start(kind, action === 'resume');
      return reply(res, status, { message });
    }
    return reply(res, 404, { message: 'Không tìm thấy.' });
  } catch (error) {
    console.error(error);
    return reply(res, 500, { message: 'Xem log của dashboard trên máy.' });
  }
});
server.listen(port, host, () => console.log('TFT Dashboard ' + origin));

function shutdown() {
  server.close();
  for (const kind of jobs.keys()) {
    try { stop(kind); } catch (error) { console.error(error); }
  }
}
process.once('SIGINT', shutdown);
process.once('SIGTERM', shutdown);
