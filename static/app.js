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
  el.className = `toast ${kind}`.trim();
  clearTimeout(toast._timer);
  toast._timer = setTimeout(() => el.classList.add("hidden"), 4200);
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
    gain.gain.setValueAtTime(0.12, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.6);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + 0.62);
  } catch (_) {}
}

// ---------------------------------------------------------------- status
function stateInfo(raw) {
  const value = String(raw || "");
  if (value.startsWith("watching")) return { label: "监控中", cls: "ok" };
  if (value.startsWith("cooldown")) return { label: "冷却中", cls: "warn" };
  if (value.startsWith("stream lost")) return { label: "掉流", cls: "err" };
  if (value.startsWith("error")) return { label: "错误", cls: "err" };
  if (value.startsWith("offline")) return { label: "离线", cls: "off" };
  if (value === "disabled") return { label: "未启用", cls: "off" };
  if (value === "stopped") return { label: "已停止", cls: "off" };
  if (value === "starting") return { label: "启动中", cls: "warn" };
  return { label: value || "未知", cls: "off" };
}

function updateRunState(running) {
  const el = $("#runState");
  el.textContent = running ? "运行中" : "已停止";
  el.className = `chip ${running ? "ok" : ""}`.trim();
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

function renderStatus(rooms) {
  const body = $("#statusBody");
  if (!rooms.length) {
    body.innerHTML = '<tr><td colspan="8" class="empty">还没有房间，先在下方添加</td></tr>';
    return;
  }
  body.innerHTML = rooms.map((room) => {
    const info = stateInfo(room.state);
    const last = room.last_hit
      ? `${esc(room.last_hit.time)} · ${esc(room.last_hit.label_cn || room.last_hit.skin)} ${esc(room.last_hit.position || "")}`
      : "-";
    const gate = room.gate_score == null ? "-" : Number(room.gate_score).toFixed(1);
    const inliers = room.inliers == null ? "-" : room.inliers;
    const bestText = room.best
      ? `${esc(skinCn(room.best))}${room.inliers != null && room.inliers < 30 ? "（候选）" : ""}`
      : "-";
    const phase = room.phase;
    const signal = phase
      ? `G ${Number(phase.green || 0).toFixed(2)} / B ${Math.max(Number(phase.bag_left || 0), Number(phase.bag_right || 0)).toFixed(2)} / H ${Number(phase.hud || 0).toFixed(2)}`
      : "-";
    const raw = String(room.state || "");
    const detail = (raw.startsWith("offline") || raw.startsWith("error") || raw.startsWith("stream lost"))
      ? `<div class="muted" style="margin-top:4px">${esc(raw)}</div>`
      : "";
    return `<tr>
      <td><strong>${esc(room.name)}</strong></td>
      <td>${room.url ? `<a class="room-link" href="${esc(room.url)}" target="_blank" rel="noreferrer">进入直播间 ↗</a>` : "-"}</td>
      <td><span class="badge ${info.cls}">${esc(info.label)}</span>${detail}</td>
      <td class="num">${gate}</td>
      <td>${bestText}</td>
      <td class="num">${inliers}</td>
      <td class="dim">${signal}</td>
      <td class="dim">${last}</td>
    </tr>`;
  }).join("");
}

function renderHits(hits) {
  const el = $("#hits");
  if (!hits || !hits.length) {
    el.innerHTML = '<div class="empty">还没有命中</div>';
    return;
  }
  el.innerHTML = hits.slice(0, 24).map((hit) => {
    const base = String(hit.snapshot || "").split(/[\\/]/).pop();
    const img = base
      ? `<a href="/alerts/${encodeURIComponent(base)}" target="_blank" rel="noreferrer"><img src="/alerts/${encodeURIComponent(base)}" alt=""></a>`
      : '<img alt="">';
    return `<div class="hit-card">
      ${img}
      <div class="meta">
        <div class="title">${esc(hit.room)} · ${esc(hit.label_cn || skinCn(hit.skin))}</div>
        <div class="sub">${esc(hit.time)} · ${esc(hit.position || "")}</div>
        <div class="inl">inliers ${esc(hit.inliers)}</div>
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
    el.classList.add("hidden");
    document.title = "暃皮肤直播监控";
    return;
  }
  const captcha = attention.filter((room) => /captcha/i.test(String(room.state)));
  const names = attention.map((room) => room.name).slice(0, 4).join("、");
  const more = attention.length > 4 ? " 等" : "";
  el.classList.remove("hidden");
  $("#attentionTitle").textContent = captcha.length
    ? "直播监控需要验证码"
    : "直播流中断";
  $("#attentionText").textContent = `${names}${more} 需要处理`;
  const button = $("#attentionBtn");
  if (captcha.length) {
    button.textContent = "去验证";
    button.onclick = openCaptcha;
    document.title = "⚠ 需要验证码 · 暃皮肤直播监控";
  } else {
    button.textContent = "查看状态";
    button.onclick = () => {
      document.querySelector(".status-table").scrollIntoView({ behavior: "smooth" });
    };
    document.title = "⚠ 直播流中断 · 暃皮肤直播监控";
  }
}

async function refreshStatus() {
  try {
    const data = await api("/api/status");
    state.rooms = data.rooms || [];
    renderSummary(state.rooms);
    renderStatus(state.rooms);
    renderAttention(state.rooms);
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

// ---------------------------------------------------------------- config
function renderConfig() {
  const body = $("#configBody");
  body.innerHTML = state.config.map((room, index) => `<tr data-i="${index}">
    <td><input type="text" class="cfg-name" value="${esc(room.name)}" placeholder="房间名"></td>
    <td><input type="text" class="cfg-url" value="${esc(room.url)}" placeholder="https://live.douyin.com/..."></td>
    <td><input type="checkbox" class="cfg-enabled" ${room.enabled ? "checked" : ""}></td>
    <td><button class="btn small danger cfg-del">删除</button></td>
  </tr>`).join("") || '<tr><td colspan="4" class="empty">还没有房间，点击“添加房间”</td></tr>';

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

// ---------------------------------------------------------------- captcha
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
  chip.className = "chip";
  if (status === "passed") chip.classList.add("ok");
  else if (status === "failed") chip.classList.add("err");
  else if (status === "captcha" || status === "waiting" || status === "starting") chip.classList.add("warn");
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
    if ($("#captchaModal").classList.contains("hidden")) return;
    const status = state.captchaStatus;
    if (status === "passed" || status === "failed" || status === "idle") return;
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
      if ($("#captchaModal").classList.contains("hidden")) return;
      closeCaptcha();
    }, 2200);
  }
  if (status === "failed") stopCaptchaFrames();
  if (fullStatus && fullStatus.rooms) {
    // Keep the room picker fresh if the user edits the config while it is open.
    if (!state.config.length) populateCaptchaRooms();
  }
}

function openCaptcha() {
  $("#captchaModal").classList.remove("hidden");
  const preferred = (state.rooms.find((room) => String(room.state).startsWith("watching")) || {}).url;
  populateCaptchaRooms(preferred);
  startCaptcha();
}

function closeCaptcha() {
  $("#captchaModal").classList.add("hidden");
  stopCaptchaFrames();
  api("/api/captcha/stop", { method: "POST" }).catch(() => {});
}

// ---------------------------------------------------------------- bindings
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

// Captcha image drag -> Playwright mouse drag.
(() => {
  const img = $("#captchaImg");
  let start = null;
  img.addEventListener("pointerdown", (event) => {
    if (!img.naturalWidth) return;
    if (event.button !== 0) return;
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

// ---------------------------------------------------------------- boot
loadConfig();
refreshStatus();
setInterval(refreshStatus, 2000);
