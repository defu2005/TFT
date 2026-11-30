"use strict";

(() => {
  const el = (suffix) => document.getElementById("app-memory-" + suffix);
  const device = el("device");
  const search = el("search");
  const packages = el("package");
  const process = el("process");
  const fmt = new Intl.NumberFormat("vi-VN");
  let catalog = [];
  let report = null;
  let busy = false;
  const status = (message) => { el("status").textContent = message; };

  async function request(path, payload) {
    const response = await fetch(path, payload === undefined ? undefined : {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Không đo được bộ nhớ ứng dụng.");
    return data;
  }

  function controls() {
    el("rescan").disabled = busy;
    device.disabled = busy || !device.options.length;
    search.disabled = busy || !catalog.length;
    packages.disabled = busy || !packages.options.length;
    el("measure").disabled = busy || device.disabled || packages.disabled || !packages.value;
    el("export").disabled = busy || !report;
    process.disabled = busy || !report || !report.processes.length;
  }

  function clearReport() {
    report = null;
    el("results").hidden = true;
    el("rows").replaceChildren();
    process.replaceChildren();
  }

  function filterPackages() {
    const previous = packages.value;
    const term = search.value.trim().toLowerCase();
    const visible = catalog.filter((name) => name.toLowerCase().includes(term));
    packages.replaceChildren(new Option("Chọn ứng dụng", ""), ...visible.map((name) => new Option(name, name)));
    if (visible.includes(previous)) packages.value = previous;
    controls();
  }

  function renderRows() {
    if (!report) return;
    const rows = el("rows");
    rows.replaceChildren();
    for (const row of report.processes) {
      if (process.value && process.value !== String(row.pid)) continue;
      const tr = rows.insertRow();
      const metric = (value) => value === null ? "—" : fmt.format(value);
      for (const value of [row.name, row.pid, metric(row.pss_kb), metric(row.rss_kb),
        metric(row.swap_pss_kb), row.status === "measured" ? "Đã đo" : "Thiếu số liệu"]) {
        tr.insertCell().textContent = String(value);
      }
    }
  }

  async function loadPackages() {
    catalog = [];
    search.value = "";
    clearReport();
    filterPackages();
    if (!device.value) return;
    const result = await request("/api/app-memory/packages", {device_id: Number(device.value)});
    catalog = result.packages;
    filterPackages();
    status(fmt.format(catalog.length) + " package. Chọn ứng dụng để đo.");
  }

  async function action(fn) {
    if (busy) return;
    busy = true;
    controls();
    try { await fn(); }
    catch (error) { status(error.message); }
    finally { busy = false; controls(); }
  }

  el("rescan").addEventListener("click", () => void action(async () => {
    status("Đang dò thiết bị và danh sách app…");
    const previous = device.value;
    catalog = [];
    clearReport();
    device.replaceChildren();
    filterPackages();
    const {devices} = await request("/api/owned/devices");
    device.replaceChildren(...devices.map((row) => new Option(row.label + " · USB " + row.id, row.id)));
    if (devices.some((row) => String(row.id) === previous)) device.value = previous;
    if (!devices.length) { status("Chưa thấy thiết bị USB phù hợp."); return; }
    await loadPackages();
  }));
  device.addEventListener("change", () => void action(loadPackages));
  search.addEventListener("input", () => { clearReport(); filterPackages(); });
  packages.addEventListener("change", () => { clearReport(); controls(); });
  process.addEventListener("change", renderRows);
  el("form").addEventListener("submit", (event) => {
    event.preventDefault();
    if (!device.value || !packages.value) return;
    void action(async () => {
      clearReport();
      status("Đang đo PSS/RSS qua Android…");
      report = await request("/api/app-memory/profile", {
        device_id: Number(device.value), package: packages.value,
      });
      const sum = report.reported_pss_sum_kb === null ? "chưa có số đo" : fmt.format(report.reported_pss_sum_kb) + " KiB";
      el("summary").textContent = report.package + " · " + report.reported_process_count +
        " process được Android báo cáo · PSS " + sum + " (" + report.measured_pss_count +
        "/" + report.reported_process_count + " process có số đo)";
      process.replaceChildren(new Option("Tất cả process đã đo", ""), ...report.processes.map((row) =>
        new Option(row.name + " · PID " + row.pid, row.pid)));
      el("results").hidden = false;
      renderRows();
      status(report.processes.length ? "Đã nhận báo cáo thống kê RAM; không chứa byte RAM." : "Android không báo process đang chạy cho package này.");
    });
  });
  el("export").addEventListener("click", () => {
    if (!report) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], {type: "application/json"}));
    const link = document.createElement("a");
    link.href = url;
    link.download = "app-memory-" + report.package + ".json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  controls();
})();
