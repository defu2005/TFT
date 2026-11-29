const get = id => document.getElementById(id);
const number = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 2 });
let catalog = [];
let activeReport;
let busy = false;
let activeProcessReport;
let reportRegionPage = 0;
let reportSegmentPage = 0;
const REPORT_PAGE_SIZE = 100;

function element(tag, text, parent) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  parent?.append(node);
  return node;
}

async function api(url, options) {
  const response = await fetch(url, options);
  const data = await response.json();
  if (!response.ok) {
    const error = new Error(data.error || "Không thực hiện được yêu cầu.");
    error.status = response.status;
    throw error;
  }
  return data;
}

function feedback(text, error = false) {
  get("feedback").textContent = text;
  get("feedback").classList.toggle("error", error);
}

function setBusy(value) {
  busy = value || (typeof fullCaptureBlocked === "function" && fullCaptureBlocked());
  updateForm();
  get("run-permission-probe").disabled = busy;
  get("connect-phone").disabled = busy;
  document.dispatchEvent(new Event("lab-busy-change"));
}

function selection() {
  const id = get("capture").querySelector("[name=region]:checked")?.value;
  if (id === "custom") return { region: id, offset: get("offset").valueAsNumber, length: get("length").valueAsNumber };
  const region = catalog.find(row => row.id === id);
  return region && { region: id, offset: region.offset, length: region.length };
}

function updateForm() {
  const selected = selection();
  const capacity = catalog.find(row => row.id === "full")?.length;
  const count = get("count").valueAsNumber;
  const custom = selected?.region === "custom";
  get("custom").hidden = !custom;
  get("offset").required = custom;
  get("length").required = custom;
  if (capacity) {
    get("offset").max = capacity - 1;
    get("length").max = capacity - (selected?.offset || 0);
  }
  const size = selected?.length * count;
  get("estimate").textContent = !selected ? "" : Number.isFinite(size) ? `Dự kiến ${number.format(size)} byte · Ghi tuần tự` : "Nhập vùng và số mẫu.";
  get("start").disabled = !selected || busy;
  get("refresh").disabled = busy;
}

async function refreshDevice() {
  if (busy) return;
  setBusy(true);
  document.dispatchEvent(new Event("lab-device-refresh"));
  try {
    const { device, regions } = await api("/api/device");
    get("device").textContent = device === "ares" ? "K40 Gaming · USB sẵn sàng" : `${device} · USB sẵn sàng`;
    get("device").classList.remove("error");
    const previous = selection()?.region;
    catalog = regions;
    const list = get("region-list");
    list.replaceChildren();
    for (const row of [...catalog, { id: "custom", label: "Vùng tùy chỉnh" }]) {
      const label = element("label", null, list);
      label.className = "region";
      const input = element("input", null, label);
      Object.assign(input, { type: "radio", name: "region", value: row.id, checked: row.id === (previous || "full") });
      element("span", row.label, label);
      if (row.length) element("small", `Offset ${number.format(row.offset)} · ${number.format(row.length)} byte`, label);
    }
  } catch (error) {
    catalog = [];
    get("region-list").replaceChildren();
    get("device").textContent = error.message || "USB chưa sẵn sàng";
    get("device").classList.add("error");
  } finally {
    setBusy(false);
  }
}

function renderSamples() {
  const body = get("sample-list");
  body.replaceChildren();
  for (const sample of activeReport.samples) {
    if (get("errors-only").checked && sample.match) continue;
    const row = element("tr", null, body);
    element("td", String(sample.index + 1), row);
    element("td", number.format(sample.bytes), row);
    const status = element("td", sample.match ? "Khớp" : "Lỗi", row);
    status.classList.toggle("error", !sample.match);
    status.title = `SHA-256: ${sample.sha256}\nKỳ vọng: ${sample.expected_sha256}`;
    element("td", sample.preview || "—", row);
  }
  if (!body.children.length) element("td", "Không có mẫu lỗi.", element("tr", null, body)).colSpan = 4;
}

