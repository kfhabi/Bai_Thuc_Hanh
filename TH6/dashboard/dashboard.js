const $ = (id) => document.getElementById(id);
const tokenInput = $("tokenInput");
tokenInput.value = sessionStorage.getItem("th6_token") || "";
tokenInput.addEventListener("input", () => sessionStorage.setItem("th6_token", tokenInput.value.trim()));

let lastHistory = [];
const localRejected = [];

function authHeaders(json = false) {
  const h = {};
  const t = tokenInput.value.trim();
  if (t) h["Authorization"] = `Bearer ${t}`;
  if (json) h["Content-Type"] = "application/json";
  return h;
}

const STATUS_META = {
  pending: ["b-pending", "Đang chờ ACK"],
  confirmed: ["b-confirmed", "Đã xác nhận"],
  expired: ["b-expired", "Quá hạn (chưa xác nhận)"],
  rejected: ["b-rejected", "Bị từ chối"],
};

function renderTelemetry(t) {
  const badge = $("dataBadge");
  if (!t || t.availability === "empty" || t.availability === "unavailable") {
    badge.className = "badge b-empty";
    badge.textContent = t?.availability === "unavailable" ? "Lỗi đọc DB" : "Chưa nhận dữ liệu";
    $("tempVal").textContent = "--";
    $("humVal").textContent = "--";
    $("fsmVal").textContent = "--";
    $("updatedAt").textContent = "Chưa có bản ghi nào trong SQLite.";
    return;
  }
  const stale = t.availability === "stale";
  badge.className = `badge ${stale ? "b-stale" : "b-fresh"}`;
  badge.textContent = stale ? `Dữ liệu đã cũ (${Math.round(t.age_ms / 1000)}s)` : `Dữ liệu mới (${Math.round(t.age_ms / 1000)}s)`;

  $("tempVal").textContent = t.temp !== null && t.temp !== undefined ? `${Number(t.temp).toFixed(1)} ${t.temp_unit || "°C"}` : "--";
  $("humVal").textContent = t.hum !== null && t.hum !== undefined ? `${Number(t.hum).toFixed(0)} ${t.hum_unit || "%"}` : "--";
  $("tempFlag").textContent = t.temp_valid ? "Hợp lệ" : `Không hợp lệ (${t.quality_reason || "null"})`;
  $("humFlag").textContent = t.hum_valid ? "Hợp lệ" : `Không hợp lệ (${t.quality_reason || "null"})`;
  $("fsmVal").textContent = t.state || "--";
  $("seqInfo").textContent = `seq: ${t.seq ?? "--"} · boot: ${(t.boot_id || "--").slice(0, 8)}`;
  $("updatedAt").textContent = `Cập nhật cuối: ${new Date(t.ts).toLocaleTimeString("vi-VN")} (cách đây ${Math.round(t.age_ms / 1000)}s)`;
}

function renderState(s) {
  const b = $("brokerBadge");
  b.className = `badge ${s.broker_ready ? "b-fresh" : "b-empty"}`;
  b.textContent = s.broker_ready ? "Broker: Sẵn sàng" : "Broker: Mất kết nối";

  if (s.automation) {
    $("autoBox").style.display = "block";
    if (document.activeElement !== $("modeSelect")) $("modeSelect").value = s.mode;
    if (s.thresholds && document.activeElement !== $("thStart") && document.activeElement !== $("thStop")) {
      $("thStart").value = s.thresholds.start_temp;
      $("thStop").value = s.thresholds.stop_temp;
    }
  }
}

function renderCommands(serverCmds) {
  const merged = [...localRejected, ...(serverCmds || [])]
    .sort((a, b) => (b.issued_at_ms || 0) - (a.issued_at_ms || 0))
    .slice(0, 15);
  if (!merged.length) return;

  const top = merged[0];
  const [cls, label] = STATUS_META[top.status] || ["b-empty", top.status];
  $("lastCmdState").innerHTML = `<span class="badge ${cls}">${label}</span>`;
  const lateNote = top.late_ack ? ` · Xác nhận muộn: ${top.late_ack.result}` : "";
  $("lastCmdDetail").textContent = `${top.cmd} (${(top.cmd_id || "no-id").slice(0, 8)}) — ${top.reason || "ok"}${lateNote}`;

  $("cmdBody").innerHTML = merged.map((c) => {
    const [bCls, bTxt] = STATUS_META[c.status] || ["b-empty", c.status];
    const time = c.issued_at_ms ? new Date(c.issued_at_ms).toLocaleTimeString("vi-VN") : "--";
    const extra = c.late_ack ? ` [Xác nhận muộn: ${c.late_ack.result} / ${c.late_ack.state || ""}]` : "";
    return `<tr>
      <td>${time}</td>
      <td>${c.cmd_id || "--"}</td>
      <td>${c.source || "api"}</td>
      <td>${c.cmd || "--"}</td>
      <td><span class="badge ${bCls}">${bTxt}</span></td>
      <td>${(c.reason || c.ack?.state || "--") + extra}</td>
    </tr>`;
  }).join("");
}

