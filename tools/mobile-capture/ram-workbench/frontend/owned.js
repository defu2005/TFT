"use strict";

const ownedElement = (id) => document.getElementById(`owned-${id}`);
const ownedForm = ownedElement("form");
const ownedMode = ownedForm.elements.namedItem("mode");
const ownedDevice = ownedForm.elements.namedItem("device_id");
const ownedOperation = ownedElement("operation");
const ownedPackage = ownedElement("package");
const ownedPackageSearch = ownedElement("package-search");
const ownedDebugPids = ownedElement("debug-pids");
const ownedActive = new Set(["PREPARING", "CAPTURING", "WAITING", "FINALIZING"]);
const ownedStates = {
  PREPARING: "Đang chuẩn bị qua USB",
  CAPTURING: "Đang đọc vùng mẫu",
  WAITING: "Đang đợi nhịp tiếp theo",
  FINALIZING: "Đang kiểm tra và lưu archive",
  COMPLETED: "Hoàn tất",
  PARTIAL: "Phiên có snapshot chưa đầy đủ hoặc nhịp bị bỏ qua",
  CANCELLED: "Đã dừng",
  FAILED: "Không hoàn tất",
  timeout: "Hết thời gian chụp",
  cancelled: "Đã dừng theo yêu cầu",
  storage_limit: "Không đủ dung lượng lưu",
  read_failed: "Lỗi đọc hoặc gián đoạn worker/USB",
  region_read_errors: "Một hoặc nhiều vùng đọc không thành công",
  mapping_changed: "Ánh xạ thay đổi",
  captured: "Đã đọc",
  partial: "Đọc một phần",
  not_eligible: "Ngoài phạm vi đọc",
  not_attempted: "Chưa thử đọc",
  incomplete_inventory: "Chưa nhận đủ danh sách vùng",
  no_read_permission: "Vùng không có quyền đọc",
  outside_owned_buffers: "Ngoài các bộ đệm mẫu",
  mapping_fault: "Mapping trả EFAULT",
  permission_denied: "Quyền truy cập bị từ chối",
  incomplete_input: "Tệp nguồn thiếu byte trong một hoặc nhiều vùng",
  truncated_input: "Tệp nguồn bị cắt",
  omitted_by_source: "Tệp nguồn bỏ qua byte trong vùng",
  byte_budget: "Đã đạt giới hạn byte mỗi PID",
  process_changed: "Tiến trình đã thoát hoặc đổi danh tính",
  target_unverified: "Chưa xác minh được PID thuộc package debug",
  unsupported: "Thiết bị không hỗ trợ cơ chế đọc",
  host_interrupted: "Máy chủ bị gián đoạn · hiển thị snapshot đã lưu",
  no_profile_samples: "Không có counter phù hợp với package",
  profile_truncated: "Báo cáo profile bị giới hạn số dòng",
  cancelled_local_remote_deadline: "Đã hủy cục bộ; trace trên máy có thể còn chạy đến hạn",
  cancelled_remote_stopped: "Đã hủy và xác nhận phiên trace trên Android đã kết thúc",
  perfetto_timeout_remote_deadline: "Hết thời gian nhận trace; trace trên máy có thể còn chạy đến hạn",
  perfetto_trace_size_limit: "Trace vượt giới hạn dung lượng",
  perfetto_failed_or_empty_trace: "Perfetto lỗi hoặc không có trace",
  perfetto_invalid_trace_transport: "Dữ liệu trace nhận từ ADB không hợp lệ",
  profile_trace_loss: "Trace Processor ghi nhận mất dữ liệu hoặc lỗi trace",
  transport_lost: "Mất transport của helper",
  partial_read: "Chỉ nhận được một phần buffer",
  controlled_pattern_mismatch: "Byte thực nhận khác mẫu kiểm chứng",
};
const ownedNumber = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 1 });
const ownedCoverage = new Intl.NumberFormat("vi-VN", { style: "percent", maximumFractionDigits: 4 });
let ownedJob;
let ownedPending = false;
let ownedPoll;
let ownedArchive;
let ownedPath;
let ownedHex;
let ownedMetricsId;
let ownedDiffPath;
let ownedScanning = false;
let ownedPackages = [];
let ownedCatalogDevice = "";
let ownedAppReport;
let ownedAppMaps;
let ownedReaderAccess;
let ownedRootChildrenEnabled = false;
let ownedPerfettoEnabled = false;
let ownedProfileLoaded;
let ownedDebugPackages = [];
let ownedRootApps = [];
let ownedRootDetails;
let ownedDebugTarget;
let ownedLldbEnabled = false;
let ownedLldbBusy = false;
let ownedLldbView = "";
let ownedMapPage = 0;
const OWNED_MAP_PAGE = 100;
const ownedIsApp = () => ownedOperation.value === "app";
const ownedIsDebug = () => ownedOperation.value === "debug";
const ownedIsRootApp = () => ownedOperation.value === "root-app";
const ownedIsFull = () => ownedIsRootApp() && ownedElement("root-scope").value === "full";
const ownedIsProcessCapture = () => ownedIsDebug() || ownedIsRootApp();
const ownedIsRootChild = () => ownedOperation.value === "root-owned";
const ownedIsPerfetto = () => ownedOperation.value === "perfetto";
const ownedIsDiagnostic = () => ["root", "shell"].includes(ownedOperation.value);

function canAuthorizeRootAppReader(details, selectedPackage) {
  return Boolean(details && details.package === selectedPackage &&
    details.registration === "REGISTERED" && details.verification === "VERIFIED" &&
    details.review === "REVIEWED" && details.matches_approval && !details.reason);
}

function ownedAccessSummary() {
  if (!ownedReaderAccess) return "Chưa có kết quả kiểm tra quyền trên thiết bị USB.";
  const {adb, device, modes} = ownedReaderAccess;
  const rootStatus = {confirmed_by_adb: "đã xác minh qua ADB", confirmed_by_su: "đã xác minh qua su"}[device.root] ?? "chưa xác minh";
  const prefix = `ADB ${adb.mode} UID ${adb.uid} · Root thiết bị ${rootStatus} · SELinux ${device.selinux}`;
  if (ownedIsPerfetto()) {
    return prefix + (ownedPerfettoEnabled ?
      " · Perfetto cần ADB shell UID 2000 và Android 10+. Phiên 1–60 giây, chu kỳ 0,2–5 giây. Trace tạm toàn thiết bị; báo cáo lọc theo package. Không đọc raw RAM." :
      " · Máy chủ chưa cấu hình Trace Processor.");
  }
  if (ownedIsRootChild()) {
    return prefix + (ownedRootChildrenEnabled ?
      " · Chỉ đọc 4 KiB buffer của mỗi tiến trình con do Lab tạo. Không đọc PID ứng dụng đang chạy. Phiên tối đa 60 giây." :
      " · Máy chủ chưa cấu hình root child helper.");
  }
  if (ownedIsDiagnostic()) {
    const mode = modes[ownedOperation.value];
    const probe = ownedReaderAccess.root_probe;
    const detail = ownedOperation.value !== "root" ? "" :
      probe?.status === "unconfirmed" ? " · Không xác minh được UID 0 qua su (có thể chưa cấp quyền, không hỗ trợ hoặc hết thời gian)." :
      probe?.status === "not_requested" ? " · Bấm Kiểm tra UID root nếu muốn yêu cầu quyền su trên điện thoại." : "";
    return `${prefix} · UID chế độ: ${mode.execution_uid ?? "chưa xác minh"} · Chưa có luồng đọc byte cho chế độ này.${detail}`;
  }
  if (ownedIsRootApp()) {
    const result = ownedDebugTarget;
    return prefix + (result ? ` · Reader UID 0 · App UID ${result.target_uid} · ${result.selinux_context}` :
      " · Chọn ứng dụng để xem thông tin đăng ký. Probe PID cần ADB UID 0.");
  }
  if (ownedIsDebug()) {
    const message = ownedDebugTarget ?
      `UID chạy reader ${ownedDebugTarget.execution_uid}. Kết quả đọc byte sẽ hiện trong snapshot.` :
      modes.debug.reason === "debug_requires_adb_shell" ? "Debug Reader cần ADB shell UID 2000." :
      ownedDebugPackages.length ? "Chọn package để kiểm tra run-as." : "Máy chủ chưa cấu hình package debug.";
    return `${prefix} · ${message}`;
  }
  return `${prefix} · ${ownedIsApp() ? "Quyền đọc byte RAM chưa được kiểm tra." : "Fixture chạy bằng ADB shell UID 2000."}`;
}

async function ownedRequest(path, payload) {
  const options = payload === undefined ? undefined : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
  };
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "Không tìm thấy phiên.");
  return data;
}

let ownedStorageEnabled = false;
let ownedStorageRenderedJob;