function showReport(report) {
  activeReport = report;
  get("empty").hidden = true;
  get("details").hidden = false;
  get("exports").hidden = false;
  get("json").href = `/api/runs/${report.id}`;
  get("binary").href = `/api/runs/${report.id}/snapshot`;
  get("device-hash").textContent = report.device_sha256;
  get("local-hash").textContent = report.sha256;
  const metrics = get("metrics");
  metrics.replaceChildren();
  for (const [label, value] of [
    ["Mẫu khớp", `${report.verified}/${report.count}`],
    ["Mẫu thiếu / lỗi", `${report.missing} / ${report.failed}`],
    ["Tạo và ghi trên máy", `${number.format(report.write_ms)} ms`],
    ["Tải qua ADB", `${number.format(report.pull_ms)} ms`],
    ["SHA-256 toàn tệp", report.verified_file ? "Khớp" : "Lỗi"],
    ["Vùng byte", `${report.offset} + ${report.length}`],
  ]) {
    const card = element("div", null, metrics);
    card.className = "metric";
    element("small", label, card);
    element("strong", value, card);
  }
  get("errors-only").checked = false;
  renderSamples();
}

const permissionNames = { rw: "Đọc/ghi", ro: "Chỉ đọc", none: "Không truy cập" };

function permissionStatus(text, error = false) {
  get("permission-status").textContent = text;
  get("permission-status").classList.toggle("error", error);
}

function permissionIdentity(report) {
  if (report.uid === 0) return "root (UID 0)";
  if (report.uid === 2000) return "shell (UID 2000)";
  return report.uid == null ? "UID chưa lưu" : `UID ${report.uid}`;
}

function showPermissionReport(report) {
  get("permission-results").hidden = false;
  const metrics = get("permission-metrics");
  metrics.replaceChildren();
  for (const [label, value] of [
    ["Quyền tiến trình", permissionIdentity(report)],
    ["Đã đọc", `${number.format(report.bytes)} / ${number.format(report.requested_bytes)} B`],
    ["Thiếu", `${number.format(report.missing_bytes)} B`],
    ["Vùng thiếu", `${report.missing} / ${report.count}`],
    ["SHA-256 của snapshot", report.verified_file ? "Khớp" : "Lỗi"],
  ]) {
    const card = element("div", null, metrics);
    card.className = "metric";
    element("small", label, card);
    element("strong", value, card);
  }
  const rows = get("permission-rows");
  rows.replaceChildren();
  for (const sample of report.samples) {
    const row = element("tr", null, rows);
    for (const value of [permissionNames[sample.region], sample.permissions, sample.expected_bytes, sample.bytes, sample.missing_bytes]) {
      element("td", typeof value === "number" ? number.format(value) : value, row);
    }
    const results = { complete: "Đủ", partial: "Thiếu một phần", missing: "Bị thiếu" };
    const error = sample.error === "none" ? "" : ` · ${sample.error}`;
    const status = element("td", results[sample.status] + error, row);
    status.classList.toggle("error", !sample.match);
  }
  get("permission-json").href = `/api/runs/${report.id}`;
  get("permission-binary").href = `/api/runs/${report.id}/snapshot`;
  const verified = report.verified_file && report.failed === 0;
  permissionStatus(verified ? "Dữ liệu đọc được và vùng bị thiếu đều khớp kết quả dự kiến." : "Kết quả khác so với dự kiến.", !verified);
}

function metricValue(value, suffix = "") {
  return typeof value === "number" && Number.isFinite(value) ? `${number.format(value)}${suffix}` : "—";
}

