const $ = (sel) => document.querySelector(sel);

const SKIN_CN = {
  bipo_feiyin: "碧珀绯影",
  xingjie_youxia: "星界游侠",
  maigu_qian: "埋骨钱",
  xiujie_baizai: "朽木白哉",
};

const state = {
  rooms: [],
  config: [],
  lastHitKey: null,
  captchaTimer: null,
  captchaRestarted: false,
  captchaStatus: "idle",
  audioCtx: null,
  chart: null,
  theme: localStorage.getItem("fei-theme") || "dark",
};

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

function skinCn(name) {
  return SKIN_CN[name] || name || "-";
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
  return data;
}

function toast(message, kind = "") {
  const el = $("#toast");
  el.textContent = message;
  el.className = `app-toast ${kind}`.trim();
  clearTimeout(toast._timer);
  toast._timer = setTimeout(() => el.classList.add("d-none"), 4200);
}

function beep() {
  try {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return;
    state.audioCtx = state.audioCtx || new Ctx();
    const ctx = state.audioCtx;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = "sine";
    osc.frequency.setValueAtTime(1568, ctx.currentTime);
    osc.frequency.setValueAtTime(1175, ctx.currentTime + 0.18);
    osc.frequency.setValueAtTime(2093, ctx.currentTime + 0.36);
    gain.gain.setValueAtTime(0.1, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.6);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + 0.62);
  } catch (_) {}
}

// --------------------------------------------------------------- theme
function applyTheme(theme) {
  state.theme = theme === "light" ? "light" : "dark";
  const dark = state.theme === "dark";
  document.documentElement.setAttribute("data-bs-theme", state.theme);
  const icon = $("#themeIcon");
  if (icon) icon.className = `ti ${dark ? "ti-moon" : "ti-sun"}`;
  localStorage.setItem("fei-theme", state.theme);
  if (state.chart && window.Chart) {
    Chart.defaults.color = dark ? "#9aa8bf" : "#5c6b82";
    state.chart.options.plugins.legend.labels.color = Chart.defaults.color;
    state.chart.update();
  }
}

// --------------------------------------------------------------- status
function stateInfo(raw) {
  const value = String(raw || "");
  if (value.startsWith("watching")) return { label: "监控中", cls: "bg-success-lt text-success", icon: "ti-activity" };
  if (value.startsWith("cooldown")) return { label: "冷却中", cls: "bg-warning-lt text-warning", icon: "ti-clock" };
  if (value.startsWith("stream lost")) return { label: "掉流", cls: "bg-danger-lt text-danger", icon: "ti-alert-triangle" };
  if (value.startsWith("error")) return { label: "错误", cls: "bg-danger-lt text-danger", icon: "ti-alert-triangle" };
  if (value.startsWith("offline")) return { label: "离线", cls: "bg-secondary-lt text-secondary", icon: "ti-plug-off" };
  if (value === "disabled") return { label: "未启用", cls: "bg-secondary-lt text-secondary", icon: "ti-player-pause" };
  if (value === "stopped") return { label: "已停止", cls: "bg-secondary-lt text-secondary", icon: "ti-player-pause" };
  if (value === "starting") return { label: "启动中", cls: "bg-warning-lt text-warning", icon: "ti-loader" };
  return { label: value || "未知", cls: "bg-secondary-lt text-secondary", icon: "ti-help" };
}

function updateRunState(running) {
  const el = $("#runState");
  el.textContent = running ? "运行中" : "已停止";
  el.className = `badge ${running ? "bg-success-lt text-success" : "bg-secondary-lt text-secondary"}`;
  $("#btnStart").disabled = !!running;
  $("#btnStop").disabled = !running;
}

function renderSummary(rooms) {
  const total = rooms.length;
  const watching = rooms.filter((r) => String(r.state).startsWith("watching")).length;
  const cooldown = rooms.filter((r) => String(r.state).startsWith("cooldown")).length;
  const offline = rooms.filter((r) => {
    const s = String(r.state);
    return s.startsWith("offline") || s.startsWith("stream lost") || s.startsWith("error");
  }).length;
  $("#statTotal").textContent = total;
  $("#statWatching").textContent = watching;
  $("#statCooldown").textContent = cooldown;
  $("#statOffline").textContent = offline;
}