async function ownedStorageStatus() {
  const storage = await ownedRequest("/api/owned/storage");
  ownedStorageEnabled = storage.enabled;
  const info = ownedElement("storage-status");
  info.hidden = !storage.enabled && storage.zip_history_limit_bytes == null;
  ownedElement("storage-history").hidden = !storage.enabled || !storage.history.length;
  const items = ownedElement("storage-history-items");
  items.replaceChildren();
  for (const row of storage.history) {
    const session = row.id.split("/")[0];
    const date = new Date(row.created_ns / 1000000);
    const item = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = date.toLocaleString() + " · " + ownedNumber.format(row.logical_bytes) + " B";
    button.addEventListener("click", () => {
      if (!ownedActive.has(ownedJob?.state)) void ownedRefresh(session);
    });
    item.append(button);
    items.append(item);
  }
  if (storage.enabled) {
    info.textContent = [
      storage.encrypted ? "AES-256-GCM" : "",
      storage.unique_bytes ? "Tỷ lệ sau nén " + ownedCoverage.format(storage.compressed_bytes / storage.unique_bytes) : "",
      storage.logical_bytes ? "Tiết kiệm khối " + ownedCoverage.format(1 - storage.compressed_bytes / storage.logical_bytes) : "",
      `Trống ${ownedNumber.format(storage.free_bytes)} B`,
      `Logic ${ownedNumber.format(storage.logical_bytes)} B`,
      `Sau dedup ${ownedNumber.format(storage.unique_bytes)} B`,
      `Khối đã nén ${ownedNumber.format(storage.compressed_bytes)} B`,
      `Kho trên đĩa ${ownedNumber.format(storage.database_bytes)} B`,
      storage.database_limit_bytes == null ? "Chưa đặt trần file DB" :
        `Trần file DB ${ownedNumber.format(storage.database_limit_bytes)} B`,
      storage.reserve_bytes == null ? "" : `Dự phòng kho ${ownedNumber.format(storage.reserve_bytes)} B`,
    ].filter(Boolean).join(" · ");
  }
  if (storage.zip_history_limit_bytes != null) {
    const quota = ownedNumber.format(storage.zip_history_bytes) + "/" +
      ownedNumber.format(storage.zip_history_limit_bytes) + " B ZIP";
    info.textContent = storage.enabled ? info.textContent + " · " + quota : quota;
  }
  ownedControls();
}
function ownedControls() {
  const active = ownedActive.has(ownedJob?.state);
  const locked = active || ownedScanning || ownedPending;
  const app = ownedIsApp();
  const debug = ownedIsProcessCapture();
  const rootApp = ownedIsRootApp();
  const full = ownedIsFull();
  const rootChild = ownedIsRootChild();
  const perfetto = ownedIsPerfetto();
  const diagnostic = ownedIsDiagnostic();
  const packageMode = app || debug || perfetto;
  const captures = !app && !diagnostic;
  const storageField = ownedElement("storage-mode-field");
  storageField.hidden = !ownedStorageEnabled || !captures || perfetto;
  ownedElement("storage-mode").disabled = locked || storageField.hidden;
  const repeating = perfetto || ownedMode.value === "continuous";
  const consent = ownedElement("profile-consent");
  ownedElement("profile-consent-field").hidden = !perfetto;
  consent.disabled = locked || !perfetto;
  consent.required = perfetto;
  const rootConsent = ownedElement("root-app-consent");
  ownedElement("root-registry").hidden = !rootApp;
  ownedElement("root-registry").disabled = ownedScanning || ownedPending || !rootApp;
  const details = ownedRootDetails;
  const reviewed = details?.package === ownedPackage.value && details?.review === "REVIEWED" && details?.uid != null;
  ownedElement("root-register").disabled = locked || !reviewed ||
    details?.verification === "VERIFIED" || !ownedElement("root-registration-consent").checked;
  ownedElement("root-verify").disabled = locked || !ownedPackage.value;
  ownedElement("root-unregister").disabled = locked || !details?.registration || details.package !== ownedPackage.value;
  const samePackage = details?.package === ownedPackage.value;
  ownedElement("root-filter").disabled = locked;
  ownedElement("root-registration-consent").disabled = locked;
  const rawConsent = ownedElement("root-raw-consent");
  const rawEligible = canAuthorizeRootAppReader(details, ownedPackage.value);
  rawConsent.disabled = locked || !rootApp || !rawEligible;
  ownedElement("root-raw-authorize").disabled = locked || !rawEligible ||
    details?.raw_reader_authorized === true || !rawConsent.checked;
  ownedElement("root-raw-revoke").disabled = ownedScanning || ownedPending || !rootApp || !samePackage ||
    details?.access !== "NOT_PROBED";
  ownedElement("root-app-consent-field").hidden = !rootApp;
  rootConsent.disabled = locked || !rootApp;
  rootConsent.required = rootApp;
  const durationInput = ownedForm.elements.namedItem("duration_seconds");
  const intervalInput = ownedForm.elements.namedItem("interval_seconds");
  durationInput.min = perfetto ? "1" : ".1";
  durationInput.max = perfetto ? "60" : "3600";
  intervalInput.min = perfetto ? ".2" : ".1";
  intervalInput.max = perfetto ? "5" : "3600";
  ownedElement("profile-output").hidden = !perfetto || !ownedJob?.profile || active;
  ownedDevice.disabled = locked || ownedDevice.options.length === 0;
  ownedOperation.disabled = locked;
  ownedPackageSearch.disabled = locked || !packageMode || !ownedPackages.length;
  ownedPackage.disabled = locked || !packageMode || !ownedPackages.length;
  for (const group of ownedForm.querySelectorAll(".owned-app-field")) group.hidden = !packageMode;
  ownedElement("debug-pid-field").hidden = !debug;
  ownedElement("debug-budget-field").hidden = !debug || full;
  ownedElement("debug-budget").disabled = !debug || full || locked;
  ownedElement("root-full-fields").hidden = !rootApp;
  ownedElement("root-full-fields").disabled = !rootApp || locked;
  ownedElement("root-recording-note").hidden = !full;
  const recording = ownedJob?.screen_recording;
  const recordingNote = ownedElement("screen-recording");
  recordingNote.hidden = !recording;
  const videoAvailable = recording?.status === "completed" && !active;
  ownedElement("screen-actions").hidden = !videoAvailable;
  const videoLink = ownedElement("screen-download");
  if (videoAvailable) videoLink.href = `/api/owned/${ownedJob.id}/screen`;
  else videoLink.removeAttribute("href");
  if (recording) {
    const state = {starting: "Đang mở trình quay", recording: "Đang quay màn hình",
      completed: "Đã lưu video màn hình", failed: "Không hoàn tất quay màn hình"}[recording.status];
    recordingNote.textContent = [
      state, recording.file ? `${ownedJob.id}/${recording.file}` : null,
      recording.started_at ? `Bắt đầu ${new Date(recording.started_at).toLocaleString("vi-VN")}` : null,
      recording.finished_at ? `Kết thúc ${new Date(recording.finished_at).toLocaleString("vi-VN")}` : null,
      recording.error,
    ].filter(Boolean).join(" · ");
  }
  for (const key of ["root-full-budget", "root-session-budget", "root-metadata", "root-reserve"]) {
    ownedElement(key).disabled = !full || locked;
    ownedElement(key).closest("label").hidden = !full;
  }
  ownedElement("root-scope").options[1].disabled = ownedDebugTarget?.full_capture === false;
  if (full) {
    const selection = new Set(Array.from(ownedDebugPids.selectedOptions, option => Number(option.value)));
    const inventory = (ownedDebugTarget?.processes ?? []).filter(row => selection.has(row.pid) && row.inventory);
    const bytes = inventory.reduce((sum, row) => sum + row.inventory.readable_bytes, 0);
    const mapped = inventory.reduce((sum, row) => sum + row.inventory.mapped_bytes, 0);
    const mappings = inventory.reduce((sum, row) => sum + row.inventory.mappings, 0);
    const limit = ownedElement("root-full-budget").valueAsNumber * 1048576;
    const planned = inventory.reduce((sum, row) => sum + Math.min(limit, row.inventory.mapped_bytes), 0);
    ownedElement("root-inventory").textContent = inventory.length ?
      `${selection.size} PID · ${mappings} mapping · ${mapped.toLocaleString()} B ánh xạ · ${bytes.toLocaleString()} B có cờ r · tối đa ${planned.toLocaleString()} B sẽ thử đọc mỗi nhịp, cộng metadata ZIP` :
      "Chọn PID đã xác minh. Khi capture sẽ thử cả mapping không có cờ r.";
  } else {
    ownedElement("root-inventory").textContent = "";
  }
  ownedElement("root-count-field").hidden = !rootChild;
  ownedForm.elements.namedItem("child_count").disabled = !rootChild || locked;
  ownedDebugPids.disabled = locked || !debug || !ownedDebugTarget?.processes.length;
  for (const group of ownedForm.querySelectorAll(".owned-fixture-field")) {
    group.hidden = !captures || perfetto;
    group.querySelector("select, input").disabled = !captures || perfetto || locked;
  }
  for (const group of ownedForm.querySelectorAll(".owned-repeat")) {
    group.hidden = !captures || !repeating;
    group.querySelector("input").disabled = !captures || !repeating || locked;
  }
  ownedElement("fixture-output").hidden = !captures;
  ownedElement("access-note").textContent = ownedAccessSummary();
  ownedElement("app-results").hidden = !app || !ownedAppReport;
  const pidCount = ownedDebugPids.selectedOptions.length;
  ownedElement("start").hidden = diagnostic;
  ownedElement("start").disabled = diagnostic || locked || !ownedDevice.value || ((app || perfetto) && !ownedPackage.value) ||
    (perfetto && (!ownedPerfettoEnabled || ownedReaderAccess?.adb.uid !== 2000 || !consent.checked)) ||
    (debug && (!ownedDebugTarget || pidCount < 1 || pidCount > 8)) ||
    (rootApp && (!rootConsent.checked || ownedReaderAccess?.adb.uid !== 0)) ||
    (full && ownedDebugTarget?.full_capture === false) ||
    (rootChild && (!ownedRootChildrenEnabled || ownedReaderAccess?.root_probe?.status !== "verified")) ||
    (!packageMode && !rootChild && ownedReaderAccess?.adb.uid === 0);
  ownedElement("start").textContent = app ? "Đo RAM ứng dụng" : perfetto ? "Ghi profile Perfetto" :
    repeating ? "Bắt đầu phiên" : "Bắt đầu chụp";
  ownedElement("stop").disabled = ownedPending || !active;
  ownedElement("stop").hidden = !captures;
  ownedElement("rescan").disabled = locked;
  ownedElement("root-probe").hidden = ownedOperation.value !== "root" && !rootChild;
  ownedElement("root-probe").disabled = locked || !ownedDevice.value;
  ownedElement("stop").textContent = ownedJob?.configuration.mode === "continuous" ? "Dừng phiên" : "Hủy chụp";
  ownedElement("app-process").disabled = locked || !ownedAppReport?.processes.length;
  ownedElement("app-maps").disabled = locked || !ownedAppReport?.processes.length;
  ownedElement("app-export").disabled = locked || !ownedAppReport;
  ownedElement("app-maps").textContent = ownedElement("app-process").value ? "Xem vùng nhớ process" : "Kiểm kê metadata mọi process";
  ownedLldbControls();
}

function ownedLldbControls() {
  const consent = ownedElement("lldb-consent");
  const deadline = ownedElement("lldb-attach-seconds");
  const lease = ownedElement("lldb-session-seconds");
  const selected = ownedDebugPids.selectedOptions;
  const valid = ownedIsDebug() && ownedDevice.value && ownedDebugTarget?.package === ownedPackage.value &&
    selected.length === 1 && !ownedScanning && !ownedPending && !ownedActive.has(ownedJob?.state);
  ownedElement("lldb-panel").hidden = !ownedLldbEnabled;
  consent.disabled = !valid || ownedLldbBusy;
  ownedElement("lldb-attach").disabled = !valid || ownedLldbBusy || !consent.checked ||
    !deadline.value || !deadline.validity.valid || !lease.value || !lease.validity.valid;
}