function processErrorLabel(code) {
  if (!code || code === "none") return "—";
  const labels = {
    PROCESS_CHANGED: "Process đã đổi trong lúc chụp; hãy tải lại vùng nhớ",
    PROCESS_UNAVAILABLE: "Không còn truy cập được process để đối chiếu",
    MAPPING_CHANGED: "Vùng nhớ đã đổi hoặc không còn đối chiếu được; hãy tải lại bản đồ",
    TRANSFER_MISMATCH: "Tệp trên laptop không khớp tệp trên điện thoại",
    IDENTITY_MISMATCH: "Process không còn khớp lần đã chọn; hãy tải lại vùng nhớ",
    IDENTITY_CHANGED: "Danh tính process đã đổi trong lúc chụp",
    IDENTITY_UNAVAILABLE: "Không xác nhận được danh tính process",
    EPERM: "Bị từ chối quyền đọc", EACCES: "Bị từ chối quyền đọc",
    ESRCH: "Process đã thoát hoặc không còn tồn tại",
    EFAULT: "Địa chỉ không đọc được", EINVAL: "Tham số đọc không hợp lệ",
    ENOSYS: "Thiết bị không hỗ trợ cách đọc này", ENOMEM: "Thiếu bộ nhớ",
    EIO: "Lỗi đọc hoặc ghi dữ liệu", EINTR: "Lượt đọc bị gián đoạn",
    READ_ERROR: "Lỗi đọc bộ nhớ", WRITE_ERROR: "Không ghi được đầy đủ snapshot",
    SHORT_READ: "Chỉ đọc được một phần", TIME_LIMIT: "Đã hết thời gian chụp",
    CANCELLED: "Đã dừng theo yêu cầu", NO_READ_PERMISSION: "Vùng không có quyền đọc",
    NO_READABLE_REGIONS: "Không có vùng có quyền đọc", DISK_FULL: "Không đủ dung lượng để lưu",
    ENOSPC: "Không đủ dung lượng để lưu", TRANSFER_ERROR: "Không tải được dữ liệu từ điện thoại",
  };
  return labels[code] ? `${labels[code]} (${code})` : String(code);
}

function processStatusLabel(report) {
  const errors = [report.error, report.capture_error, ...(Array.isArray(report.segments) ? report.segments : []).map(segment => segment.error)];
  if (report.status === "cancelled") return "Đã dừng · lưu phần đã đọc";
  if (report.kind !== "process_full" && (report.identity_verified === false || report.mapping_verified === false || report.verified_file === false)) return "Snapshot không hợp lệ";
  const denied = errors.some(error => /EACCES|EPERM|permission denied|access denied/i.test(String(error || "")));
  if (report.status === "partial") return denied ? "Thiếu một phần · có đoạn bị từ chối" : "Thiếu một phần";
  if (report.status === "complete") return "Đã đọc đủ";
  if (report.status === "denied" || denied) return "Bị từ chối quyền đọc";
  if (report.status === "failed") return "Lượt chụp thất bại";
  return "Chưa có trạng thái";
}

function regionIsReadable(region) {
  return typeof region.readable === "boolean" ? region.readable : String(region.permissions || "").includes("r");
}

function processRegionCounts(report) {
  const regions = Array.isArray(report.regions) ? report.regions : [];
  return {
    total: report.total_regions ?? regions.length,
    readable: report.readable_regions ?? regions.filter(regionIsReadable).length,
    excluded: report.excluded_regions ?? regions.filter(region => !regionIsReadable(region) || region.status === "excluded").length,
    withData: regions.filter(region => region.captured_bytes > 0).length,
    complete: regions.filter(region => region.status === "complete").length,
    incomplete: regions.filter(region => regionIsReadable(region) && (region.missing_bytes > 0 || ["partial", "failed", "cancelled", "skipped"].includes(region.status))).length,
  };
}

function renderProcessRegions() {
  const regions = Array.isArray(activeProcessReport?.regions) ? activeProcessReport.regions : [];
  const pages = Math.max(1, Math.ceil(regions.length / REPORT_PAGE_SIZE));
  reportRegionPage = Math.max(0, Math.min(reportRegionPage, pages - 1));
  get("report-regions-page").textContent = `Trang ${reportRegionPage + 1}/${pages} · ${number.format(regions.length)} vùng`;
  get("report-regions-prev").disabled = reportRegionPage === 0;
  get("report-regions-next").disabled = reportRegionPage + 1 >= pages;
  const rows = get("process-region-rows");
  rows.replaceChildren();
  const labels = { complete: "Đủ", partial: "Thiếu một phần", failed: "Lỗi", cancelled: "Đã dừng", excluded: "Bỏ qua · không có quyền đọc", skipped: "Chưa chụp", pending: "Chưa chụp" };
  for (const region of regions.slice(reportRegionPage * REPORT_PAGE_SIZE, (reportRegionPage + 1) * REPORT_PAGE_SIZE)) {
    const row = element("tr", null, rows);
    element("td", `${region.start || "—"} – ${region.end || "—"}`, row).className = "address";
    element("td", region.permissions || "—", row);
    element("td", region.pathname || region.kind || "Ẩn danh", row);
    element("td", metricValue(region.requested_bytes ?? (regionIsReadable(region) ? region.bytes : 0)), row);
    element("td", metricValue(region.captured_bytes), row);
    const label = labels[region.status] || "Chưa có kết quả";
    const error = processErrorLabel(region.error);
    element("td", error === "—" ? label : `${label} · ${error}`, row).classList.toggle("error", regionIsReadable(region) && region.status !== "complete");
  }
  if (!rows.children.length) element("td", "Báo cáo không có danh sách vùng nhớ.", element("tr", null, rows)).colSpan = 6;
}