function drawChart(samples) {
  const cv = $("chart");
  const ctx = cv.getContext("2d");
  ctx.clearRect(0, 0, cv.width, cv.height);
  const valid = (samples || []).filter((s) => s.temp_valid && typeof s.temp === "number");
  if (valid.length < 2) {
    ctx.fillStyle = "#5c6f73";
    ctx.font = "13px sans-serif";
    ctx.fillText("Chưa đủ điểm hợp lệ trong khoảng thời gian này để vẽ đường xu hướng.", 24, 110);
    return;
  }
  const tMin = Math.min(...valid.map((s) => s.temp)) - 1;
  const tMax = Math.max(...valid.map((s) => s.temp)) + 1;
  const x0 = valid[0].ts, x1 = Math.max(valid[valid.length - 1].ts, x0 + 1);
  const pad = 32, w = cv.width - pad * 2, h = cv.height - pad * 2;

  ctx.strokeStyle = "#0b8457";
  ctx.lineWidth = 2;
  ctx.beginPath();
  valid.forEach((s, i) => {
    const x = pad + ((s.ts - x0) / (x1 - x0)) * w;
    const y = pad + h - ((s.temp - tMin) / (tMax - tMin)) * h;
    if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
  });
  ctx.stroke();
  ctx.fillStyle = "#17252a";
  ctx.font = "11px monospace";
  ctx.fillText(`${tMax.toFixed(1)}°C`, 4, pad + 4);
  ctx.fillText(`${tMin.toFixed(1)}°C`, 4, pad + h);
}

async function sendCmd(cmd) {
  const res = await fetch("/api/commands", {
    method: "POST",
    headers: authHeaders(true),
    body: JSON.stringify({ cmd }),
  });
  const data = await res.json().catch(() => ({}));
  if (res.status === 401 || res.status === 403) {
    localRejected.unshift({
      issued_at_ms: Date.now(), cmd_id: "(chặn tại API)", source: "manual",
      cmd, status: "rejected", reason: data.reason || `HTTP ${res.status}`,
    });
  }
  await refresh();
}

$("btnStart").onclick = () => sendCmd("START");
$("btnStop").onclick = () => sendCmd("STOP");
$("btnReset").onclick = () => sendCmd("RESET");
$("winSelect").onchange = () => refresh();

$("modeSelect").onchange = async () => {
  await fetch("/api/mode", { method: "POST", headers: authHeaders(true), body: JSON.stringify({ mode: $("modeSelect").value }) });
  await refresh();
};
$("btnSaveTh").onclick = async () => {
  await fetch("/api/thresholds", {
    method: "POST", headers: authHeaders(true),
    body: JSON.stringify({ start_temp: Number($("thStart").value), stop_temp: Number($("thStop").value) }),
  });
  await refresh();
};
$("btnCsv").onclick = () => {
  const header = "ts,iso_time,seq,temp,temp_valid,hum,hum_valid\n";
  const lines = lastHistory.map((r) => `${r.ts},${new Date(r.ts).toISOString()},${r.seq ?? ""},${r.temp ?? ""},${r.temp_valid},${r.hum ?? ""},${r.hum_valid}`);
  const blob = new Blob([header + lines.join("\n")], { type: "text/csv;charset=utf-8" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `th6-history-${$("winSelect").value}m.csv`;
  a.click();
};

async function refresh() {
  try {
    const h = authHeaders();
    const [telRes, stRes, cmdRes, hisRes] = await Promise.all([
      fetch("/api/telemetry", { headers: h }),
      fetch("/api/state", { headers: h }),
      fetch("/api/commands", { headers: h }),
      fetch(`/api/history?minutes=${$("winSelect").value}`, { headers: h }),
    ]);
    if (telRes.ok) renderTelemetry(await telRes.json());
    if (stRes.ok) renderState(await stRes.json());
    if (cmdRes.ok) renderCommands((await cmdRes.json()).commands);
    else renderCommands([]);
    if (hisRes.ok) {
      const his = await hisRes.json();
      lastHistory = his.samples || [];
      drawChart(lastHistory);
    }
  } catch (e) {
    $("brokerBadge").className = "badge b-empty";
    $("brokerBadge").textContent = "Mất kết nối API";
  }
}

refresh();
setInterval(refresh, 2000);