const ownedLldbStates = {
  PREPARING: "Đang xác minh package và PID",
  ATTACHING: "Đang attach",
  STOPPED: "Đã attach · tiến trình đang dừng",
  RUNNING: "Tiến trình đang chạy",
  DETACHING: "Đang detach",
  DETACHED: "Đã detach",
  CANCELLED: "Đã hủy trước khi attach",
  TIMED_OUT: "Hết thời hạn",
  DISCONNECTED: "Mất kết nối USB",
  FAILED: "Phiên gặp lỗi",
};
const ownedLldbReasons = {
  host_interrupted: "Máy chủ bị gián đoạn",
  attach_timeout: "Hết thời gian chờ attach",
  session_timeout: "Hết thời gian giữ phiên",
  target_unverified: "PID đã đổi hoặc thiếu quyền debug",
  target_changed: "Danh tính PID thay đổi khi attach",
  packaged_helpers_missing: "APK thiếu helper LLDB đã cấu hình",
  detach_unconfirmed: "Chưa xác nhận debugger đã detach",
  target_executable_unavailable: "Thiếu executable Android để phân giải module",
  debugger_exited: "Debugger kết thúc trước yêu cầu",
  lldb_failed: "Máy chủ không mở được phiên LLDB",
  invalid_debugger_report: "Evidence debugger không hợp lệ",
};

function ownedLldbRender(sessions) {
  const fingerprint = JSON.stringify(sessions);
  if (fingerprint === ownedLldbView) return;
  ownedLldbView = fingerprint;
  const body = ownedElement("lldb-sessions");
  body.replaceChildren();
  for (const session of sessions) {
    const row = body.insertRow();
    row.insertCell().textContent = `${session.package} · PID ${session.pid} · USB ${session.device_id}`;
    const state = [ownedLldbStates[session.state] || session.state, ownedLldbReasons[session.reason]];
    if (session.cleanup?.remote === "device_deadline") state.push("Chưa xác nhận helper đã thoát trên thiết bị");
    if (session.cleanup?.forward === false) state.push("Chưa xác nhận đã gỡ ADB forward");
    if (session.cleanup?.local === false) state.push("Chưa xác nhận đã dọn worker cục bộ");
    row.insertCell().textContent = state.filter(Boolean).join(" · ");
    const evidence = row.insertCell();
    const actions = row.insertCell();
    if (session.report) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = `Stop ${session.stop_id} · ${session.threads} thread · ${session.modules} module`;
      button.setAttribute("aria-label", `Xem evidence PID ${session.pid}, stop ${session.stop_id}`);
      const path = `/api/owned/lldb/${session.id}/stops/${session.stop_id}`;
      button.addEventListener("click", async () => {
        try {
          ownedShowAnalysis(await ownedRequest(path));
          ownedElement("offline-analysis").open = true;
          ownedElement("analysis-status").scrollIntoView({block: "nearest"});
        } catch (error) {
          ownedElement("lldb-status").textContent = error.message;
        }
      });
      evidence.append(button);
      const download = document.createElement("a");
      download.href = path;
      download.download = `stop-${session.stop_id}.json`;
      download.textContent = "Tải JSON";
      evidence.append(" ", download);
    }
    if (["PREPARING", "ATTACHING", "STOPPED", "RUNNING", "DETACHING"].includes(session.state)) {
      const button = document.createElement("button");
      button.type = "button";
      button.disabled = session.state === "DETACHING";
      button.textContent = ["PREPARING", "ATTACHING"].includes(session.state) ? "Hủy attach" : "Detach";
      button.setAttribute("aria-label", `${button.textContent} PID ${session.pid}`);
      button.addEventListener("click", async () => {
        button.disabled = true;
        try {
          await ownedRequest(`/api/owned/lldb/${session.id}/detach`, {});
        } catch (error) {
          ownedElement("lldb-status").textContent = error.message;
          button.disabled = false;
        }
      });
      actions.append(button);
    }
  }
}

async function ownedLldbRefresh() {
  try {
    const {enabled, sessions} = await ownedRequest("/api/owned/lldb");
    ownedLldbEnabled = enabled;
    ownedLldbControls();
    if (enabled) ownedLldbRender(sessions);
  } catch (error) {
    if (ownedLldbEnabled) ownedElement("lldb-status").textContent = error.message;
  } finally {
    if (ownedLldbEnabled) setTimeout(ownedLldbRefresh, 700);
  }
}

for (const id of ["lldb-consent", "lldb-attach-seconds", "lldb-session-seconds"]) {
  ownedElement(id).addEventListener("input", ownedLldbControls);
}
for (const control of [ownedOperation, ownedDevice, ownedPackage, ownedDebugPids]) {
  control.addEventListener("change", () => {
    ownedElement("lldb-consent").checked = false;
    ownedLldbControls();
  });
}
ownedElement("lldb-attach").addEventListener("click", async () => {
  const status = ownedElement("lldb-status");
  ownedLldbBusy = true;
  ownedLldbControls();
  status.textContent = "Đang gửi yêu cầu attach…";
  try {
    const pid = Number(ownedDebugPids.selectedOptions[0].value);
    await ownedRequest("/api/owned/lldb", {
      device_id: Number(ownedDevice.value), package: ownedPackage.value, pid, authorized: true,
      attach_seconds: ownedElement("lldb-attach-seconds").valueAsNumber,
      session_seconds: ownedElement("lldb-session-seconds").valueAsNumber,
    });
    ownedElement("lldb-consent").checked = false;
    status.textContent = `Đã gửi yêu cầu attach PID ${pid}.`;
  } catch (error) {
    status.textContent = error.message;
  } finally {
    ownedLldbBusy = false;
    ownedLldbControls();
  }
});
void ownedLldbRefresh();

function ownedClearMaps() {
  ownedAppMaps = undefined;
  ownedMapPage = 0;
  ownedElement("app-map-results").hidden = true;
  ownedElement("app-map-rows").replaceChildren();
}

function ownedClearApp() {
  ownedAppReport = undefined;
  ownedElement("app-rows").replaceChildren();
  ownedElement("app-process").replaceChildren();
  ownedClearMaps();
  ownedControls();
}

function ownedFilterPackages() {
  const old = ownedPackage.value;
  const term = ownedPackageSearch.value.trim().toLowerCase();
  const filter = ownedElement("root-filter").value;
  const rows = ownedIsRootApp() ? ownedRootApps.filter(row =>
    (filter === "all" || (filter === "system" && row.system) || (filter === "third-party" && !row.system)
     || (filter === "registered" && row.registration) || (filter === "unregistered" && !row.registration)
     || (filter === "verified" && row.verification === "VERIFIED") || (filter === "readable" && row.readable)
     || (filter === "unsupported" && row.access === "UNSUPPORTED")) &&
    (row.package.toLowerCase().includes(term) || row.label.toLowerCase().includes(term))) :
    ownedPackages.filter(name => name.toLowerCase().includes(term)).map(name => ({package: name, label: name}));
  const visible = rows.map(row => row.package);
  ownedPackage.replaceChildren(new Option("Chọn ứng dụng", ""), ...rows.map(row =>
    new Option(row.registration ? `${row.label} · ${row.registration}` : row.label, row.package)));
  if (visible.includes(old)) ownedPackage.value = old;
  ownedControls();
}

async function ownedLoadPackages(force = false) {
  if (!ownedDevice.value || (!ownedIsApp() && !ownedIsProcessCapture() && !ownedIsPerfetto())) return;
  const key = `${ownedDevice.value}:${ownedOperation.value}`;
  if (!force && ownedCatalogDevice === key) return;
  ownedDebugTarget = undefined;
  ownedRootDetails = undefined;
  ownedRootApps = [];
  ownedDebugPids.replaceChildren();
  if (ownedIsDebug()) {
    ownedPackages = ownedIsDebug() && ownedReaderAccess?.modes.debug.memory_access === "requires_target_probe" ?
      ownedDebugPackages : [];
    ownedCatalogDevice = key;
    ownedFilterPackages();
    return;
  }
  ownedScanning = true;
  ownedPackages = [];
  ownedCatalogDevice = "";
  ownedClearApp();
  ownedFilterPackages();
  try {
    const request = {device_id: Number(ownedDevice.value)};
    if (ownedIsRootApp()) {
      const report = await ownedRequest("/api/owned/root-app-catalog", request);
      ownedRootApps = report.apps;
      ownedPackages = report.apps.map(row => row.package);
      ownedElement("status").textContent = `${report.apps.length} package đã cài · ADB UID ${report.execution_uid} · SELinux ${report.selinux}`;
    } else {
      const {packages, device_access} = await ownedRequest("/api/app-memory/packages", request);
      ownedPackages = packages;
      ownedElement("status").textContent = `${packages.length} package · ADB UID ${device_access.uid}`;
    }
    ownedCatalogDevice = key;
    ownedFilterPackages();
  } catch (error) {
    ownedElement("error").textContent = error.message;
  } finally {
    ownedScanning = false;
    ownedControls();
  }
  if (ownedIsRootApp() && ownedPackage.value) await ownedRootAction("details");
}

async function ownedRootAction(action) {
  const selected = ownedPackage.value;
  const previousDetails = ownedRootDetails;
  ownedRootDetails = undefined;
  ownedDebugTarget = undefined;
  ownedDebugPids.replaceChildren();
  ownedElement("root-details").textContent = "";
  ownedElement("root-hashes").replaceChildren();
  if (!ownedIsRootApp() || !selected) { ownedControls(); return; }
  ownedScanning = true;
  const request = {device_id: Number(ownedDevice.value), package: selected};
  if (action === "register") {
    request.authorized = ownedElement("root-registration-consent").checked;
    request.apk_hashes = previousDetails?.apk_hashes;
  } else if (action === "raw-authorize") {
    request.authorized = ownedElement("root-raw-consent").checked;
    request.apk_hashes = previousDetails?.apk_hashes;
  }
  ownedElement("root-registration-consent").checked = false;
  ownedElement("root-raw-consent").checked = false;
  ownedElement("root-app-consent").checked = false;
  const feedback = ownedElement("error");
  feedback.textContent = "";
  ownedControls();
  try {
    if (action === "unregister") await ownedRequest("/api/owned/root-app-unregister", request);
    const row = await ownedRequest(`/api/owned/root-app-${action === "unregister" ? "details" : action}`, request);
    ownedRootDetails = row;
    ownedRootApps = ownedRootApps.map(app => app.package === row.package ?
      {...app, ...row, readable: row.raw_reader_authorized === true &&
        row.verification === "VERIFIED" && app.readable} : app);
    ownedFilterPackages();
    const reasons = {system_app: "Ứng dụng hệ thống", shared_uid: "UID dùng chung",
      uid_outside_app_range: "UID ngoài phạm vi hỗ trợ", uid_unavailable: "Chưa xác minh được UID",
      raw_reader_authorization_required: "Chưa cho phép Lab thử kernel access",
      reader_approval_missing: "Cần phê duyệt APK độc lập trên máy chủ."};
    ownedElement("root-details").textContent = [
      row.package, row.system ? "Hệ thống" : "Bên thứ ba", `Android user ${row.user ?? "—"} · UID ${row.uid ?? "—"}`,
      `Phiên bản ${row.version_name ?? "—"} (${row.version_code ?? "—"})`, `${row.apk_count} APK`,
      row.discovery, row.review, row.registration ?? "Chưa đăng ký", row.verification, row.access,
      row.raw_reader_authorized ? "Đã cấp quyền thử trong registry" : "Chưa cho phép Lab thử kernel access",
      reasons[row.reason], reasons[row.access_reason], row.access_reason === "raw_reader_authorization_required" ?
        "Cần cấp quyền thử riêng trong Lab trước khi probe PID" : "", "Chứng chỉ ký chưa có dữ liệu"
    ].filter(Boolean).join(" · ");
    for (const apk of row.apks ?? []) {
      const item = document.createElement("li");
      const size = apk.size == null ? "—" : ownedNumber.format(apk.size) + " B";
      item.textContent = `${apk.path} · ${size} · ${apk.sha256 ?? "Không đọc được SHA-256"}`;
      ownedElement("root-hashes").append(item);
    }
  } catch (error) {
    feedback.textContent = error.message;
  } finally {
    ownedScanning = false;
    ownedControls();
  }
  if (ownedRootDetails?.verification === "VERIFIED" && ownedRootDetails.access === "NOT_PROBED" &&
      ownedReaderAccess?.adb.uid === 0) {
    await ownedLoadDebugTargets();
  }
}