function renderProcessSegments() {
  const segments = Array.isArray(activeProcessReport?.segments) ? activeProcessReport.segments : [];
  const pages = Math.max(1, Math.ceil(segments.length / REPORT_PAGE_SIZE));
  reportSegmentPage = Math.max(0, Math.min(reportSegmentPage, pages - 1));
  get("report-segments-page").textContent = `Trang ${reportSegmentPage + 1}/${pages} · ${number.format(segments.length)} đoạn`;
  get("report-segments-prev").disabled = reportSegmentPage === 0;
  get("report-segments-next").disabled = reportSegmentPage + 1 >= pages;
  const rows = get("process-segments");
  rows.replaceChildren();
  for (const segment of segments.slice(reportSegmentPage * REPORT_PAGE_SIZE, (reportSegmentPage + 1) * REPORT_PAGE_SIZE)) {
    const row = element("tr", null, rows);
    element("td", segment.address || "—", row).className = "address";
    for (const value of [segment.requested_bytes, segment.bytes, segment.file_offset]) element("td", metricValue(value), row);
    const error = processErrorLabel(segment.error);
    element("td", error, row).classList.toggle("error", error !== "—");
  }
  if (!rows.children.length) element("td", "Báo cáo không có chi tiết từng đoạn.", element("tr", null, rows)).colSpan = 5;
}

