"use strict";

const ownedElement = (id) => document.getElementById(`owned-${id}`);
const ownedForm = ownedElement("form");
const ownedMode = ownedForm.elements.namedItem("mode");
const ownedDevice = ownedForm.elements.namedItem("device_id");
const ownedTarget = ownedForm.elements.namedItem("target");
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
  permission_denied: "Quyền truy cập bị từ chối",
};
const ownedNumber = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 1 });
let ownedJob;
let ownedPending = false;
let ownedPoll;
let ownedArchive;
let ownedPath;
let ownedHex;
let ownedMetricsId;
let ownedDiffPath;
let ownedScanning = false;

async function ownedRequest(path, payload) {
  const options = payload === undefined ? undefined : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
  };
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "Không tìm thấy phiên.");
  return data;
}

function ownedControls() {
  const active = ownedActive.has(ownedJob?.state);
  ownedDevice.disabled = active || ownedScanning || ownedDevice.options.length === 0;
  ownedTarget.disabled = active || ownedScanning || ownedTarget.options.length === 0;
  ownedElement("start").disabled = ownedPending || active || ownedDevice.disabled || ownedTarget.disabled;
  ownedElement("stop").disabled = ownedPending || !active;
  ownedElement("rescan").disabled = ownedScanning;
  ownedElement("stop").textContent = ownedJob?.configuration.mode === "continuous" ? "Dừng phiên" : "Hủy chụp";
}