async function ownedLoadDebugTargets() {
  ownedDebugTarget = undefined;
  ownedElement("root-app-consent").checked = false;
  ownedDebugPids.replaceChildren();
  ownedControls();
  if (!ownedIsProcessCapture() || !ownedDevice.value || !ownedPackage.value) return;
  const root = ownedIsRootApp();
  ownedScanning = true;
  ownedElement("error").textContent = "";
  ownedElement("status").textContent = root ? "Đang xác minh danh tính PID; quyền đọc sẽ được xác định khi thử từng mapping…" :
    "Đang kiểm tra run-as và danh sách PID…";
  ownedControls();
  try {
    ownedDebugTarget = await ownedRequest(root ? "/api/owned/root-app-targets" : "/api/owned/debug-targets", {
      device_id: Number(ownedDevice.value), package: ownedPackage.value,
    });
    if (root) {
      const readable = ownedDebugTarget.processes.some(row => row.memory_access === "readable");
      ownedRootApps = ownedRootApps.map(app => app.package === ownedDebugTarget.package ? {...app, readable} : app);
    }
    ownedDebugPids.replaceChildren(...ownedDebugTarget.processes.map((row) => {
      const status = root ? (row.memory_access === "readable" ? "PROBE OK · vẫn kiểm từng mapping" :
        row.memory_access === "unsupported_uid" ? "UNSUPPORTED · UID khác package" :
        row.memory_access === "permission_denied" ?
          "Kernel từ chối · không capture PID này" :
        row.start_ticks != null && row.memory_access === "read_failed" ?
          "Probe byte mẫu không thành công · vẫn thử từng mapping" :
        row.start_ticks != null && row.memory_access === "timeout" ?
          "Probe byte mẫu quá hạn · vẫn thử từng mapping" :
        row.memory_access === "unsupported" ?
          "API không hỗ trợ · không capture PID này" :
        row.start_ticks != null ? `${ownedStates[row.memory_access] || row.memory_access} · vẫn thử khi chụp` :
        (ownedStates[row.memory_access] || row.memory_access)) : "";
      const option = new Option(`${row.name} · PID ${row.pid}${status ? " · " + status : ""}`, row.pid);
      option.disabled = root && (row.start_ticks == null ||
        ["unsupported_uid", "permission_denied", "unsupported", "process_changed", "target_unverified"].includes(row.memory_access));
      return option;
    }));
    if (ownedDebugPids.options.length === 1 && !ownedDebugPids.options[0].disabled) ownedDebugPids.options[0].selected = true;
    const count = ownedDebugTarget.processes.length;
    ownedElement("status").textContent = count ?
      `${count} PID đang chạy · Probe chưa kết luận cần xác minh danh tính. PID bị kernel từ chối hoặc API không hỗ trợ sẽ bị khóa.` :
      "Package chưa có process đang chạy.";
  } catch (error) {
    ownedElement("status").textContent = "";
    ownedElement("error").textContent = error.message;
  } finally {
    ownedScanning = false;
    ownedControls();
  }
}

async function ownedScan() {
  ownedScanning = true;
  ownedControls();
  const feedback = ownedElement("error");
  try {
    const { devices, targets } = await ownedRequest("/api/owned/devices");
    void ownedStorageStatus().catch(() => {});
    ownedDebugPackages = targets.find((target) => target.id === "debug_process")?.packages ?? [];
    ownedRootChildrenEnabled = targets.some((target) => target.id === "root_owned_child");
    ownedPerfettoEnabled = targets.some((target) => target.id === "perfetto_profile");
    const previous = ownedDevice.value;
    ownedDevice.replaceChildren(...devices.map((row) =>
      new Option(row.label + " (" + row.model + ") · USB " + row.id, row.id)));
    if (devices.some((row) => String(row.id) === previous)) ownedDevice.value = previous;
    if (previous !== ownedDevice.value) {
      ownedCatalogDevice = "";
      ownedPackages = [];
      ownedPackageSearch.value = "";
      ownedClearApp();
      ownedFilterPackages();
    }
    feedback.textContent = devices.length ? "" : "Chưa thấy thiết bị Android phù hợp qua USB.";
    ownedReaderAccess = undefined;
    if (ownedDevice.value) {
      try {
        ownedReaderAccess = await ownedRequest("/api/owned/access", {device_id: Number(ownedDevice.value)});
      } catch (error) {
        feedback.textContent = error.message;
      }
    }
  } catch (error) {
    ownedDevice.replaceChildren();
    ownedCatalogDevice = "";
    ownedReaderAccess = undefined;
    ownedPackages = [];
    ownedClearApp();
    ownedFilterPackages();
    feedback.textContent = error.message;
  } finally {
    ownedScanning = false;
    ownedControls();
  }
  if (ownedIsApp() || ownedIsProcessCapture() || ownedIsPerfetto()) await ownedLoadPackages(true);
}

function ownedRenderApp() {
  if (!ownedAppReport) return;
  const rows = ownedElement("app-rows");
  rows.replaceChildren();
  const chosen = ownedElement("app-process").value;
  for (const row of ownedAppReport.processes) {
    if (chosen && chosen !== String(row.pid)) continue;
    const tr = rows.insertRow();
    const metric = (value) => value === null ? "—" : ownedNumber.format(value);
    for (const value of [row.name, row.pid, metric(row.pss_kb), metric(row.rss_kb),
      metric(row.swap_pss_kb), row.status === "measured" ? "Đã đo" : "Thiếu số liệu"]) {
      tr.insertCell().textContent = String(value);
    }
  }
  ownedControls();
}

async function ownedMeasureApp() {
  ownedClearApp();
  ownedElement("status").textContent = "Đang đo PSS/RSS qua Android…";
  ownedAppReport = await ownedRequest("/api/app-memory/profile", {
    device_id: Number(ownedDevice.value), package: ownedPackage.value,
  });
  const report = ownedAppReport;
  const sum = report.reported_pss_sum_kb === null ? "chưa có số đo" : ownedNumber.format(report.reported_pss_sum_kb) + " KiB";
  ownedElement("app-summary").textContent = report.package + " · " + report.reported_process_count +
    " process Android báo cáo · PSS " + sum + " (" + report.measured_pss_count +
    "/" + report.reported_process_count + " process có số đo)";
  ownedElement("app-process").replaceChildren(new Option("Tất cả process đã đo", ""), ...report.processes.map((row) =>
    new Option(row.name + " · PID " + row.pid, row.pid)));
  ownedRenderApp();
  ownedElement("status").textContent = "ADB " + report.device_access.access + " (UID " + report.device_access.uid + ") · " + (report.processes.length ? "Đã đo RAM ứng dụng." : "Android không báo process đang chạy.");
}

function ownedRenderAppMaps() {
  if (!ownedAppMaps) return;
  const permission = ownedElement("app-map-permission").value;
  const reports = ownedAppMaps.processes || [ownedAppMaps];
  const allRows = reports.flatMap((p) => (p.regions || []).map((row) => ({...row, pid: p.pid, process: p.name})));
  const rows = allRows.filter((row) => !permission || row.permissions === permission);
  const pages = Math.max(1, Math.ceil(rows.length / OWNED_MAP_PAGE));
  ownedMapPage = Math.max(0, Math.min(pages - 1, ownedMapPage));
  const observed = reports.filter((p) => p.summary);
  const mapped = observed.reduce((sum, p) => sum + p.summary.mapped_bytes, 0);
  const readable = observed.reduce((sum, p) => sum + p.summary.readable_flag_bytes, 0);
  const complete = observed.filter((p) => p.summary.inventory_complete).length;
  const access = ownedAppMaps.device_access?.access || ownedAppMaps.access;
  ownedElement("app-map-summary").textContent =
    "ADB " + access + " · " + observed.length + "/" + reports.length + " process có metadata (" + complete +
    " báo cáo parse đầy đủ) · " + rows.length + "/" + allRows.length + " vùng · " +
    ownedNumber.format(mapped) + " B ánh xạ ảo · " + ownedNumber.format(readable) + " B có cờ r · byte RAM đọc: chưa đo.";
  const statusRows = ownedElement("app-map-process-status");
  statusRows.replaceChildren();
  for (const p of reports) {
    const tr = statusRows.insertRow();
    const status = p.summary ? (p.summary.inventory_complete ? "Đã kiểm kê metadata" : "Metadata một phần") :
      p.status === "not_attempted" ? "Chưa đo (hết ngân sách thời gian)" :
      p.reason === "process_changed" ? "Process đã thay đổi" : "Metadata không truy cập được";
    for (const value of [p.name, p.pid, p.summary?.observed_mappings ?? "—", status]) {
      tr.insertCell().textContent = String(value);
    }
  }
  ownedElement("app-map-page").textContent = "Trang " + (ownedMapPage + 1) + "/" + pages;
  ownedElement("app-map-prev").disabled = ownedMapPage === 0;
  ownedElement("app-map-next").disabled = ownedMapPage + 1 >= pages;
  const body = ownedElement("app-map-rows");
  body.replaceChildren();
  for (const row of rows.slice(ownedMapPage * OWNED_MAP_PAGE, (ownedMapPage + 1) * OWNED_MAP_PAGE)) {
    const tr = body.insertRow();
    for (const value of [row.pid, row.index, row.permissions, ownedNumber.format(row.bytes), row.kind]) {
      tr.insertCell().textContent = String(value);
    }
  }
  ownedElement("app-map-results").hidden = false;
}

