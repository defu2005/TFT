const TFT_PROCESS = "com.riotgames.league.teamfighttacticsvn";
const MAP_PAGE_SIZE = 100;
const MAX_PROCESS_SNAPSHOT_BYTES = 64 * 1024 * 1024;
let runningProcesses = [];
let currentMaps;
let selectedMapping;
let mapPage = 0;
let mapPages = 1;
let processesLoading = false;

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
  get("process-use-root").checked = currentMaps.access === "root";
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

updateProcessControls();
deviceReady.then(refreshProcesses);
