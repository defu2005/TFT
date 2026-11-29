const TFT_PROCESS = "com.riotgames.league.teamfighttacticsvn";
const MAP_PAGE_SIZE = 100;
const MAX_PROCESS_SNAPSHOT_BYTES = 64 * 1024 * 1024;
let runningProcesses = [];
let currentMaps;
let selectedMapping;
let mapPage = 0;
let mapPages = 1;
let processesLoading = false;
let activeFullJob;
let restoringJobs = true;
let jobRestoreUncertain = false;
let restoreRequestInFlight = false;
let jobPollTimer;
let jobPollInFlight = false;
let jobPollErrors = 0;
let jobEpoch = 0;
let cancellingFullJob = false;

function fullCaptureBlocked() {
  return restoringJobs || jobRestoreUncertain || activeFullJob?.state === "running";
}

function mapStatus(text, error = false) {
  get("process-status").textContent = text;
  get("process-status").classList.toggle("error", error);
}

function processCaptureStatus(text, error = false) {
  get("process-capture-status").textContent = text;
  get("process-capture-status").classList.toggle("error", error);
}

function clearProcessMaps() {
  currentMaps = undefined;
  selectedMapping = undefined;
  get("mapping-results").hidden = true;
  get("process-capture").hidden = true;
  get("process-report").hidden = true;
  get("mapping-detail").textContent = "Chọn một vùng trong bảng để xem chi tiết.";
  processCaptureStatus("");
  updateProcessControls();
}

function populateProcesses() {
  const picker = get("process-choice");
  const previous = picker.value;
  const query = get("process-search").value.trim().toLowerCase();
  const matches = runningProcesses.filter(({ pid, name }) =>
    String(pid).includes(query) || name.toLowerCase().includes(query)
    || (name === TFT_PROCESS && "tft đấu trường chân lý".includes(query))
  );
  picker.replaceChildren();
  for (const process of matches) {
    const label = process.name === TFT_PROCESS ? "TFT Mobile VN" : process.name;
    element("option", `${label} · PID ${process.pid}`, picker).value = process.pid;
  }
  const target = matches.find(row => String(row.pid) === previous)
    || matches.find(row => row.name === TFT_PROCESS);
  if (target) picker.value = target.pid;
  const chosen = matches.find(row => String(row.pid) === picker.value);
  if (currentMaps && (chosen?.pid !== currentMaps.pid || chosen?.name !== currentMaps.name)) clearProcessMaps();
  updateProcessControls();
}

async function refreshProcesses() {
  if (busy || processesLoading) return;
  processesLoading = true;
  clearProcessMaps();
  setBusy(true);
  try {
    ({ processes: runningProcesses } = await api("/api/processes"));
    mapStatus(`${number.format(runningProcesses.length)} process đang chạy trên thiết bị USB.`);
  } catch (error) {
    runningProcesses = [];
    mapStatus(error.message, true);
  } finally {
    processesLoading = false;
    populateProcesses();
    setBusy(false);
  }
}

// Addresses stay strings or BigInt. Only bounded byte counts and relative
// offsets are converted to safe integers for the JSON request.
function memoryAddress(value) {
  if (typeof value !== "string" || !/^(?:0x)?[0-9a-f]+$/i.test(value)) throw new Error("Địa chỉ vùng nhớ không hợp lệ. Hãy tải lại bản đồ.");
  return BigInt(/^0x/i.test(value) ? value : `0x${value}`);
}

function processSnapshotLimit() {
  const limit = currentMaps?.max_snapshot_bytes;
  return Number.isSafeInteger(limit) && limit > 0 ? Math.min(limit, MAX_PROCESS_SNAPSHOT_BYTES) : MAX_PROCESS_SNAPSHOT_BYTES;
}

function fullProcessRequest() {
  if (!currentMaps || String(currentMaps.pid) !== get("process-choice").value) return { error: "Tải bản đồ vùng nhớ của process trước khi chụp." };
  if (typeof currentMaps.start_time_ticks !== "string" || !/^\d+$/.test(currentMaps.start_time_ticks)) return { error: "Chưa xác nhận được danh tính process. Hãy tải lại bản đồ." };
  if (!currentMaps.regions.some(regionIsReadable)) return { error: "Process không có vùng được phép đọc trong bản đồ này." };
  return { body: {
    kind: "process_full", pid: currentMaps.pid, name: currentMaps.name,
    start_time_ticks: currentMaps.start_time_ticks, use_root: get("process-use-root").checked,
  } };
}