function ownedOptions(select, values) {
  const previous = select.value;
  select.replaceChildren(new Option("Tất cả", ""), ...values.map((value) => new Option(ownedStates[value] || value, value)));
  if (values.includes(previous)) select.value = previous;
}

function ownedFilter() {
  if (!ownedArchive) return;
  const term = ownedElement("search").value.trim().toLowerCase();
  const permissions = ownedElement("permissions").value;
  const status = ownedElement("result").value;
  const input = ownedElement("range").value.trim();
  const bounds = input.match(/^(?:0x)?([0-9a-f]{1,16})\s*-\s*(?:0x)?([0-9a-f]{1,16})$/i);
  const first = bounds ? BigInt(`0x${bounds[1]}`) : 0n;
  const last = bounds ? BigInt(`0x${bounds[2]}`) : 0n;
  const rows = ownedElement("rows");
  rows.replaceChildren();
  if (input && (!bounds || last <= first)) {
    ownedElement("matches").textContent = "Nhập hai địa chỉ hex theo thứ tự tăng dần.";
    return;
  }
  const mappings = ownedArchive.regions.filter((row) =>
    (!term || [row.pathname, row.start, row.end, row.backing].some((value) => value?.toLowerCase().includes(term)))
    && (!permissions || permissions === row.permissions) && (!status || status === row.status)
    && (!bounds || BigInt(`0x${row.start}`) < last && BigInt(`0x${row.end}`) > first));
  const missing = ownedArchive.missing_ranges.length;
  ownedElement("matches").textContent = `${mappings.length}/${ownedArchive.regions.length} vùng · ${missing} khoảng thiếu trong archive`;
  for (const row of mappings) {
    const element = rows.insertRow();
    const missingBytes = row.requested_bytes - row.captured_bytes;
    const result = [
      ownedStates[row.status] || row.status,
      row.reason && row.reason !== row.status ? ownedStates[row.reason] || row.reason : "",
      missingBytes > 0 ? `thiếu ${ownedNumber.format(missingBytes)} B` : "",
    ].filter(Boolean).join(" · ");
    const address = `${row.start}–${row.end}`;
    const cell = element.insertCell();
    if (row.captured_ranges?.length) {
      cell.append(document.createTextNode(address));
      const spans = document.createElement("select");
      spans.setAttribute("aria-label", "Các đoạn đã thu");
      spans.add(new Option("Hex…", ""));
      for (const span of row.captured_ranges) {
        const start = BigInt("0x" + row.start) + BigInt(span.offset);
        spans.add(new Option(start.toString(16) + " · " + ownedNumber.format(span.bytes) + " B", start.toString(16)));
      }
      spans.addEventListener("change", () => {
        if (spans.value) void ownedHexPage(spans.value, 0);
        spans.value = "";
      });
      cell.append(spans);
    } else if (row.preview) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = address;
      button.setAttribute("aria-label", `Xem hex vùng ${address}`);
      button.addEventListener("click", () => void ownedHexPage(row.start, 0));
      cell.append(button);
    } else cell.textContent = address;
    for (const value of [row.permissions,
      `${row.pathname || "Ẩn danh"} · ${row.sharing === "private" ? "riêng" : "chia sẻ"}`,
      ownedNumber.format(row.size), ownedNumber.format(row.captured_bytes), result, row.preview || "—"]) {
      element.insertCell().textContent = value;
    }
  }
}

async function ownedHexPage(address, offset) {
  const path = ownedPath;
  const selection = { address, offset };
  ownedHex = selection;
  ownedElement("hex").hidden = false;
  ownedElement("hex-prev").disabled = true;
  ownedElement("hex-next").disabled = true;
  ownedElement("hex-status").textContent = "Đang đọc archive…";
  ownedElement("hex-bytes").textContent = "";
  try {
    const { view, verified } = await ownedRequest(`${path}?address=${address}&offset=${offset}`);
    if (ownedHex !== selection || path !== ownedPath) return;
    if (!verified || !view) throw new Error("SHA-256 không khớp.");
    const bytes = view.hex.split(" ");
    const lines = [];
    for (let index = 0; index < bytes.length; index += 16) {
      const first = (BigInt(`0x${view.start}`) + BigInt(index)).toString(16);
      lines.push(`${first}  ${bytes.slice(index, index + 16).join(" ")}`);
    }
    ownedElement("hex-bytes").textContent = lines.join("\n");
    ownedElement("hex-status").textContent = `Byte ${offset + 1}–${offset + bytes.length} / ${view.total}`;
    ownedElement("hex-prev").disabled = offset === 0;
    ownedElement("hex-next").disabled = offset + bytes.length >= view.total;
  } catch (error) {
    if (ownedHex === selection) ownedElement("hex-status").textContent = error.message;
  }
}

async function ownedInspect() {
  if (!ownedJob) return;
  const id = ownedElement("snapshot").value;
  if (!id) return;
  const report = ownedJob.snapshots.find((snapshot) => snapshot.id === id);
  if (report) ownedMetrics(report);
  const path = `/api/owned/${ownedJob.id}/snapshots/${id}`;
  if (path === ownedPath) return;
  ownedPath = path;
  ownedElement("integrity").textContent = "Đang kiểm tra SHA-256…";
  ownedElement("download").removeAttribute("href");
  ownedElement("rows").replaceChildren();
  ownedElement("hex").hidden = true;
  ownedHex = undefined;
  ownedArchive = undefined;
  try {
    const archive = await ownedRequest(path);
    if (ownedPath !== path) return;
    ownedArchive = archive;
    const manifest = archive.manifest;
    const summary = manifest.status === "complete" ? "Đầy đủ phần đủ điều kiện" :
      `Chưa đầy đủ · ${ownedStates[manifest.termination_reason] || manifest.termination_reason}`;
    const source = manifest.kind === "imported_memory" ? `Import ${manifest.source.format} · ` :
      manifest.kind === "root_app_process" ? "Root App Reader · " :
      manifest.kind === "root_owned_child" ? "Kiểm thử root child · Chỉ buffer đã đăng ký, không phải toàn bộ RAM · " : "";
    const scope = manifest.capture_result ? `${manifest.capture_result} · Capture không nguyên tử · ` : "";
    ownedElement("integrity").textContent = `${source}${scope}${summary} · ${archive.verified ? "SHA-256 archive khớp" : "SHA-256 archive không khớp"}`;
    ownedElement("download").href = `${path}/download`;
    for (const [id, field] of [["permissions", "permissions"], ["result", "status"]]) {
      ownedOptions(ownedElement(id), [...new Set(archive.regions.map((row) => row[field]))].sort());
    }
    ownedFilter();
  } catch (error) {
    if (ownedPath === path) {
      ownedPath = undefined;
      ownedElement("integrity").textContent = error.message;
    }
  }
}

function ownedRender(job) {
  const changed = job?.id !== ownedJob?.id;
  if (changed) {
    ownedProfileLoaded = undefined;
    ownedPath = undefined;
    ownedArchive = undefined;
    ownedClearDiff();
  }
  ownedJob = job;
  if (ownedActive.has(job?.state) || (changed && job?.configuration.target === "perfetto_profile")) {
    ownedOperation.value = job.configuration.target === "debug_process" ? "debug" :
      job.configuration.target === "root_owned_child" ? "root-owned" :
      job.configuration.target === "root_app_process" ? "root-app" :
      job.configuration.target === "perfetto_profile" ? "perfetto" : "fixture";
  }
  ownedControls();
  if (!job || ownedIsApp() || ownedIsDiagnostic()) return;
  const profile = job.configuration.target === "perfetto_profile";
  if (profile !== ownedIsPerfetto()) {
    ownedElement("progress").hidden = true;
    ownedElement("live").hidden = true;
    ownedElement("results").hidden = true;
    ownedElement("clock").textContent = "";
    return;
  }
  const active = ownedActive.has(job.state);
  const reason = job.reason && !["session_deadline", "completed", "cancelled"].includes(job.reason) ?
    ` · ${ownedStates[job.reason] || job.reason}` : "";
  const source = job.configuration.target === "debug_process" ? "Đọc tiến trình debug · " :
    job.configuration.target === "root_owned_child" ? "Kiểm thử root child · " :
    job.configuration.mode === "import" ? "Phiên import · " : "";
  const profileStatus = {PREPARING: "Đang chuẩn bị trace", CAPTURING: "Đang ghi counter",
    FINALIZING: "Đang phân tích / lưu báo cáo", COMPLETED: "Đã lưu profile (coverage chưa xác minh)"};
  const status = (profile ? "Perfetto · " + (profileStatus[job.state] || ownedStates[job.state]) :
    source + ownedStates[job.state]) + reason;
  if (ownedElement("status").textContent !== status) ownedElement("status").textContent = status;
  const progress = ownedElement("progress");
  progress.hidden = !active || job.remaining_seconds === null;
  if (!progress.hidden) {
    const duration = job.configuration.duration_seconds || job.configuration.max_capture_seconds;
    progress.max = duration;
    progress.value = Math.min(duration, job.elapsed_seconds);
  }
  if (profile) {
    ownedElement("live").hidden = true;
    ownedElement("results").hidden = true;
    ownedElement("clock").textContent = ownedNumber.format(job.elapsed_seconds) + " giây" +
      (active ? "" : " · " + (job.profile?.rows ?? 0) + " dòng báo cáo") +
      (job.profile ? " · " + job.profile.processes + " UPID · Chưa xác minh độ phủ/trace loss" : "");
    if (!active && job.profile) {
      const path = "/api/owned/" + job.id + "/profile";
      ownedElement("profile-download").href = path;
      ownedElement("profile-session").href = "/api/owned/" + job.id + "/session";
      if (ownedProfileLoaded !== job.id) {
        ownedProfileLoaded = job.id;
        void ownedRequest(path).then((report) => {
          if (ownedJob?.id !== job.id || !ownedIsPerfetto()) {
            if (ownedProfileLoaded === job.id) ownedProfileLoaded = undefined;
            return;
          }
          ownedElement("analysis-file").value = "";
          ownedShowAnalysis(report);
          ownedElement("offline-analysis").open = true;
        }).catch((error) => {
          if (ownedProfileLoaded === job.id) {
            ownedProfileLoaded = undefined;
            ownedElement("analysis-status").textContent = error.message;
          }
        });
      }
    }
    return;
  }
  const last = job.snapshots.at(-1);
  const clock = `${ownedNumber.format(job.elapsed_seconds)} giây · ${job.snapshots.length} snapshot · ${job.skipped.length} nhịp bỏ qua` +
    (job.active_pid ? ` · PID ${job.active_pid}` : "");
  ownedElement("clock").textContent = active && job.remaining_seconds !== null ?
    `${clock} · còn ${ownedNumber.format(job.remaining_seconds)} giây` : clock;
  const live = ownedElement("live");
  live.hidden = !["CAPTURING", "FINALIZING"].includes(job.state) || !job.progress;
  if (!live.hidden) {
    const progress = job.progress;
    if (progress.stream_bytes != null) {
      const phase = progress.decoded ? `Mapping ${progress.mapping}/${progress.mappings} · Đã giải mã` : "Đã nhận qua USB";
      live.textContent = `PID ${job.active_pid ?? "—"} · ${phase} ${ownedNumber.format(progress.stream_bytes)} B · ${ownedNumber.format(progress.bytes_per_second)} B/s`;
    } else {
      ownedCounters(live, progress, progress.bytes_per_second, true);
    }
  }
  ownedElement("results").hidden = !last;
  if (!last) return;
  const select = ownedElement("snapshot");
  if (select.options.length !== job.snapshots.length || select.options[0]?.value !== job.snapshots[0].id) {
    const previous = select.value;
    select.replaceChildren(...job.snapshots.map((row) =>
      new Option(`${ownedSnapshotLabel(row)} · ${row.status === "complete" ? "Đầy đủ" : "Chưa đầy đủ"}`, row.id)));
    select.value = job.snapshots.some((row) => row.id === previous) ? previous : last.id;
  }
  if (!active && ownedStorageRenderedJob !== job.id) {
    ownedStorageRenderedJob = job.id;
    void ownedStorageStatus().catch(() => {});
  }
  const session = ownedElement("session");
  session.hidden = active;
  session.href = `/api/owned/${job.id}/session`;
  ownedDiffOptions(job.snapshots);
  void ownedInspect();
}