function signalHtml(room) {
  const p = room.phase;
  if (!p || !String(room.state).startsWith("cooldown")) {
    return '<span class="text-secondary">-</span>';
  }
  const bag = Math.max(Number(p.bag_left || 0), Number(p.bag_right || 0));
  const fmt = (v) => Number(v || 0).toFixed(2);
  return `<div class="signal-cell">
    <span class="badge bg-success-lt text-success">G ${fmt(p.green)}</span>
    <span class="badge bg-warning-lt text-warning">B ${bag.toFixed(2)}</span>
    <span class="badge bg-azure-lt text-azure">H ${fmt(p.hud)}</span>
  </div>`;
}

function renderStatus(rooms) {
  const body = $("#statusBody");
  if (!rooms.length) {
    body.innerHTML = '<tr><td colspan="8" class="text-secondary text-center py-4">还没有房间，先在下方添加</td></tr>';
    return;
  }
  body.innerHTML = rooms.map((room) => {
    const info = stateInfo(room.state);
    const raw = String(room.state || "");
    const detail = (raw.startsWith("offline") || raw.startsWith("error") || raw.startsWith("stream lost"))
      ? `<div class="state-detail" title="${esc(raw)}">${esc(raw)}</div>`
      : "";
    const gate = room.gate_score == null ? "-" : Number(room.gate_score).toFixed(1);
    const inliers = room.inliers == null ? "-" : room.inliers;
    const bestText = room.best
      ? `${esc(skinCn(room.best))}${room.inliers != null && room.inliers < 30 ? ' <span class="badge bg-secondary-lt text-secondary">候选</span>' : ""}`
      : "-";
    const last = room.last_hit
      ? `<span class="text-secondary small">${esc(room.last_hit.time)}</span><br>${esc(room.last_hit.label_cn || room.last_hit.skin)} <span class="text-secondary small">${esc(room.last_hit.position || "")}</span>`
      : '<span class="text-secondary">-</span>';
    return `<tr>
      <td><div class="room-name">${esc(room.name)}</div></td>
      <td>${room.url ? `<a class="room-link" href="${esc(room.url)}" target="_blank" rel="noreferrer"><i class="ti ti-external-link me-1"></i>进入</a>` : "-"}</td>
      <td><span class="badge ${info.cls}"><i class="ti ${info.icon} me-1"></i>${esc(info.label)}</span>${detail}</td>
      <td class="text-secondary">${gate}</td>
      <td>${bestText}</td>
      <td class="text-secondary">${inliers}</td>
      <td>${signalHtml(room)}</td>
      <td>${last}</td>
    </tr>`;
  }).join("");
}

function renderHits(hits) {
  const el = $("#hits");
  if (!hits || !hits.length) {
    el.innerHTML = '<div class="list-group-item text-secondary text-center py-4">还没有命中</div>';
    return;
  }
  el.innerHTML = hits.slice(0, 24).map((hit) => {
    const base = String(hit.snapshot || "").split(/[\\/]/).pop();
    const img = base
      ? `<a href="/alerts/${encodeURIComponent(base)}" target="_blank" rel="noreferrer"><img class="hit-thumb" src="/alerts/${encodeURIComponent(base)}" alt=""></a>`
      : '<span class="hit-thumb d-inline-block"></span>';
    return `<div class="list-group-item">
      <div class="d-flex align-items-center gap-3">
        ${img}
        <div class="flex-fill min-w-0">
          <div class="fw-bold text-truncate">${esc(hit.room)} · ${esc(hit.label_cn || skinCn(hit.skin))}</div>
          <div class="text-secondary small">${esc(hit.time)} · ${esc(hit.position || "")}</div>
          <span class="badge bg-success-lt text-success mt-1">inliers ${esc(hit.inliers)}</span>
        </div>
      </div>
    </div>`;
  }).join("");
}

function renderLogs(logs) {
  const el = $("#logs");
  const atBottom = el.scrollTop + el.clientHeight >= el.scrollHeight - 24;
  el.textContent = (logs || []).join("\n");
  $("#logCount").textContent = logs && logs.length ? `${logs.length} 行` : "";
  if (atBottom) el.scrollTop = el.scrollHeight;
}