function updateFullProcessForm() {
  if (!currentMaps) {
    get("capture-process-full").disabled = true;
    return;
  }
  const regions = currentMaps.regions.filter(regionIsReadable);
  let bytes = 0n;
  for (const region of regions) {
    try { bytes += memoryAddress(region.end) - memoryAddress(region.start); }
    catch { if (Number.isSafeInteger(region.bytes) && region.bytes > 0) bytes += BigInt(region.bytes); }
  }
  get("full-process-selection").textContent = `${currentMaps.name} · PID ${currentMaps.pid}`;
  get("full-process-estimate").textContent = `${number.format(regions.length)} / ${number.format(currentMaps.regions.length)} vùng có quyền đọc · dự kiến ${number.format(bytes)} byte. Không giới hạn tổng dung lượng ở 64 MiB.`;
  const request = fullProcessRequest();
  get("capture-process-full").disabled = busy || !!request.error;
  if (request.error) get("full-process-estimate").textContent = request.error;
}

function processSnapshotRequest() {
  if (!currentMaps || !selectedMapping || String(currentMaps.pid) !== get("process-choice").value) return { error: "Chọn process và tải lại bản đồ vùng nhớ." };
  if (!String(selectedMapping.permissions || "").includes("r")) return { error: "Vùng này không có quyền đọc (r). Chọn một vùng đọc được." };
  if (typeof selectedMapping.mapping_id !== "string" || !selectedMapping.mapping_id || typeof currentMaps.start_time_ticks !== "string" || !/^\d+$/.test(currentMaps.start_time_ticks)) return { error: "Bản đồ thiếu thông tin nhận diện. Hãy tải lại vùng nhớ." };
  const offset = get("process-offset").valueAsNumber;
  const length = get("process-length").valueAsNumber;
  if (!Number.isSafeInteger(offset) || offset < 0) return { error: "Offset phải là số nguyên không âm có thể biểu diễn chính xác." };
  if (!Number.isSafeInteger(length) || length < 1) return { error: "Số byte cần chụp phải là số nguyên dương." };
  const limit = processSnapshotLimit();
  if (length > limit) return { error: `Mỗi lượt chỉ chụp tối đa ${number.format(limit)} byte.` };
  try {
    const start = memoryAddress(selectedMapping.start);
    const end = memoryAddress(selectedMapping.end);
    if (end <= start || BigInt(offset) + BigInt(length) > end - start) return { error: "Offset và số byte phải nằm hoàn toàn trong vùng đã chọn." };
    return {
      body: {
        kind: "process", pid: currentMaps.pid, name: currentMaps.name,
        start_time_ticks: currentMaps.start_time_ticks, mapping_id: selectedMapping.mapping_id,
        start: selectedMapping.start, end: selectedMapping.end, offset, length,
        use_root: get("process-use-root").checked,
      },
      address: `0x${(start + BigInt(offset)).toString(16)}`,
      end: `0x${(start + BigInt(offset) + BigInt(length)).toString(16)}`,
    };
  } catch (error) {
    return { error: error.message };
  }
}

function updateProcessForm() {
  get("process-capture").hidden = !selectedMapping;
  for (const id of ["process-offset", "process-length", "process-use-root"]) get(id).disabled = busy;
  if (!selectedMapping) {
    get("capture-process").disabled = true;
    return;
  }
  get("process-selection").textContent = `${currentMaps.name} · PID ${currentMaps.pid} · Vùng #${selectedMapping.index} · ${selectedMapping.permissions} · ${selectedMapping.start} – ${selectedMapping.end}`;
  const limit = processSnapshotLimit();
  get("process-length").max = limit;
  try {
    const size = memoryAddress(selectedMapping.end) - memoryAddress(selectedMapping.start);
    const safeMaximum = BigInt(Number.MAX_SAFE_INTEGER);
    get("process-offset").max = String(size - 1n < safeMaximum ? size - 1n : safeMaximum);
    const offset = get("process-offset").valueAsNumber;
    if (Number.isSafeInteger(offset) && offset >= 0 && BigInt(offset) < size) {
      const remaining = size - BigInt(offset);
      get("process-length").max = String(remaining < BigInt(limit) ? remaining : BigInt(limit));
    }
    get("process-limit-note").textContent = size > BigInt(limit)
      ? `Vùng có ${number.format(size)} byte; mỗi lượt tối đa ${number.format(limit)} byte. Chỉ chụp phần địa chỉ đã chọn bên trên.`
      : `Vùng có ${number.format(size)} byte. Có thể chụp toàn vùng hoặc chọn một phần bằng offset và số byte.`;
  } catch {
    get("process-limit-note").textContent = "Tải lại bản đồ để lấy địa chỉ vùng nhớ hợp lệ.";
  }
  const request = processSnapshotRequest();
  const range = get("process-range");
  range.textContent = request.error || `${request.address} → ${request.end} · ${number.format(request.body.length)} byte (không gồm địa chỉ cuối)`;
  range.classList.toggle("error", !!request.error);
  get("capture-process").disabled = busy || !!request.error;
}