function ownedClearDiff() {
  ownedDiffPath = undefined;
  ownedElement("diff-results").hidden = true;
  ownedElement("diff-download").hidden = true;
  ownedElement("diff-status").textContent = "";
}

function ownedSnapshotLabel(row) {
  const pid = ["debug_process", "root_owned_child", "root_app_process"].includes(row.kind) ? " · PID " + row.process.pid : "";
  const storage = row.storage;
  const label = "Lần " + row.sequence + pid;
  if (!storage) return label;
  return label + " · " + ownedNumber.format(storage.logical_bytes) + " B logic · " +
    ownedNumber.format(row.archive_bytes) + " B lưu thêm · " +
    storage.new_chunks + " khối mới · " + storage.reused_chunks + " khối tái sử dụng";
}

function ownedDiffOptions(snapshots) {
  ownedElement("diff").hidden = snapshots.length < 2;
  if (snapshots.length < 2) return;
  for (const [side, index] of [["left", 0], ["right", snapshots.length - 1]]) {
    const select = ownedElement(`diff-${side}`);
    if (select.options.length === snapshots.length && select.options[0]?.value === snapshots[0].id) continue;
    const previous = select.value;
    select.replaceChildren(...snapshots.map((row) => new Option(ownedSnapshotLabel(row), row.id)));
    select.value = snapshots.some((row) => row.id === previous) ? previous : snapshots[index].id;
  }
}

function ownedDiffRows(target, rows) {
  const body = ownedElement(target);
  body.replaceChildren();
  for (const row of rows) {
    const element = body.insertRow();
    for (const value of row) element.insertCell().textContent = value;
  }
}

async function ownedCompare(event) {
  event.preventDefault();
  ownedClearDiff();
  const left = ownedElement("diff-left").value;
  const right = ownedElement("diff-right").value;
  const status = ownedElement("diff-status");
  if (left === right) {
    status.textContent = "Chọn hai snapshot khác nhau.";
    return;
  }
  const path = `/api/owned/${ownedJob.id}/diff/${left}/${right}`;
  ownedDiffPath = path;
  status.textContent = "Đang đối chiếu archive…";
  try {
    const diff = await ownedRequest(path);
    if (ownedDiffPath !== path) return;
    const totals = diff.totals;
    const unpaired = diff.unpaired_mappings;
    const n = (value) => ownedNumber.format(value);
    status.textContent = `${n(totals.changed_bytes)} B thay đổi · ${n(totals.compared_bytes - totals.changed_bytes)} B giữ nguyên · ${n(totals.unknown_bytes)} B chưa đối chiếu · ${unpaired.left}/${unpaired.right} ánh xạ chưa ghép`;
    if (!diff.inventory_complete) status.textContent += " · danh sách vùng chưa đầy đủ";
    ownedDiffRows("diff-buffers", diff.buffers.map((row) =>
      [row.buffer, row.left_start || "—", row.right_start || "—", n(row.changed_bytes), n(row.unknown_bytes)]));
    const labels = { added: "Mới", removed: "Đã mất", changed: "Đổi thuộc tính", replaced: "Cùng địa chỉ, khác vùng ánh xạ" };
    const changes = { grown: "Tăng kích thước", shrunk: "Giảm kích thước", permissions: "Đổi quyền" };
    const mapSummary = (row) => row ? `${row.start}–${row.end} · ${row.permissions} · ${n(row.size)} B` : "—";
    ownedDiffRows("diff-mappings", diff.mapping_changes.map((row) =>
      [(row.changes ?? []).map((key) => changes[key]).join(" · ") || labels[row.status], (row.left || row.right).pathname || "Ẩn danh", mapSummary(row.left), mapSummary(row.right)]));
    ownedElement("diff-results").hidden = false;
    const download = ownedElement("diff-download");
    download.href = `${path}/download`;
    download.hidden = false;
  } catch (error) {
    if (ownedDiffPath === path) status.textContent = error.message;
  }
}

function ownedMetrics(report) {
  if (ownedMetricsId === report.id) return;
  ownedMetricsId = report.id;
  ownedCounters(ownedElement("metrics"), report.stats, report.bytes_per_second, false,
    report.kind === "imported_memory", report.kind === "root_owned_child");
}

function ownedCounters(element, bytes, speed, live, imported = false, rootChild = false) {
  const values = [
    [rootChild ? "Buffer được đăng ký" : "Vùng đã kiểm kê", bytes.total_mappings], ["Có cờ đọc", bytes.readable_mappings],
    ["Không có cờ đọc", bytes.total_mappings - bytes.readable_mappings],
    [imported ? "Vùng có đủ / một phần byte" : "Đọc trọn / một phần", `${bytes.captured_mappings} / ${bytes.partial_mappings}`],
    ["Vùng đã thử đọc", bytes.attempted_mappings ?? "\u2014"],
    ["Bị từ chối quyền", bytes.denied_mappings ?? (bytes.status_counts.permission_denied || 0)],
    ["Hết thời hạn", bytes.status_counts.timeout || 0],
    ["Cơ chế không được hỗ trợ", bytes.status_counts.unsupported || 0],
    ["Chưa thử đọc", bytes.status_counts.not_attempted || 0],
    [imported ? "Byte có trong tệp nguồn" : "Dữ liệu đã đọc (B)", bytes.captured_bytes],
    [live ? "Còn lại (B)" : "Thiếu (B)", bytes.eligible_missing_bytes],
    [live ? "Vùng còn lại" : "Vùng chưa đọc trọn", bytes.eligible_mappings - bytes.captured_mappings],
    [imported ? "Độ phủ byte trong bảng vùng của tệp" : "Độ phủ byte đủ điều kiện",
      bytes.coverage == null ? "—" : ownedCoverage.format(bytes.coverage)],
    ["Độ phủ mapping đọc trọn", bytes.eligible_mappings ?
      ownedCoverage.format(bytes.captured_mappings / bytes.eligible_mappings) : "—"],
    ["Byte trong mapping ch\u01b0a th\u1eed", bytes.not_attempted_mapping_bytes ?? "\u2014"],
    ["\u0110\u1ed9 ph\u1ee7 tr\u00ean t\u1ed5ng mapping", bytes.total_mapped_mapping_coverage == null ? "\u2014" :
      ownedCoverage.format(bytes.total_mapped_mapping_coverage)],
    [rootChild ? "Byte trong buffer đã đăng ký" : "Tổng byte ánh xạ ảo", bytes.mapped_bytes ?? "—"],
    ["Byte có cờ r (không phải quyền đọc ngoài)", bytes.readable_flag_bytes ?? "—"],
    ["Byte ngoài phạm vi capture", rootChild ? "Chưa kiểm kê" : bytes.outside_capture_scope_bytes ?? "—"],
    ["Độ phủ trên tổng byte ánh xạ", bytes.total_mapped_byte_coverage == null ? "—" :
      ownedNumber.format(100 * bytes.total_mapped_byte_coverage) + "%"],
    ["Kiểm kê mapping", bytes.inventory_complete == null ? "Chưa biết" :
      bytes.inventory_complete ? "Hoàn tất danh sách báo cáo" : "Chưa đầy đủ"],
    ["Tốc độ (B/s)", speed ?? "—"],
  ];
  element.replaceChildren(...values.map(([label, value]) => {
    const box = document.createElement("div");
    box.className = "metric";
    const number = document.createElement("strong");
    number.textContent = typeof value === "number" ? ownedNumber.format(value) : value;
    const caption = document.createElement("small");
    caption.textContent = label;
    box.append(number, caption);
    return box;
  }));
}

async function ownedRefresh(sessionId) {
  try {
    if (sessionId !== undefined && !/^[a-f0-9]{32}$/.test(sessionId)) throw new Error("Mã phiên không hợp lệ.");
    const { job } = await ownedRequest(sessionId ? `/api/owned/${sessionId}` : "/api/owned");
    ownedRender(job);
    if (ownedDevice.options.length && !ownedIsApp()) ownedElement("error").textContent = "";
  } catch (error) {
    ownedElement("error").textContent = error.message;
  } finally {
    if (ownedActive.has(ownedJob?.state)) ownedPoll = setTimeout(ownedRefresh, 150);
  }
}

