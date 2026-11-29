const TFT_PROCESS = "com.riotgames.league.teamfighttacticsvn";
const MAP_PAGE_SIZE = 100;
let runningProcesses = [];
let currentMaps;
let mapPage = 0;
let inspecting = false;

function mapStatus(text, error = false) {
  get("process-status").textContent = text;
  get("process-status").classList.toggle("error", error);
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
  get("load-maps").disabled = !matches.length || inspecting;
}

async function refreshProcesses() {
  get("refresh-processes").disabled = true;
  try {
    ({ processes: runningProcesses } = await api("/api/processes"));
    mapStatus(`${number.format(runningProcesses.length)} process đang chạy trên thiết bị USB.`);
  } catch (error) {
    runningProcesses = [];
    mapStatus(error.message, true);
  } finally {
    get("refresh-processes").disabled = inspecting;
    populateProcesses();
  }
}

function describeMapping(row) {
  const type = row.permissions.includes("s") ? "Chia sẻ" : "Riêng";
  const access = [
    ["r", "đọc"], ["w", "ghi"], ["x", "thực thi"],
  ].filter(([flag]) => row.permissions.includes(flag)).map(([, label]) => label).join(", ");
  get("mapping-detail").textContent =
    `Vùng #${row.index} · ${number.format(row.bytes)} byte · ${row.kind} · ${type} · ${access || "không có cờ truy cập"}`;
}

function renderMappings() {
  const flags = [["map-read", "r"], ["map-write", "w"], ["map-exec", "x"]]
    .filter(([id]) => get(id).checked).map(([, flag]) => flag);
  const rows = currentMaps.regions.filter(row => flags.every(flag => row.permissions.includes(flag)));
  const pages = Math.max(1, Math.ceil(rows.length / MAP_PAGE_SIZE));
  mapPage = Math.max(0, Math.min(pages - 1, mapPage));
  get("mapping-count").textContent = `${number.format(rows.length)} / ${number.format(currentMaps.regions.length)} vùng`;
  get("map-page").textContent = `Trang ${mapPage + 1}/${pages}`;
  get("map-prev").disabled = mapPage === 0;
  get("map-next").disabled = mapPage + 1 === pages;
  get("mapping-detail").textContent = "Chọn một vùng trong bảng để xem chi tiết.";
  const body = get("mapping-list");
  body.replaceChildren();
  for (const row of rows.slice(mapPage * MAP_PAGE_SIZE, (mapPage + 1) * MAP_PAGE_SIZE)) {
    const tr = element("tr", null, body);
    const button = element("button", `#${row.index}`, element("td", null, tr));
    button.type = "button";
    button.setAttribute("aria-pressed", "false");
    button.addEventListener("click", () => {
      body.querySelector('[aria-pressed="true"]')?.setAttribute("aria-pressed", "false");
      button.setAttribute("aria-pressed", "true");
      describeMapping(row);
    });
    element("td", row.permissions, tr);
    element("td", `${number.format(row.bytes)} B`, tr);
    element("td", row.kind, tr);
  }
  if (!rows.length) element("td", "Không có vùng khớp.", element("tr", null, body)).colSpan = 4;
}

get("process-search").addEventListener("input", populateProcesses);
get("refresh-processes").addEventListener("click", refreshProcesses);
for (const id of ["map-read", "map-write", "map-exec"]) {
  get(id).addEventListener("change", () => { mapPage = 0; renderMappings(); });
}
get("map-prev").addEventListener("click", () => { mapPage--; renderMappings(); });
get("map-next").addEventListener("click", () => { mapPage++; renderMappings(); });
get("inspect-process").addEventListener("submit", async event => {
  event.preventDefault();
  const target = runningProcesses.find(row => String(row.pid) === get("process-choice").value);
  if (!target || inspecting) return;
  inspecting = true;
  get("load-maps").disabled = true;
  get("refresh-processes").disabled = true;
  get("mapping-results").hidden = true;
  mapStatus("Đang lấy danh sách vùng. Nếu cần ADB root, scrcpy có thể ngắt kết nối.");
  try {
    currentMaps = await api("/api/process-maps", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(target),
    });
    mapPage = 0;
    get("mapping-results").hidden = false;
    mapStatus(`${currentMaps.name} · PID ${currentMaps.pid} · quyền ADB lúc đọc: ${currentMaps.access}`);
    renderMappings();
  } catch (error) {
    mapStatus(error.message, true);
  } finally {
    inspecting = false;
    get("refresh-processes").disabled = false;
    get("load-maps").disabled = !get("process-choice").value;
  }
});
refreshProcesses();