function renderAttention(rooms) {
  const attention = rooms.filter((room) => {
    const s = String(room.state || "");
    return /captcha|stream lost|offline/i.test(s) && !/room ended/i.test(s);
  });
  const el = $("#attention");
  if (!attention.length) {
    el.classList.add("d-none");
    el.classList.remove("d-flex");
    document.title = "暃皮肤直播监控";
    return;
  }
  const captcha = attention.filter((room) => /captcha/i.test(String(room.state)));
  const names = attention.map((room) => room.name).slice(0, 4).join("、");
  const more = attention.length > 4 ? " 等" : "";
  el.classList.remove("d-none");
  el.classList.add("d-flex");
  $("#attentionTitle").textContent = captcha.length ? "直播监控需要验证码" : "直播流中断";
  $("#attentionText").textContent = `${names}${more} 需要处理`;
  const button = $("#attentionBtn");
  if (captcha.length) {
    button.textContent = "去验证";
    button.onclick = openCaptcha;
    document.title = "⚠ 需要验证码 · 暃皮肤直播监控";
  } else {
    button.textContent = "查看状态";
    button.onclick = () => $("#statusBody").scrollIntoView({ behavior: "smooth", block: "center" });
    document.title = "⚠ 直播流中断 · 暃皮肤直播监控";
  }
}