ownedMode.addEventListener("change", ownedControls);
ownedOperation.addEventListener("change", () => {
  ownedElement("error").textContent = "";
  ownedControls();
  ownedElement("profile-consent").checked = false;
  ownedElement("root-app-consent").checked = false;
  ownedElement("root-raw-consent").checked = false;
  if (ownedIsApp()) {
    ownedElement("status").textContent = ownedAppReport ? "Đã đo RAM ứng dụng." : "Chọn ứng dụng để đo RAM.";
    void ownedLoadPackages();
  } else if (ownedIsPerfetto()) {
    ownedElement("status").textContent = "";
    void ownedLoadPackages();
    ownedRender(ownedJob);
  } else if (ownedIsProcessCapture()) {
    ownedElement("status").textContent = "";
    void ownedLoadPackages();
    ownedRender(ownedJob);
  } else if (ownedIsDiagnostic()) {
    ownedElement("status").textContent = "";
  } else {
    ownedElement("status").textContent = "";
    ownedRender(ownedJob);
  }
});
ownedDevice.addEventListener("change", () => {
  ownedCatalogDevice = "";
  ownedReaderAccess = undefined;
  ownedElement("profile-consent").checked = false;
  ownedElement("root-registration-consent").checked = false;
  ownedElement("root-raw-consent").checked = false;
  ownedElement("root-app-consent").checked = false;
  ownedPackages = [];
  ownedPackageSearch.value = "";
  ownedClearApp();
  ownedFilterPackages();
  void ownedScan();
});
ownedPackageSearch.addEventListener("input", () => {
  const previous = ownedPackage.value;
  ownedClearApp();
  ownedFilterPackages();
  if (ownedIsRootApp() && previous !== ownedPackage.value) void ownedRootAction("details");
  else if (ownedIsDebug() && previous !== ownedPackage.value) void ownedLoadDebugTargets();
});
ownedPackage.addEventListener("change", () => {
  ownedClearApp();
  if (ownedIsRootApp()) void ownedRootAction("details");
  else if (ownedIsDebug()) void ownedLoadDebugTargets();
});
ownedElement("root-filter").addEventListener("change", () => {
  ownedFilterPackages();
  void ownedRootAction("details");
});
ownedElement("root-registration-consent").addEventListener("change", ownedControls);
ownedElement("root-raw-consent").addEventListener("change", ownedControls);
for (const action of ["register", "verify", "unregister", "raw-authorize", "raw-revoke"]) {
  ownedElement(`root-${action}`).addEventListener("click", () => void ownedRootAction(action));
}
ownedDebugPids.addEventListener("change", () => {
  ownedElement("root-app-consent").checked = false;
  ownedControls();
});
ownedElement("root-app-consent").addEventListener("change", ownedControls);
ownedElement("root-scope").addEventListener("change", ownedControls);
ownedElement("root-full-budget").addEventListener("input", ownedControls);
ownedElement("profile-consent").addEventListener("change", ownedControls);
ownedElement("app-process").addEventListener("change", () => { ownedClearMaps(); ownedRenderApp(); });
ownedElement("app-map-permission").addEventListener("change", () => { ownedMapPage = 0; ownedRenderAppMaps(); });
ownedElement("app-map-prev").addEventListener("click", () => { ownedMapPage--; ownedRenderAppMaps(); });
ownedElement("app-map-next").addEventListener("click", () => { ownedMapPage++; ownedRenderAppMaps(); });
ownedElement("app-maps").addEventListener("click", async () => {
  const row = ownedAppReport?.processes.find((p) => String(p.pid) === ownedElement("app-process").value);
  if (!ownedAppReport?.processes.length || ownedPending || ownedScanning || ownedActive.has(ownedJob?.state)) return;
  ownedPending = true;
  ownedClearMaps();
  ownedControls();
  ownedElement("error").textContent = "";
  try {
    ownedAppMaps = await ownedRequest("/api/app-memory/maps", {
      device_id: Number(ownedDevice.value), package: ownedPackage.value, ...(row ? {pid: row.pid, name: row.name} : {}),
    });
    const reports = ownedAppMaps.processes || [ownedAppMaps];
    ownedOptions(ownedElement("app-map-permission"), [...new Set(reports.flatMap((p) => (p.regions || []).map((m) => m.permissions)))].sort());
    ownedRenderAppMaps();
  } catch (error) {
    ownedElement("error").textContent = error.message;
  } finally {
    ownedPending = false;
    ownedControls();
  }
});
ownedElement("app-export").addEventListener("click", () => {
  if (!ownedAppReport) return;
  const report = { ...ownedAppReport, mapping_metadata: ownedAppMaps || null };
  const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], {type: "application/json"}));
  const link = document.createElement("a");
  link.href = url;
  link.download = "app-memory-" + report.package + ".json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});
ownedForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (ownedElement("start").disabled) return;
  const app = ownedIsApp();
  if (app && !ownedPackage.value) return;
  let config = {device_id: Number(ownedDevice.value), target: "permission_probe", mode: ownedMode.value,
    max_capture_seconds: ownedForm.elements.namedItem("max_capture_seconds").valueAsNumber};
  if (config.mode === "continuous") {
    config.duration_seconds = ownedForm.elements.namedItem("duration_seconds").valueAsNumber;
    config.interval_seconds = ownedForm.elements.namedItem("interval_seconds").valueAsNumber;
  }
  if (ownedIsPerfetto()) {
    config = {target: "perfetto_profile", mode: "continuous", device_id: Number(ownedDevice.value),
      package: ownedPackage.value, duration_seconds: ownedForm.elements.namedItem("duration_seconds").valueAsNumber,
      interval_seconds: ownedForm.elements.namedItem("interval_seconds").valueAsNumber,
      consent_system_counters: ownedElement("profile-consent").checked};
    ownedElement("profile-consent").checked = false;
  } else if (ownedIsRootChild()) {
    config.target = "root_owned_child";
    config.child_count = ownedForm.elements.namedItem("child_count").valueAsNumber;
  } else if (ownedIsProcessCapture()) {
    const root = ownedIsRootApp();
    config.target = root ? "root_app_process" : "debug_process";
    config.package = ownedDebugTarget.package;
    config.pids = Array.from(ownedDebugPids.selectedOptions, (row) => Number(row.value));
    config.byte_budget = Number(ownedElement("debug-budget").value);
    if (root) {
      config.authorized = ownedElement("root-app-consent").checked;
      if (ownedIsFull()) {
        config.capture_scope = "full";
        config.byte_budget = ownedElement("root-full-budget").valueAsNumber * 1048576;
        config.session_bytes = ownedElement("root-session-budget").valueAsNumber * 1048576;
        config.metadata_bytes = ownedElement("root-metadata").valueAsNumber * 1024;
        config.disk_reserve_bytes = ownedElement("root-reserve").valueAsNumber * 1048576;
      }
      config.start_ticks = Object.fromEntries(ownedDebugTarget.processes
        .filter((row) => config.pids.includes(row.pid)).map((row) => [row.pid, row.start_ticks]));
      ownedElement("root-app-consent").checked = false;
    }
  }
  ownedPending = true;
  clearTimeout(ownedPoll);
  ownedControls();
  ownedElement("error").textContent = "";
  try {
    if (app) await ownedMeasureApp();
    else {
      ownedElement("status").textContent = "Đang gửi yêu cầu chụp";
      if (ownedStorageEnabled && !ownedElement("storage-mode-field").hidden &&
          ownedElement("storage-mode").value === "incremental") config.storage_mode = "incremental";
      ownedRender((await ownedRequest("/api/owned", config)).job);
      const url = new URL(location.href);
      if (url.searchParams.has("session")) {
        url.searchParams.delete("session");
        history.replaceState(null, "", url);
      }
      void ownedRefresh();
    }
  } catch (error) {
    ownedElement("error").textContent = error.message;
    ownedElement("status").textContent = !app && ownedJob ? ownedStates[ownedJob.state] : "";
  } finally {
    ownedPending = false;
    ownedControls();
  }
});
ownedElement("stop").addEventListener("click", async () => {
  ownedPending = true;
  ownedControls();
  try {
    await ownedRequest(`/api/owned/${ownedJob.id}/cancel`, {});
    clearTimeout(ownedPoll);
    void ownedRefresh();
  } catch (error) {
    ownedElement("error").textContent = error.message;
  } finally {
    ownedPending = false;
    ownedControls();
  }
});
ownedElement("root-probe").addEventListener("click", async () => {
  if (ownedElement("root-probe").disabled) return;
  ownedPending = true;
  ownedElement("error").textContent = "";
  ownedElement("status").textContent = "Đang kiểm tra UID root; nếu có yêu cầu cấp quyền, kiểm tra điện thoại.";
  ownedControls();
  try {
    ownedReaderAccess = await ownedRequest("/api/owned/access", {
      device_id: Number(ownedDevice.value), probe_root: true,
    });
    ownedElement("status").textContent = ownedReaderAccess.root_probe?.status === "verified" ?
      "Đã xác minh UID 0. Quyền đọc byte RAM chưa được kiểm chứng." :
      "Chưa xác minh được UID 0.";
  } catch (error) {
    ownedReaderAccess = undefined;
    ownedElement("status").textContent = "";
    ownedElement("error").textContent = error.message;
  } finally {
    ownedPending = false;
    ownedControls();
  }
});
ownedElement("rescan").addEventListener("click", ownedScan);
ownedElement("snapshot").addEventListener("change", ownedInspect);
ownedElement("diff-form").addEventListener("submit", ownedCompare);
ownedElement("diff-left").addEventListener("change", ownedClearDiff);
ownedElement("diff-right").addEventListener("change", ownedClearDiff);
ownedElement("hex-prev").addEventListener("click", () => void ownedHexPage(ownedHex.address, ownedHex.offset - 256));
ownedElement("hex-next").addEventListener("click", () => void ownedHexPage(ownedHex.address, ownedHex.offset + 256));
for (const id of ["search", "permissions", "result", "range"]) ownedElement(id).addEventListener("input", ownedFilter);
const ownedInitialSession = new URLSearchParams(location.search).get("session");
void ownedRefresh(ownedInitialSession ?? undefined).finally(() => {
  ownedControls();
  if (ownedInitialSession === null) void ownedScan();
});

