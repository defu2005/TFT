const get = id => document.getElementById(id);
const number = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 2 });
let catalog = [];
let activeReport;
let busy = false;

function element(tag, text, parent) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  parent?.append(node);
  return node;
}

async function api(url, options) {
  const response = await fetch(url, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error);
  return data;
}

function feedback(text, error = false) {
  get("feedback").textContent = text;
  get("feedback").classList.toggle("error", error);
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
    updateForm();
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

get("run-permission-probe").addEventListener("click", async () => {
  const button = get("run-permission-probe");
  button.disabled = true;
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
    button.disabled = false;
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
    const summary = run.kind === "permissions" ? `Quyền vùng nhớ · ${permissionIdentity(run)} · ${number.format(run.bytes)} / ${number.format(run.requested_bytes)} byte` : `Offset ${run.offset}, ${run.length} byte · ${run.verified}/${run.count} khớp`;
    const label = `${new Date(run.time).toLocaleString("vi-VN")} · ${summary}`;
    const button = element("button", label, element("li", null, list));
    button.type = "button";
    button.addEventListener("click", async () => {
      try {
        const report = await api(`/api/runs/${run.id}`);
        if (report.kind === "permissions") {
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
  busy = true;
  updateForm();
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
    busy = false;
    updateForm();
  }
});
refreshDevice();
loadHistory().catch(error => feedback(error.message, true));

get("connect-phone").addEventListener("click", async () => {
  const button = get("connect-phone");
  const status = get("phone-status");
  button.disabled = true;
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
    button.disabled = false;
  }
});

const phoneActions = get("phone-actions");
phoneActions.addEventListener("click", async event => {
  const button = event.target.closest("button[data-action]");
  if (!button || phoneActions.getAttribute("aria-busy") === "true") return;
  const status = get("phone-status");
  const label = button.textContent;
  phoneActions.setAttribute("aria-busy", "true");
  status.classList.remove("error");
  status.textContent = `Đang gửi «${label}»…`;
  try {
    await api("/api/phone/action", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: button.dataset.action }),
    });
    status.textContent = `Đã gửi «${label}».`;
  } catch (error) {
    status.textContent = error.message;
    status.classList.add("error");
  } finally {
    phoneActions.removeAttribute("aria-busy");
  }
});