// --------------------------------------------------------------- chart
function initChart() {
  if (!window.Chart) return;
  const canvas = $("#stateChart");
  if (!canvas) return;
  const dark = state.theme === "dark";
  Chart.defaults.color = dark ? "#9aa8bf" : "#5c6b82";
  state.chart = new Chart(canvas, {
    type: "doughnut",
    data: {
      labels: ["监控中", "冷却中", "离线 / 掉流", "停止 / 未启用"],
      datasets: [{
        data: [0, 0, 0, 0],
        backgroundColor: ["#2fb344", "#f59f00", "#d63939", "#6c7a91"],
        borderWidth: 0,
        hoverOffset: 3,
      }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      cutout: "68%",
      plugins: {
        legend: {
          position: "bottom",
          labels: {
            color: Chart.defaults.color,
            usePointStyle: true,
            pointStyle: "circle",
            boxWidth: 8,
            boxHeight: 8,
            padding: 14,
          },
        },
        tooltip: { enabled: true },
      },
    },
  });
}

function updateChart(rooms) {
  if (!state.chart) return;
  const watching = rooms.filter((r) => String(r.state).startsWith("watching")).length;
  const cooldown = rooms.filter((r) => String(r.state).startsWith("cooldown")).length;
  const offline = rooms.filter((r) => {
    const s = String(r.state);
    return s.startsWith("offline") || s.startsWith("stream lost") || s.startsWith("error");
  }).length;
  const stopped = Math.max(0, rooms.length - watching - cooldown - offline);
  state.chart.data.datasets[0].data = [watching, cooldown, offline, stopped];
  state.chart.update("none");
}

async function refreshStatus() {
  try {
    const data = await api("/api/status");
    state.rooms = data.rooms || [];
    renderSummary(state.rooms);
    renderStatus(state.rooms);
    renderAttention(state.rooms);
    updateChart(state.rooms);
    renderHits(data.hits || []);
    renderLogs(data.logs || []);
    updateRunState(!!data.running);
    updateCaptcha(data.captcha || {}, data);
    if (data.hits && data.hits.length) {
      const key = `${data.hits[0].time}|${data.hits[0].room}|${data.hits[0].inliers}`;
      if (state.lastHitKey && state.lastHitKey !== key) {
        toast(`命中：${data.hits[0].room} · ${data.hits[0].label_cn || skinCn(data.hits[0].skin)}`, "ok");
        beep();
      }
      state.lastHitKey = key;
    }
    $("#lastRefresh").textContent = `刷新 ${new Date().toLocaleTimeString()}`;
  } catch (error) {
    $("#lastRefresh").textContent = `连接失败：${error.message}`;
  }
}

// --------------------------------------------------------------- config
function renderConfig() {
  const body = $("#configBody");
  body.innerHTML = state.config.map((room, index) => `<tr data-i="${index}">
    <td><input type="text" class="form-control form-control-sm cfg-name" value="${esc(room.name)}" placeholder="房间名"></td>
    <td><input type="text" class="form-control form-control-sm cfg-url" value="${esc(room.url)}" placeholder="https://live.douyin.com/..."></td>
    <td><label class="form-check form-switch m-0"><input class="form-check-input cfg-enabled" type="checkbox" ${room.enabled ? "checked" : ""}></label></td>
    <td><button class="btn btn-sm btn-outline-danger cfg-del" title="删除"><i class="ti ti-trash"></i></button></td>
  </tr>`).join("") || '<tr><td colspan="4" class="text-secondary text-center py-4">还没有房间，点击“添加房间”</td></tr>';

  body.querySelectorAll(".cfg-del").forEach((button) => {
    button.onclick = () => {
      const row = button.closest("tr");
      state.config.splice(Number(row.dataset.i), 1);
      renderConfig();
    };
  });
}

function collectConfig() {
  return [...document.querySelectorAll("#configBody tr[data-i]")].map((row) => ({
    name: row.querySelector(".cfg-name").value.trim(),
    url: row.querySelector(".cfg-url").value.trim(),
    enabled: row.querySelector(".cfg-enabled").checked,
  })).filter((room) => room.url);
}

async function loadConfig() {
  try {
    const data = await api("/api/rooms");
    state.config = data.rooms || [];
    renderConfig();
    populateCaptchaRooms();
  } catch (error) {
    toast(`读取房间配置失败：${error.message}`, "err");
  }
}

async function saveConfig() {
  const rooms = collectConfig();
  try {
    const data = await api("/api/rooms", {
      method: "POST",
      body: JSON.stringify({ rooms }),
    });
    state.config = data.rooms || rooms;
    renderConfig();
    populateCaptchaRooms();
    toast("配置已保存，监控已重启", "ok");
    refreshStatus();
  } catch (error) {
    toast(`保存失败：${error.message}`, "err");
  }
}

// --------------------------------------------------------------- captcha
function populateCaptchaRooms(preferredUrl) {
  const select = $("#captchaRoom");
  const rooms = state.config.length ? state.config : state.rooms;
  const enabled = rooms.filter((room) => room.enabled !== false);
  const list = enabled.length ? enabled : rooms;
  const current = select.value;
  select.innerHTML = list.map((room) => `<option value="${esc(room.url)}">${esc(room.name || room.url)}</option>`).join("");
  if (preferredUrl && [...select.options].some((option) => option.value === preferredUrl)) {
    select.value = preferredUrl;
  } else if (current && [...select.options].some((option) => option.value === current)) {
    select.value = current;
  }
}

function setCaptchaStatus(status, message) {
  const chip = $("#captchaStatus");
  chip.textContent = status || "idle";
  chip.className = "badge";
  if (status === "passed") chip.classList.add("bg-success-lt", "text-success");
  else if (status === "failed") chip.classList.add("bg-danger-lt", "text-danger");
  else if (["captcha", "waiting", "starting"].includes(status)) chip.classList.add("bg-warning-lt", "text-warning");
  else chip.classList.add("bg-secondary-lt", "text-secondary");
  $("#captchaMessage").textContent = message || "";
}

async function startCaptcha() {
  const url = $("#captchaRoom").value;
  if (!url) {
    toast("没有可用的直播间 URL", "err");
    return;
  }
  state.captchaRestarted = false;
  $("#captchaEmpty").style.display = "none";
  setCaptchaStatus("starting", "正在打开验证页...");
  try {
    await api("/api/captcha/start", {
      method: "POST",
      body: JSON.stringify({ url }),
    });
    startCaptchaFrames();
  } catch (error) {
    setCaptchaStatus("failed", error.message);
    toast(`打开验证页失败：${error.message}`, "err");
  }
}

function startCaptchaFrames() {
  stopCaptchaFrames();
  const tick = async () => {
    if ($("#captchaModal").classList.contains("d-none")) return;
    const status = state.captchaStatus;
    if (["passed", "failed", "idle"].includes(status)) return;
    try {
      const response = await fetch(`/api/captcha/frame?t=${Date.now()}`);
      if (response.status === 204) return;
      const blob = await response.blob();
      const img = $("#captchaImg");
      const old = img.dataset.objectUrl;
      const url = URL.createObjectURL(blob);
      img.src = url;
      img.dataset.objectUrl = url;
      if (old) URL.revokeObjectURL(old);
      $("#captchaEmpty").style.display = "none";
    } catch (_) {}
  };
  state.captchaTimer = setInterval(tick, 700);
  tick();
}

function stopCaptchaFrames() {
  if (state.captchaTimer) clearInterval(state.captchaTimer);
  state.captchaTimer = null;
}

function updateCaptcha(captcha, fullStatus) {
  const status = captcha.status || "idle";
  state.captchaStatus = status;
  setCaptchaStatus(status, captcha.message || "");
  if (status === "passed" && !state.captchaRestarted) {
    state.captchaRestarted = true;
    stopCaptchaFrames();
    toast("验证通过，Cookie 已更新，正在重启监控", "ok");
    api("/api/monitor/restart", { method: "POST" }).then(() => refreshStatus()).catch(() => {});
    setTimeout(() => {
      if (!$("#captchaModal").classList.contains("d-none")) closeCaptcha();
    }, 2200);
  }
  if (status === "failed") stopCaptchaFrames();
  if (fullStatus && fullStatus.rooms && !state.config.length) populateCaptchaRooms();
}

function openCaptcha() {
  $("#captchaModal").classList.remove("d-none");
  document.body.style.overflow = "hidden";
  const preferred = (state.rooms.find((room) => String(room.state).startsWith("watching")) || {}).url;
  populateCaptchaRooms(preferred);
  startCaptcha();
}

function closeCaptcha() {
  $("#captchaModal").classList.add("d-none");
  document.body.style.overflow = "";
  stopCaptchaFrames();
  api("/api/captcha/stop", { method: "POST" }).catch(() => {});
}

// --------------------------------------------------------------- bindings
$("#btnStart").onclick = async () => {
  try {
    await api("/api/monitor/start", { method: "POST" });
    toast("监控已启动", "ok");
    refreshStatus();
  } catch (error) {
    toast(`启动失败：${error.message}`, "err");
  }
};

$("#btnStop").onclick = async () => {
  try {
    await api("/api/monitor/stop", { method: "POST" });
    toast("监控已停止");
    refreshStatus();
  } catch (error) {
    toast(`停止失败：${error.message}`, "err");
  }
};

$("#btnAddRoom").onclick = () => {
  state.config.push({ name: "", url: "", enabled: true });
  renderConfig();
};

$("#btnSaveRooms").onclick = saveConfig;
$("#btnCaptcha").onclick = openCaptcha;
$("#btnCloseCaptcha").onclick = closeCaptcha;
$("#btnCaptchaStart").onclick = startCaptcha;
$("#btnCaptchaStop").onclick = async () => {
  await api("/api/captcha/stop", { method: "POST" }).catch(() => {});
  stopCaptchaFrames();
  setCaptchaStatus("idle", "已停止验证页");
};

$("#btnTheme").onclick = () => {
  applyTheme(state.theme === "dark" ? "light" : "dark");
};

// Captcha image drag -> Playwright mouse drag.
(() => {
  const img = $("#captchaImg");
  let start = null;
  img.addEventListener("pointerdown", (event) => {
    if (!img.naturalWidth || event.button !== 0) return;
    img.setPointerCapture(event.pointerId);
    start = { x: event.clientX, y: event.clientY };
    event.preventDefault();
  });
  img.addEventListener("pointerup", (event) => {
    if (!start) return;
    const rect = img.getBoundingClientRect();
    const sx = img.naturalWidth / rect.width;
    const sy = img.naturalHeight / rect.height;
    const x1 = (start.x - rect.left) * sx;
    const y1 = (start.y - rect.top) * sy;
    const x2 = (event.clientX - rect.left) * sx;
    const y2 = (event.clientY - rect.top) * sy;
    start = null;
    if (Math.hypot(x2 - x1, y2 - y1) < 6) {
      api("/api/captcha/click", { method: "POST", body: JSON.stringify({ x: x2, y: y2 }) }).catch(() => {});
    } else {
      api("/api/captcha/drag", { method: "POST", body: JSON.stringify({ x1, y1, x2, y2 }) }).catch(() => {});
    }
    event.preventDefault();
  });
  img.addEventListener("pointercancel", () => { start = null; });
})();

// --------------------------------------------------------------- boot
applyTheme(state.theme);
initChart();
loadConfig();
refreshStatus();
setInterval(refreshStatus, 2000);