function ownedValidateLiveAnalysis(report) {
  const s = report?.session;
  const bounded = (value) => typeof value === "string" && value.length <= 512;
  const textOrNull = (value) => value === null || bounded(value);
  const count = (value) => Number.isInteger(value) && value >= 0 && value < 2 ** 32;
  const id = (value) => typeof value === "string" && /^[1-9][0-9]{0,19}$/.test(value) &&
    BigInt(value) < 18446744073709551615n;
  const invalid = () => { throw new Error("Báo cáo LLDB session không hợp lệ."); };
  if (!report || report.schema !== "tft.lab.lldb-session.v1" || report.kind !== "lldb_live" ||
      report.scope !== "debugger_session_metadata" || report.raw_capture !== false ||
      !bounded(report.tool_version) || typeof report.truncated !== "boolean" || !s ||
      !Array.isArray(report.columns) || report.columns.join("|") !== "category|id|name|detail" ||
      !Array.isArray(report.rows) || report.rows.length > 384 || !id(s.pid) || Number(s.pid) > 4194304 ||
      !id(s.lldb_process_id) || typeof s.stop_id !== "string" || !/^[0-9]{1,10}$/.test(s.stop_id) ||
      !count(Number(s.stop_id)) || typeof s.package_declared_by_operator !== "string" ||
      s.package_declared_by_operator.length > 255 ||
      !/^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$/.test(s.package_declared_by_operator) ||
      s.package_ownership_verified !== false || s.state !== "stopped" ||
      !["lldb_live_session_api", "remote_plugin_and_no_core", "android_remote_plugin_and_stop"].includes(s.live_check) ||
      !bounded(s.platform) || !bounded(s.triple) || !textOrNull(s.plugin) ||
      (s.platform !== "remote-android" && !s.triple.toLowerCase().split("-").includes("android")) ||
      !bounded(s.exported_at) || !Number.isFinite(Date.parse(s.exported_at)) ||
      !count(s.threads_reported) || !count(s.modules_reported) || !count(s.unavailable_entries)) invalid();
  let threads = 0, modules = 0;
  const keys = new Set();
  for (const row of report.rows) {
    if (!Array.isArray(row) || row.length !== 4 || !textOrNull(row[2]) || !textOrNull(row[3])) invalid();
    if (row[0] === "thread" && id(row[1]) && typeof row[3] === "string" &&
        /^stop_reason=[0-9]+(?: · [\s\S]+)?$/.test(row[3])) threads++;
    else if (row[0] === "module" && typeof row[1] === "string" && /^(0|[1-9][0-9]{0,2})$/.test(row[1]) &&
        Number(row[1]) < Math.min(s.modules_reported, 256)) modules++;
    else invalid();
    const key = row[0] + ":" + row[1];
    if (keys.has(key)) invalid();
    keys.add(key);
  }
  const expectedThreads = Math.min(s.threads_reported, 128), expectedModules = Math.min(s.modules_reported, 256);
  if (threads > expectedThreads || modules > expectedModules ||
      expectedThreads + expectedModules - report.rows.length !== s.unavailable_entries ||
      report.truncated !== (s.threads_reported > 128 || s.modules_reported > 256 || s.unavailable_entries > 0)) invalid();
  return report;
}

function ownedValidateAnalysis(report) {
  if (report?.schema === "tft.lab.lldb-session.v1") return ownedValidateLiveAnalysis(report);
  const cell = (value) => value === null || (typeof value === "string" && value.length <= 512) ||
    Number.isSafeInteger(value);
  if (!report || report.schema !== "tft.lab.offline-analysis.v1" || report.scope !== "offline_metadata" ||
      report.raw_capture !== false || !["elf", "lldb", "perfetto"].includes(report.kind) ||
      typeof report.tool_version !== "string" || report.tool_version.length > 512 ||
      typeof report.truncated !== "boolean" || !/^[a-f0-9]{64}$/.test(report.source?.sha256 ?? "") ||
      !Number.isSafeInteger(report.source?.size_bytes) || report.source.size_bytes < 1 ||
      report.source.size_bytes > 512 * 1024 ** 2 || !Array.isArray(report.columns) ||
      report.columns.length < 1 || report.columns.length > 12 ||
      !report.columns.every((name) => typeof name === "string" && name.length > 0 && name.length <= 64) ||
      !Array.isArray(report.rows) || report.rows.length > 1000 ||
      !report.rows.every((row) => Array.isArray(row) && row.length === report.columns.length && row.every(cell))) {
    throw new Error("Báo cáo offline không đúng schema hoặc vượt giới hạn.");
  }
  if (report.kind === "perfetto") {
    const integer = (value) => typeof value === "string" && /^[0-9]{1,20}$/.test(value);
    if (report.columns.join("|") !==
        "ts_ns|upid|pid|process_name|anon_rss_bytes|file_rss_bytes|shmem_rss_bytes|swap_bytes" ||
        !report.rows.every(([ts, upid, pid, name, ...counters]) =>
          [ts, upid, pid].every(integer) && typeof name === "string" &&
          counters.every((value) => value === null || integer(value)))) {
      throw new Error("Các counter Perfetto không đúng schema.");
    }
  }
  return report;
}

function ownedShowProfileTimeline(report) {
  const panel = ownedElement("profile-timeline");
  const select = ownedElement("profile-upid");
  panel.hidden = report?.kind !== "perfetto" || !report.rows.length;
  select.onchange = null;
  select.replaceChildren();
  if (panel.hidden) return;

  const processes = new Map();
  for (const [ts, upid, pid, name, anon, file, shared, swap] of report.rows) {
    if (!processes.has(upid)) {
      processes.set(upid, []);
      select.add(new Option(name + " · PID " + pid + " · UPID " + upid, upid));
    }
    const rssParts = [anon, file, shared];
    const rss = rssParts.some((value) => value === null) ? null :
      rssParts.reduce((total, value) => total + Number(value), 0);
    processes.get(upid).push({ts: BigInt(ts), rss, swap: swap === null ? null : Number(swap)});
  }

  const canvas = ownedElement("profile-chart");
  const ctx = canvas.getContext("2d");
  const mib = (value) => ownedNumber.format(Math.round(value / 1048576 * 10) / 10);
  const render = () => {
    const samples = processes.get(select.value).sort((left, right) => left.ts < right.ts ? -1 : Number(left.ts > right.ts));
    const elapsed = Number(samples.at(-1).ts - samples[0].ts) / 1e9;
    const series = [
      {name: "RSS", key: "rss", color: "#72e2bf", dash: []},
      {name: "Swap", key: "swap", color: "#ffbd70", dash: [7, 4]},
    ];
    const peaks = series.map(({key}) => {
      const values = samples.map((sample) => sample[key]).filter((value) => value !== null);
      return values.length ? Math.max(...values) : null;
    });
    const ceiling = Math.max(1, ...peaks);
    const stats = series.map(({name}, index) => name + " tối đa " +
      (peaks[index] === null ? "chưa biết" : mib(peaks[index]) + " MiB"));
    ownedElement("profile-statistics").textContent =
      [samples.length + " mẫu", ...stats].join(" · ");
    if (!ctx) return;
    const left = 100, right = 780, top = 40, bottom = 180;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = "#d9e3f5";
    ctx.strokeStyle = "#60708a";
    ctx.font = "15px system-ui";
    ctx.beginPath();
    ctx.moveTo(left, top);
    ctx.lineTo(left, bottom);
    ctx.lineTo(right, bottom);
    ctx.stroke();
    ctx.fillText(mib(ceiling) + " MiB", 4, top + 5);
    ctx.fillText("0", 78, bottom + 5);
    ctx.fillText("0 s", left, 204);
    ctx.textAlign = "right";
    ctx.fillText(elapsed.toFixed(2) + " s", right, 204);
    ctx.textAlign = "left";
    for (const [index, {name, key, color, dash}] of series.entries()) {
      ctx.fillStyle = ctx.strokeStyle = color;
      const legend = left + index * 100;
      ctx.setLineDash(dash);
      ctx.beginPath();
      ctx.moveTo(legend, 18);
      ctx.lineTo(legend + 22, 18);
      ctx.stroke();
      ctx.fillText(name, legend + 27, 23);
      ctx.beginPath();
      let connected = false;
      for (const sample of samples) {
        if (sample[key] === null) {
          connected = false;
          continue;
        }
        const seconds = Number(sample.ts - samples[0].ts) / 1e9;
        const x = left + seconds / (elapsed || 1) * (right - left);
        const y = bottom - sample[key] / ceiling * (bottom - top);
        if (connected) ctx.lineTo(x, y);
        ctx.fillRect(x - 1, y - 1, 3, 3);
        ctx.moveTo(x, y);
        connected = true;
      }
      ctx.stroke();
      ctx.setLineDash([]);
    }
  };
  select.onchange = render;
  render();
}

function ownedShowAnalysis(input) {
  const report = ownedValidateAnalysis(input);
  const status = ownedElement("analysis-status");
  const head = ownedElement("analysis-head");
  const body = ownedElement("analysis-rows");
  head.replaceChildren();
  body.replaceChildren();
  const row = (values, tag) => {
    const tr = document.createElement("tr");
    for (const value of values) {
      const td = document.createElement(tag);
      td.textContent = value == null ? "Chưa biết" : String(value);
      tr.append(td);
    }
    return tr;
  };
  head.append(row(report.columns, "th"));
  body.append(...report.rows.map((values) => row(values, "td")));
  ownedShowProfileTimeline(report);
  const traceHealth = {
    no_loss_reported: "Không có tín hiệu mất trace trong các counter hiện diện",
    loss_or_error: "Có tín hiệu mất dữ liệu hoặc lỗi trace",
    unknown: "Chưa xác định mất trace",
  };
  status.textContent = report.kind + " · " + report.tool_version + " · " + report.rows.length + " dòng" +
    (report.truncated ? " · Đã giới hạn đầu ra" : "") +
    (report.rows.length ? "" : " · Không có mẫu phù hợp") +
    (report.kind === "perfetto" ? " · " +
      (traceHealth[report.trace_health?.status] ?? traceHealth.unknown) : "") +
    (report.kind === "lldb_live" ?
      " · Phiên LLDB đã dừng: PID " + report.session.pid + " · stop ID " + report.session.stop_id +
      " · Package do người vận hành khai báo: " + report.session.package_declared_by_operator +
      " · " + report.session.exported_at +
      " · Báo cáo nhập từ debugger; Lab chưa xác minh độc lập phiên hoặc quyền sở hữu package. Không phải raw capture." :
      " · SHA-256 nguồn trong báo cáo: " + report.source.sha256 +
      ". Chưa đối chiếu lại file nguồn. Không phải raw capture.");
}

ownedElement("analysis-file").addEventListener("change", async (event) => {
  const input = event.currentTarget;
  const file = input.files[0];
  const status = ownedElement("analysis-status");
  ownedElement("analysis-head").replaceChildren();
  ownedElement("analysis-rows").replaceChildren();
  ownedShowProfileTimeline(null);
  status.textContent = "";
  if (!file) return;
  try {
    if (file.size > 1024 ** 2) throw new Error("Báo cáo vượt 1 MiB.");
    const report = JSON.parse(await file.text());
    if (input.files[0] === file) ownedShowAnalysis(report);
  } catch (error) {
    if (input.files[0] === file) status.textContent = error.message;
  }
});