function updateProcessControls() {
  get("process-choice").disabled = busy || processesLoading;
  get("process-search").disabled = busy || processesLoading;
  get("refresh-processes").disabled = busy || processesLoading;
  get("load-maps").disabled = busy || processesLoading || !get("process-choice").value;
  for (const id of ["map-read", "map-write", "map-exec"]) get(id).disabled = busy;
  get("map-prev").disabled = busy || mapPage === 0;
  get("map-next").disabled = busy || mapPage + 1 >= mapPages;
  get("mapping-list").querySelectorAll("button").forEach(button => { button.disabled = busy; });
  updateProcessForm();
  updateFullProcessForm();
}

function describeMapping(row) {
  const type = row.permissions.includes("s") ? "Chia sẻ" : "Riêng";
  const access = [
    ["r", "đọc"], ["w", "ghi"], ["x", "thực thi"],
  ].filter(([flag]) => row.permissions.includes(flag)).map(([, label]) => label).join(", ");
  get("mapping-detail").textContent =
    `Vùng #${row.index} · ${number.format(row.bytes)} byte · ${row.kind} · ${type} · ${access || "không có cờ truy cập"}`;
}

function selectMapping(row) {
  if (busy) return;
  selectedMapping = row;
  get("process-offset").value = "0";
  try {
    const size = memoryAddress(row.end) - memoryAddress(row.start);
    const limit = BigInt(processSnapshotLimit());
    get("process-length").value = String(size < limit ? size : limit);
  } catch {
    get("process-length").value = "";
  }
  processCaptureStatus("");
  renderMappings();
}

function renderMappings() {
  if (!currentMaps) return;
  const flags = [["map-read", "r"], ["map-write", "w"], ["map-exec", "x"]]
    .filter(([id]) => get(id).checked).map(([, flag]) => flag);
  const rows = currentMaps.regions.filter(row => flags.every(flag => row.permissions.includes(flag)));
  mapPages = Math.max(1, Math.ceil(rows.length / MAP_PAGE_SIZE));
  mapPage = Math.max(0, Math.min(mapPages - 1, mapPage));
  get("mapping-count").textContent = `${number.format(rows.length)} / ${number.format(currentMaps.regions.length)} vùng`;
  get("map-page").textContent = `Trang ${mapPage + 1}/${mapPages}`;
  if (selectedMapping) describeMapping(selectedMapping);
  else get("mapping-detail").textContent = "Chọn một vùng trong bảng để xem chi tiết.";
  const body = get("mapping-list");
  body.replaceChildren();
  for (const row of rows.slice(mapPage * MAP_PAGE_SIZE, (mapPage + 1) * MAP_PAGE_SIZE)) {
    const tr = element("tr", null, body);
    const button = element("button", `#${row.index}`, element("td", null, tr));
    button.type = "button";
    button.setAttribute("aria-pressed", String(!!selectedMapping && selectedMapping.mapping_id === row.mapping_id));
    button.addEventListener("click", () => selectMapping(row));
    element("td", `${row.start || "—"} – ${row.end || "—"}`, tr).className = "address";
    element("td", row.permissions, tr);
    element("td", `${number.format(row.bytes)} B`, tr);
    element("td", row.kind, tr);
  }
  if (!rows.length) element("td", "Không có vùng khớp.", element("tr", null, body)).colSpan = 5;
  updateProcessControls();
}