function showProcessReport(report) {
  activeProcessReport = report;
  reportRegionPage = 0;
  reportSegmentPage = 0;
  const full = report.kind === "process_full";
  const counts = processRegionCounts(report);
  get("process-report").hidden = false;
  get("process-report-title").textContent = full ? "Snapshot toàn bộ process" : "Snapshot RAM của process";
  const identity = report.process || {};
  const mapping = report.mapping || {};
  get("process-report-source").textContent = `${identity.name || "Process chưa lưu tên"} · PID ${identity.pid ?? "—"} · ${report.time ? new Date(report.time).toLocaleString("vi-VN") : "Chưa lưu thời gian"}`;
  get("process-report-range").textContent = full
    ? `${number.format(counts.readable)} vùng có quyền đọc · Yêu cầu ${metricValue(report.requested_bytes, " byte")} · ${number.format(counts.excluded)} vùng bỏ qua`
    : `Địa chỉ bắt đầu ${report.address || mapping.start || "—"} · Yêu cầu ${metricValue(report.requested_bytes ?? report.length, " byte")} · Quyền ${mapping.permissions || "—"}`;
  get("process-report-note").textContent = full
    ? "Tệp snapshot.tftsnap chứa dữ liệu đã đọc và bản đồ phần bị thiếu. Vùng không có quyền đọc được tính riêng. Bộ nhớ có thể thay đổi trong lúc chụp."
    : "Bộ nhớ có thể thay đổi trong lúc chụp.";
  const status = get("process-report-status");
  status.textContent = processStatusLabel(report);
  status.classList.toggle("error", report.status === "partial" || report.status === "failed" || report.status === "denied" || report.identity_verified === false || report.mapping_verified === false || report.verified_file === false);
  const problems = get("process-report-errors");
  problems.replaceChildren();
  const errors = [...new Set([report.error, report.capture_error].filter(error => error && error !== "none"))];
  for (const error of errors) element("li", processErrorLabel(error), problems);
  if (report.identity_verified === false && !errors.some(error => /IDENTITY|PROCESS/.test(error))) element("li", "Không xác nhận được danh tính process trong suốt lượt chụp.", problems);
  if (report.mapping_verified === false && !errors.includes("MAPPING_CHANGED")) element("li", "Không xác nhận được vùng nhớ vẫn khớp bản đồ đã chọn.", problems);
  if (report.verified_file === false && !errors.includes("TRANSFER_MISMATCH")) element("li", full ? "Có phần tải về không khớp; phần đó được ghi nhận là thiếu trong snapshot." : "Đối chiếu tệp truyền qua ADB không khớp.", problems);
  problems.hidden = !problems.children.length;
  const metrics = get("process-metrics");
  metrics.replaceChildren();
  const transfer = report.verified_file === true ? "Khớp" : report.verified_file === false ? "Không khớp" : "Chưa đối chiếu";
  const values = [
    ["Đã đọc / yêu cầu", `${metricValue(report.bytes)} / ${metricValue(report.requested_bytes ?? report.length)} B`],
    ["Số byte thiếu", metricValue(report.missing_bytes, " B")],
    ["Quyền lúc chụp", permissionIdentity(report)],
    [full ? "Đối chiếu dữ liệu tải về" : "Truyền tệp SHA-256", transfer],
    ["Chụp trên thiết bị", metricValue(report.run_ms, " ms")],
    ["Tải qua ADB", metricValue(report.pull_ms, " ms")],
  ];
  if (full) values.push(
    ["Tổng số vùng", number.format(counts.total)],
    ["Vùng đã có dữ liệu", number.format(counts.withData)],
    ["Vùng chụp đủ", number.format(counts.complete)],
    ["Vùng thiếu / lỗi", number.format(counts.incomplete)],
    ["Vùng bỏ qua", number.format(counts.excluded)],
    ["Byte ngoài phạm vi đọc", metricValue(report.excluded_bytes, " B")],
    ["Dung lượng tệp", metricValue(report.archive_bytes, " B")],
  );
  if (typeof report.identity_verified === "boolean") values.push(["Danh tính process", report.identity_verified ? "Đã xác nhận" : "Không xác nhận"]);
  if (typeof report.mapping_verified === "boolean") values.push(["Vùng nhớ đã chọn", report.mapping_verified ? "Đã đối chiếu" : "Không xác nhận"]);
  for (const [label, value] of values) {
    const card = element("div", null, metrics);
    card.className = "metric";
    element("small", label, card);
    element("strong", value, card);
  }
  get("process-checksum-title").textContent = full ? "SHA-256 nội dung và tệp snapshot" : "SHA-256 khi truyền tệp";
  get("process-checksum-note").textContent = full ? "Dấu kiểm tra nội dung RAM đã lưu và tệp tải về để đối chiếu khi phân tích sau." : "Đối chiếu tệp trên điện thoại và laptop.";
  get("process-device-hash-label").hidden = full;
  get("process-device-hash").hidden = full;
  get("process-device-hash").textContent = report.device_sha256 || "—";
  get("process-local-hash-label").textContent = full ? "Nội dung RAM đã lưu" : "Laptop";
  get("process-local-hash").textContent = (full ? report.memory_sha256 : report.sha256) || "—";
  get("process-archive-hash-label").hidden = !full;
  get("process-archive-hash").hidden = !full;
  get("process-archive-hash").textContent = report.archive_sha256 || "—";
  get("process-preview").textContent = report.preview || (report.bytes > 0 ? "Báo cáo chưa cung cấp phần xem trước." : "Không có byte để hiển thị.");
  get("process-regions-section").hidden = !full;
  get("process-regions-summary").textContent = `${number.format(counts.total)} vùng: ${number.format(counts.withData)} vùng có dữ liệu, ${number.format(counts.excluded)} vùng bỏ qua, ${number.format(counts.incomplete)} vùng thiếu hoặc lỗi.`;
  renderProcessRegions();
  renderProcessSegments();
  get("process-binary").textContent = full ? "Tải snapshot.tftsnap" : "Snapshot";
  get("process-binary").download = full ? "snapshot.tftsnap" : "process-snapshot.bin";
  get("process-binary").classList.toggle("download-primary", full);
  for (const [id, suffix] of [["process-json", ""], ["process-binary", "/snapshot"]]) {
    const link = get(id);
    link.hidden = !report.id;
    if (report.id) link.href = `/api/runs/${encodeURIComponent(report.id)}${suffix}`;
    else link.removeAttribute("href");
  }
}

