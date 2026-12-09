const at = id => document.getElementById(id);
const text = (id, value) => {
  const element = at(id);
  if (element.textContent !== value) element.textContent = value;
};
const labels = {
  idle: 'Đang tắt', starting: 'Đang mở', running: 'Đang chạy', stopping: 'Đang dừng',
  stopped: 'Đã dừng', completed: 'Đã kết thúc', failed: 'Lỗi', unknown: 'Phiên trước đang chạy',
  blocked: 'Cần kiểm tra khóa', unknown_exit: 'Đã mất kết nối phiên',
};
const reasons = {
  view_unverified: 'Mất xác nhận góc nhìn', match_result_confirmed: 'Đã đọc kết quả trận',
  operator_stop: 'Người dùng dừng',
};
let token = '';
let mutating = false;
let refreshing = false;

function notify(message) {
  text('notification', message);
  at('notification').hidden = false;
}

function state(id, value, label) {
  text(id, label ?? labels[value] ?? value);
  at(id).dataset.state = value;
}

function showJob(kind, job) {
  state(kind + '-state', job.state);
  const busy = ['starting', 'running', 'stopping', 'unknown', 'blocked'].includes(job.state);
  at(kind + '-start').disabled = mutating || busy || Boolean(job.missing);
  at(kind + '-stop').disabled = mutating || !busy || ['stopping', 'blocked'].includes(job.state);
  at(kind + '-missing').hidden = !job.missing;
  text(kind + '-missing', job.missing ?? '');
  const { result, report, frame, halt, message, exitCode } = job;
  const detail = [];
  if (frame != null) detail.push('Đã đọc ' + (frame + 1) + ' khung hình');
  if (halt) detail.push(reasons[halt] ?? halt);
  if (result?.placement) detail.push('Hạng ' + result.placement);
  if (result?.count != null) detail.push('Xác nhận ' + (result.confirmed ?? 0) + '/' + result.count + ' thao tác');
  if (report) detail.push(report.samples + ' mẫu train', 'Hạng mô phỏng ' + (report.placements ?? []).join(', '));
  if (message) detail.push(message);
  if (exitCode > 0) detail.push('Mã thoát ' + exitCode);
  text(kind + '-detail', detail.join(' · '));
  text(kind + '-log', [job.output, job.lobby, job.log].filter(Boolean).join('\n\n') ||
    (kind === 'live' ? 'Chưa có phiên từ dashboard.' : 'Chưa có phiên train.'));
}

async function refresh() {
  if (refreshing || mutating) return;
  refreshing = true;
  try {
    const response = await fetch('/api/status', { cache: 'no-store' });
    if (!response.ok) throw Error('Mất kết nối dashboard');
    const data = await response.json();
    if (mutating) return;
    token = data.token;
    text('connection', 'Kết nối máy này');
    at('connection').dataset.offline = 'false';
    showJob('live', data.live);
    showJob('train', data.train);
    const model = data.model;
    state('verified', model.verified ? 'verified' : 'unknown', model.verified ? 'Khớp checkpoint đã thử' : 'Checkpoint chưa xác nhận');
    text('architecture', model.verified ? 'MLP 14 → 32 → 26 · 1.280 trọng số · ' + model.bytes.toLocaleString('vi') + ' byte' :
      'Chưa xác nhận được checkpoint local.');
    text('digest', model.sha256 ?? '');
    const match = data.latestMatch;
    text('placement', match?.placement ? 'Hạng ' + match.placement : '–');
    text('match-actions', match?.actions == null ? '' : (match.actions - match.unconfirmed) + '/' + match.actions + ' thao tác được xác nhận');
    text('match-audit', [match?.stop && (reasons[match.stop] ?? match.stop),
      match?.gateway === 'verified' ? 'Đã audit qua GPT Gateway' : ''].filter(Boolean).join(' · '));
    text('match-folder', match?.folder ?? 'Chưa có bằng chứng trận.');
  } catch {
    text('connection', 'Mất kết nối');
    at('connection').dataset.offline = 'true';
    for (const button of document.querySelectorAll('.panel > .buttons > button')) button.disabled = true;
  } finally {
    refreshing = false;
  }
}

async function command(kind, action) {
  if (mutating || !token) return;
  mutating = true;
  for (const button of document.querySelectorAll('.panel > .buttons > button')) button.disabled = true;
  try {
    const response = await fetch('/api/' + kind + '/' + action, {
      method: 'POST', headers: { 'X-TFT-Control': token },
    });
    notify((await response.json()).message);
  } catch {
    notify('Mất kết nối. Kiểm tra trạng thái phiên trước khi gửi lại.');
  } finally {
    mutating = false;
    refresh();
  }
}

at('live-start').onclick = () => {
  at('confirm').returnValue = '';
  at('confirm').showModal();
};
at('confirm-start').onclick = () => at('confirm').close('go');
at('confirm-cancel').onclick = () => at('confirm').close('cancel');
at('confirm').addEventListener('close', () => {
  if (at('confirm').returnValue === 'go') command('live', 'start');
});
at('live-stop').onclick = () => command('live', 'stop');
at('train-start').onclick = () => command('train', 'start');
at('train-stop').onclick = () => command('train', 'stop');
refresh();
setInterval(refresh, 1800);