document.addEventListener("lab-busy-change", updateProcessControls);
document.addEventListener("lab-device-refresh", clearProcessMaps);
get("process-search").addEventListener("input", populateProcesses);
get("process-choice").addEventListener("change", () => {
  clearProcessMaps();
  mapStatus("Bấm Xem vùng nhớ để tải bản đồ của process đã chọn.");
});
get("refresh-processes").addEventListener("click", refreshProcesses);
get("process-capture").addEventListener("input", updateProcessForm);
for (const id of ["map-read", "map-write", "map-exec"]) {
  get(id).addEventListener("change", () => { mapPage = 0; renderMappings(); });
}
get("map-prev").addEventListener("click", () => { mapPage--; renderMappings(); });
get("map-next").addEventListener("click", () => { mapPage++; renderMappings(); });
get("inspect-process").addEventListener("submit", async event => {
  event.preventDefault();
  const target = runningProcesses.find(row => String(row.pid) === get("process-choice").value);
  if (!target || busy || processesLoading) return;
  clearProcessMaps();
  setBusy(true);
  mapStatus("Đang lấy danh sách vùng. Nếu cần ADB root, scrcpy có thể ngắt kết nối.");
  try {
    const maps = await api("/api/process-maps", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(target),
    });
    if (get("process-choice").value !== String(target.pid)) return;
    currentMaps = maps;
    get("process-use-root").checked = currentMaps.access === "root";
    mapPage = 0;
    get("mapping-results").hidden = false;
    mapStatus(`${currentMaps.name} · PID ${currentMaps.pid} · quyền ADB lúc đọc: ${currentMaps.access}`);
    renderMappings();
  } catch (error) {
    mapStatus(error.message, true);
  } finally {
    setBusy(false);
  }
});

get("process-capture").addEventListener("submit", async event => {
  event.preventDefault();
  if (busy) return;
  const request = processSnapshotRequest();
  if (request.error) {
    processCaptureStatus(request.error, true);
    return;
  }
  setBusy(true);
  get("process-report").hidden = true;
  processCaptureStatus(`Đang chụp ${number.format(request.body.length)} byte của ${request.body.name} tại ${request.address}…`);
  try {
    const report = await api("/api/runs", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(request.body),
    });
    showProcessReport(report);
    processCaptureStatus(`Đã lưu snapshot. ${processStatusLabel(report)}.`, report.status !== "complete");
    await loadHistory().catch(error => feedback(`Đã lưu snapshot nhưng chưa tải lại lịch sử: ${error.message}`, true));
  } catch (error) {
    processCaptureStatus(error.message, true);
  } finally {
    setBusy(false);
  }
});

function jobMessage(error) {
  if (error?.name === "AbortError") return "Máy chủ chưa phản hồi; trạng thái lượt chụp chưa được xác nhận.";
  if (error instanceof TypeError) return "Mất kết nối với máy chủ cục bộ.";
  if (error instanceof SyntaxError) return "Chưa đọc được phản hồi trạng thái từ máy chủ.";
  return error?.message || "Chưa cập nhật được trạng thái lượt chụp.";
}

async function jobApi(url, options = {}) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 15000);
  try { return await api(url, { ...options, signal: controller.signal }); }
  finally { clearTimeout(timeout); }
}

function jobNotice(message, retry = true) {
  get("process-job-error").textContent = message;
  get("process-job-error").hidden = !message;
  get("retry-process-job").hidden = !message || !retry;
}