async function ownedScan() {
  ownedScanning = true;
  ownedControls();
  const feedback = ownedElement("error");
  try {
    const { devices, targets } = await ownedRequest("/api/owned/devices");
    const previous = ownedDevice.value;
    ownedDevice.replaceChildren(...devices.map((row) =>
      new Option(`${row.label} (${row.model}) · USB ${row.id}`, row.id)));
    if (devices.some((row) => String(row.id) === previous)) ownedDevice.value = previous;
    ownedTarget.replaceChildren(...targets.map((row) => new Option(row.label, row.id)));
    feedback.textContent = devices.length ? "" : "Chưa thấy thiết bị Android phù hợp qua USB.";
  } catch (error) {
    ownedDevice.replaceChildren();
    feedback.textContent = error.message;
  } finally {
    ownedScanning = false;
    ownedControls();
  }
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
    if (row.preview) {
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
    ownedElement("integrity").textContent = `${summary} · ${archive.verified ? "SHA-256 khớp" : "SHA-256 không khớp"}`;
    if (report?.storage_mode === "delta") {
      ownedElement("integrity").textContent += ` · Delta: ${ownedNumber.format(report.archive_bytes)} / ${ownedNumber.format(report.full_archive_bytes)} byte`;
    }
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
  if (job?.id !== ownedJob?.id) {
    ownedPath = undefined;
    ownedArchive = undefined;
    ownedClearDiff();
  }
  ownedJob = job;
  ownedControls();
  if (!job) return;
  const active = ownedActive.has(job.state);
  const reason = job.reason && !["session_deadline", "completed", "cancelled"].includes(job.reason) ?
    ` · ${ownedStates[job.reason] || job.reason}` : "";
  const status = ownedStates[job.state] + reason;
  if (ownedElement("status").textContent !== status) ownedElement("status").textContent = status;
  const progress = ownedElement("progress");
  const duration = job.configuration.duration_seconds || job.configuration.max_capture_seconds;
  progress.hidden = !active || job.remaining_seconds === null;
  progress.max = duration;
  progress.value = Math.min(duration, job.elapsed_seconds);
  const last = job.snapshots.at(-1);
  const clock = `${ownedNumber.format(job.elapsed_seconds)} giây · ${job.snapshots.length} snapshot · ${job.skipped.length} nhịp bỏ qua`;
  ownedElement("clock").textContent = active && job.remaining_seconds !== null ?
    `${clock} · còn ${ownedNumber.format(job.remaining_seconds)} giây` : clock;
  if (job.storage) ownedElement("clock").textContent += ` · Lịch sử: ${ownedNumber.format(job.storage.history_archive_bytes / 1048576)} MiB`;
  const live = ownedElement("live");
  live.hidden = job.state !== "CAPTURING" || !job.progress;
  if (!live.hidden) ownedCounters(live, job.progress, job.progress.bytes_per_second, true);
  ownedElement("results").hidden = !last;
  if (!last) return;
  const select = ownedElement("snapshot");
  if (select.options.length !== job.snapshots.length || select.options[0]?.value !== job.snapshots[0].id) {
    const previous = select.value;
    select.replaceChildren(...job.snapshots.map((row) =>
      new Option(`Lần ${row.sequence} · ${row.status === "complete" ? "Đầy đủ" : "Chưa đầy đủ"}`, row.id)));
    select.value = job.snapshots.some((row) => row.id === previous) ? previous : last.id;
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

function ownedDiffOptions(snapshots) {
  ownedElement("diff").hidden = snapshots.length < 2;
  if (snapshots.length < 2) return;
  for (const [side, index] of [["left", 0], ["right", snapshots.length - 1]]) {
    const select = ownedElement(`diff-${side}`);
    if (select.options.length === snapshots.length && select.options[0]?.value === snapshots[0].id) continue;
    const previous = select.value;
    select.replaceChildren(...snapshots.map((row) => new Option(`Lần ${row.sequence}`, row.id)));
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
    status.textContent = `${n(totals.changed_bytes)}/${n(totals.compared_bytes)} byte thay đổi · ${n(totals.unknown_bytes)} byte chưa đối chiếu · ${unpaired.left}/${unpaired.right} ánh xạ chưa ghép`;
    if (!diff.inventory_complete) status.textContent += " · danh sách vùng chưa đầy đủ";
    ownedDiffRows("diff-buffers", diff.buffers.map((row) =>
      [row.buffer, row.left_start || "—", row.right_start || "—", n(row.changed_bytes), n(row.unknown_bytes)]));
    const labels = { added: "Mới", removed: "Đã mất", changed: "Đổi thuộc tính" };
    const mapSummary = (row) => row ? `${row.start}–${row.end} · ${row.permissions} · ${n(row.size)} B` : "—";
    ownedDiffRows("diff-mappings", diff.mapping_changes.map((row) =>
      [labels[row.status], (row.left || row.right).pathname || "Ẩn danh", mapSummary(row.left), mapSummary(row.right)]));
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
  ownedCounters(ownedElement("metrics"), report.stats, report.bytes_per_second, false);
}

function ownedCounters(element, bytes, speed, live) {
  const values = [
    ["Vùng đã kiểm kê", bytes.total_mappings], ["Có cờ đọc", bytes.readable_mappings],
    ["Không có cờ đọc", bytes.total_mappings - bytes.readable_mappings],
    ["Đọc trọn / một phần", `${bytes.captured_mappings} / ${bytes.partial_mappings}`],
    ["Bị từ chối quyền", bytes.status_counts.permission_denied || 0],
    ["Dữ liệu đã đọc (B)", bytes.captured_bytes],
    [live ? "Còn lại (B)" : "Thiếu (B)", bytes.eligible_missing_bytes],
    [live ? "Vùng còn lại" : "Vùng chưa đọc trọn", bytes.eligible_mappings - bytes.captured_mappings],
    ["Độ phủ vùng được phép", bytes.coverage === null ? "—" : `${ownedNumber.format(100 * bytes.coverage)}%`],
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

async function ownedRefresh() {
  try {
    const { job } = await ownedRequest("/api/owned");
    ownedRender(job);
    if (ownedDevice.options.length) ownedElement("error").textContent = "";
  } catch (error) {
    ownedElement("error").textContent = error.message;
  } finally {
    if (ownedActive.has(ownedJob?.state)) ownedPoll = setTimeout(ownedRefresh, 150);
  }
}

ownedMode.addEventListener("change", () => {
  const repeating = ownedMode.value === "continuous";
  for (const group of ownedForm.querySelectorAll(".owned-repeat")) {
    group.hidden = !repeating;
    group.querySelector("input").disabled = !repeating;
  }
  ownedElement("start").textContent = repeating ? "Bắt đầu phiên" : "Bắt đầu chụp";
});
ownedForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const config = Object.fromEntries(new FormData(ownedForm));
  ownedPending = true;
  clearTimeout(ownedPoll);
  ownedControls();
  ownedElement("error").textContent = "";
  ownedElement("status").textContent = "Đang gửi yêu cầu chụp";
  try {
    for (const key of Object.keys(config)) if (!["mode", "target", "storage_mode"].includes(key)) config[key] = Number(config[key]);
    ownedRender((await ownedRequest("/api/owned", config)).job);
    void ownedRefresh();
  } catch (error) {
    ownedElement("error").textContent = error.message;
    ownedElement("status").textContent = ownedJob ? ownedStates[ownedJob.state] : "";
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
ownedElement("rescan").addEventListener("click", ownedScan);
ownedElement("snapshot").addEventListener("change", ownedInspect);
ownedElement("diff-form").addEventListener("submit", ownedCompare);
ownedElement("diff-left").addEventListener("change", ownedClearDiff);
ownedElement("diff-right").addEventListener("change", ownedClearDiff);
ownedElement("hex-prev").addEventListener("click", () => void ownedHexPage(ownedHex.address, ownedHex.offset - 256));
ownedElement("hex-next").addEventListener("click", () => void ownedHexPage(ownedHex.address, ownedHex.offset + 256));
for (const id of ["search", "permissions", "result", "range"]) ownedElement(id).addEventListener("input", ownedFilter);
void ownedRefresh().finally(ownedControls);
void ownedScan();