get("run-permission-probe").addEventListener("click", async () => {
  if (busy) return;
  setBusy(true);
  permissionStatus("Đang chạy tiến trình mẫu trên K40…");
  try {
    const report = await api("/api/runs", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({kind: "permissions"}),
    });
    showPermissionReport(report);
    await loadHistory();
  } catch (error) {
    permissionStatus(error.message, true);
  } finally {
    setBusy(false);
  }
});

async function loadHistory() {
  const runs = await api("/api/runs");
  const list = get("history");
  list.replaceChildren();
  if (!runs.length) element("li", "Chưa có lần đo.", list);
  const latestPermission = runs.find(run => run.kind === "permissions");
  if (latestPermission && get("permission-results").hidden && !get("run-permission-probe").disabled) {
    showPermissionReport(await api(`/api/runs/${latestPermission.id}`));
  }
  for (const run of runs) {
    const summary = ["process", "process_full"].includes(run.kind)
      ? `${run.kind === "process_full" ? "Toàn bộ RAM process" : "RAM một vùng"} · ${run.process?.name || "Process"} · PID ${run.process?.pid ?? "—"} · ${metricValue(run.bytes)} / ${metricValue(run.requested_bytes ?? run.length)} byte · ${processStatusLabel(run)}`
      : run.kind === "permissions" ? `Quyền vùng nhớ · ${permissionIdentity(run)} · ${number.format(run.bytes)} / ${number.format(run.requested_bytes)} byte` : `Bộ đệm tổng hợp · Offset ${run.offset}, ${run.length} byte · ${run.verified}/${run.count} khớp`;
    const label = `${new Date(run.time).toLocaleString("vi-VN")} · ${summary}`;
    const button = element("button", label, element("li", null, list));
    button.type = "button";
    button.addEventListener("click", async () => {
      try {
        const report = await api(`/api/runs/${run.id}`);
        if (["process", "process_full"].includes(report.kind)) {
          showProcessReport(report);
          get("process-report-title").scrollIntoView({block: "nearest"});
        } else if (report.kind === "permissions") {
          showPermissionReport(report);
          get("permission-title").scrollIntoView({block: "nearest"});
        } else showReport(report);
      }
      catch (error) { feedback(error.message, true); }
    });
  }
}

get("capture").addEventListener("input", updateForm);
get("refresh").addEventListener("click", refreshDevice);
get("errors-only").addEventListener("change", renderSamples);
get("capture").addEventListener("submit", async event => {
  event.preventDefault();
  if (busy || !selection()) return;
  setBusy(true);
  feedback("Đang ghi trên Android và đối chiếu trên laptop…");
  try {
    const report = await api("/api/runs", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...selection(), count: get("count").valueAsNumber }),
    });
    showReport(report);
    const verified = report.verified_file && report.failed === 0;
    feedback(verified ? "Đã lưu và xác minh lần đo." : "Đã lưu lần đo có lỗi đối chiếu.", !verified);
    await loadHistory();
  } catch (error) {
    feedback(error.message, true);
  } finally {
    setBusy(false);
  }
});
// Device actions stay locked until processes.js has checked for a running job.
setBusy(true);
loadHistory().catch(error => feedback(error.message, true));

get("report-regions-prev").addEventListener("click", () => { reportRegionPage--; renderProcessRegions(); });
get("report-regions-next").addEventListener("click", () => { reportRegionPage++; renderProcessRegions(); });
get("report-segments-prev").addEventListener("click", () => { reportSegmentPage--; renderProcessSegments(); });
get("report-segments-next").addEventListener("click", () => { reportSegmentPage++; renderProcessSegments(); });

get("connect-phone").addEventListener("click", async () => {
  if (busy) return;
  const status = get("phone-status");
  setBusy(true);
  status.textContent = "Đang mở scrcpy trên laptop…";
  status.classList.remove("error");
  try {
    const result = await api("/api/phone/connect", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: "{}",
    });
    status.textContent = result.already_open
      ? `Cửa sổ ${result.title} đang mở trên laptop.`
      : `Đã mở ${result.title}. Dùng chuột và bàn phím trong cửa sổ đó.`;
  } catch (error) {
    status.textContent = error.message;
    status.classList.add("error");
  } finally {
    setBusy(false);
  }
});