function renderFullJob(job = {}) {
  get("process-job").hidden = false;
  const progress = job.progress || {};
  const identity = job.process || {};
  get("process-job-title").textContent = job.state === "failed" ? "Lượt chụp thất bại" : !job.id && !identity.name ? "Kiểm tra lượt chụp đang chạy" : "Đang chụp toàn bộ process";
  get("process-job-identity").textContent = identity.name ? `${identity.name} · PID ${identity.pid ?? "—"}` : "Đang khôi phục trạng thái từ máy chủ…";
  const phases = {
    starting: "Đang bắt đầu…", preparing: "Đang chuẩn bị…", checking: "Đang kiểm tra process…",
    maps: "Đang đọc bản đồ vùng nhớ…", scanning: "Đang quét các vùng nhớ…",
    reading: "Đang đọc RAM…", capturing: "Đang đọc RAM…", capture: "Đang đọc RAM…",
    pulling: "Đang tải dữ liệu…", transferring: "Đang tải dữ liệu…", verifying: "Đang đối chiếu dữ liệu…",
    archiving: "Đang tạo tệp snapshot.tftsnap…", packaging: "Đang tạo tệp snapshot.tftsnap…",
    finalizing: "Đang hoàn tất tệp…", restoring: "Đang khôi phục kết nối…", cancelling: "Đang dừng và lưu phần đã đọc…",
  };
  get("process-job-phase").textContent = job.state === "failed" ? "Chưa tạo được tệp snapshot." : !job.id && !identity.name ? "Đang xác nhận trạng thái máy chủ…" : job.cancel_requested ? "Đã yêu cầu dừng; đang hoàn tất phần đã đọc…" : phases[progress.phase] || "Đang chụp và lưu dữ liệu…";
  get("process-job-counts").textContent = `${metricValue(progress.completed_regions)} / ${metricValue(progress.total_regions)} vùng đã xử lý · ${metricValue(progress.bytes)} / ${metricValue(progress.requested_bytes)} byte đã đọc`;
  get("process-job-address").textContent = progress.current_address ? `Địa chỉ hiện tại: ${progress.current_address}` : "";
  const bar = get("process-job-progress");
  const ratio = progress.total_regions > 0 && Number.isFinite(progress.completed_regions)
    ? progress.completed_regions / progress.total_regions
    : progress.requested_bytes > 0 && Number.isFinite(progress.bytes) ? progress.bytes / progress.requested_bytes : null;
  if (ratio == null) bar.removeAttribute("value");
  else bar.value = Math.max(0, Math.min(1, ratio));
  get("cancel-process-job").hidden = job.state !== "running";
  get("cancel-process-job").disabled = !job.id || job.state !== "running" || job.cancel_requested === true || cancellingFullJob;
  get("cancel-process-job").textContent = job.cancel_requested ? "Đã yêu cầu dừng" : "Dừng chụp";
}

function scheduleJobPoll(delay = 1500) {
  clearTimeout(jobPollTimer);
  if (activeFullJob?.state === "running" && !restoringJobs) jobPollTimer = setTimeout(pollFullJob, delay);
}

async function initializeDeviceInputs() {
  const report = get("process-report").hidden ? null : activeProcessReport;
  await refreshDevice();
  await refreshProcesses();
  if (report && activeProcessReport === report) showProcessReport(report);
}

async function finishFullJob(job) {
  jobEpoch++;
  clearTimeout(jobPollTimer);
  activeFullJob = job;
  restoringJobs = false;
  jobRestoreUncertain = false;
  cancellingFullJob = false;
  clearProcessMaps();
  jobNotice("");
  try {
    if (job.state === "complete") {
      const report = job.report || await jobApi(`/api/runs/${encodeURIComponent(job.id)}`);
      activeFullJob.report = report;
      get("process-job").hidden = true;
      showProcessReport(report);
      processCaptureStatus(`Đã lưu snapshot.tftsnap. ${processStatusLabel(report)}.`, report.status === "failed");
    } else {
      renderFullJob(job);
      jobNotice(job.error || "Lượt chụp kết thúc nhưng chưa tạo được tệp snapshot.", false);
    }
    await loadHistory().catch(error => feedback(`Chưa tải lại được lịch sử: ${jobMessage(error)}`, true));
  } catch (error) {
    renderFullJob({ ...job, state: "failed" });
    jobNotice(`Lượt chụp đã kết thúc nhưng chưa mở được báo cáo: ${jobMessage(error)}`, false);
  } finally {
    setBusy(false);
    mapStatus("Tải lại vùng nhớ của process trước khi chụp tiếp.");
  }
  if (!runningProcesses.length) await initializeDeviceInputs();
}

async function acceptFullJob(job) {
  if (!job || typeof job.id !== "string" || !["running", "complete", "failed"].includes(job.state)) throw new Error("Chưa nhận được trạng thái lượt chụp hợp lệ.");
  const identity = job.process || activeFullJob?.process;
  const cancelRequested = job.cancel_requested === true || (activeFullJob?.id === job.id && activeFullJob.cancel_requested === true);
  activeFullJob = { ...job, process: identity, cancel_requested: cancelRequested };
  restoringJobs = false;
  jobRestoreUncertain = false;
  jobPollErrors = 0;
  if (job.state === "running") {
    setBusy(true);
    renderFullJob(activeFullJob);
    jobNotice("");
    scheduleJobPoll();
  } else await finishFullJob(activeFullJob);
}

async function pollFullJob() {
  if (!activeFullJob?.id || activeFullJob.state !== "running" || restoringJobs) return;
  if (jobPollInFlight) return scheduleJobPoll();
  jobPollInFlight = true;
  const id = activeFullJob.id;
  const epoch = jobEpoch;
  try {
    const job = await jobApi(`/api/jobs/${encodeURIComponent(id)}`);
    if (epoch === jobEpoch && activeFullJob?.id === id && activeFullJob.state === "running") await acceptFullJob(job);
  } catch (error) {
    if (epoch === jobEpoch && activeFullJob?.id === id && activeFullJob.state === "running") {
      jobPollErrors++;
      jobNotice(`${jobMessage(error)} Vẫn giữ các thao tác thiết bị khóa cho đến khi xác nhận được kết quả.`);
      scheduleJobPoll(Math.min(10000, 2000 * jobPollErrors));
    }
  } finally {
    jobPollInFlight = false;
  }
}

async function restoreFullJobs({ initialize = false } = {}) {
  if (restoreRequestInFlight) return;
  restoreRequestInFlight = true;
  restoringJobs = true;
  jobRestoreUncertain = false;
  jobEpoch++;
  clearTimeout(jobPollTimer);
  setBusy(true);
  if (!activeFullJob) renderFullJob();
  get("retry-process-job").disabled = true;
  try {
    const jobs = await jobApi("/api/jobs");
    if (!Array.isArray(jobs)) throw new Error("Chưa đọc được danh sách lượt chụp.");
    const running = jobs.find(job => job.state === "running");
    const known = activeFullJob?.id && jobs.find(job => job.id === activeFullJob.id);
    if (running) await acceptFullJob(running);
    else if (known && ["complete", "failed"].includes(known.state)) await acceptFullJob(known);
    else {
      activeFullJob = undefined;
      restoringJobs = false;
      get("process-job").hidden = true;
      jobNotice("");
      setBusy(false);
      if (initialize) await initializeDeviceInputs();
      await loadHistory().catch(error => feedback(jobMessage(error), true));
    }
  } catch (error) {
    restoringJobs = false;
    jobRestoreUncertain = true;
    renderFullJob(activeFullJob);
    jobNotice(`${jobMessage(error)} Bấm Kiểm tra lại để xác nhận có lượt chụp đang chạy trước khi thao tác thiết bị.`);
    setBusy(true);
  } finally {
    restoreRequestInFlight = false;
    get("retry-process-job").disabled = false;
  }
}

get("process-full-capture").addEventListener("submit", async event => {
  event.preventDefault();
  if (busy) return;
  const request = fullProcessRequest();
  if (request.error) return processCaptureStatus(request.error, true);
  jobEpoch++;
  activeFullJob = { kind: "process_full", state: "running", process: { pid: request.body.pid, name: request.body.name, start_time_ticks: request.body.start_time_ticks }, progress: { phase: "starting" } };
  setBusy(true);
  get("process-report").hidden = true;
  processCaptureStatus("");
  renderFullJob(activeFullJob);
  get("process-job").scrollIntoView({ block: "nearest" });
  jobNotice("");
  try {
    const job = await jobApi("/api/runs", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(request.body),
    });
    await acceptFullJob(job);
  } catch (error) {
    processCaptureStatus(`Chưa xác nhận được yêu cầu chụp: ${jobMessage(error)}`, true);
    // A lost response may still have started the job. Reconcile read-only;
    // never submit the capture request a second time automatically.
    await restoreFullJobs();
  }
});

get("cancel-process-job").addEventListener("click", async () => {
  if (!activeFullJob?.id || activeFullJob.state !== "running" || activeFullJob.cancel_requested || cancellingFullJob) return;
  const id = activeFullJob.id;
  cancellingFullJob = true;
  renderFullJob(activeFullJob);
  try {
    const job = await jobApi(`/api/jobs/${encodeURIComponent(id)}/cancel`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: "{}",
    });
    if (activeFullJob?.id === id && activeFullJob.state === "running") await acceptFullJob(job);
  } catch (error) {
    jobNotice(`Chưa xác nhận yêu cầu dừng: ${jobMessage(error)}`);
  } finally {
    cancellingFullJob = false;
    if (activeFullJob?.state === "running") renderFullJob(activeFullJob);
  }
});

get("retry-process-job").addEventListener("click", () => restoreFullJobs({ initialize: !runningProcesses.length }));
updateProcessControls();
restoreFullJobs({ initialize: true });
