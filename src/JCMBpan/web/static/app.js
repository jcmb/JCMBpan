const SOFTKEY_IDS = [0x41, 0x42, 0x43, 0x44];

const els = {
  title: document.getElementById("title"),
  statusBar: document.getElementById("status-bar"),
  breakLine: document.getElementById("break-line"),
  debugLine: document.getElementById("debug-line"),
  traffic: document.getElementById("traffic"),
  toast: document.getElementById("toast"),
  serialPort: document.getElementById("serial-port"),
  tcpHost: document.getElementById("tcp-host"),
  tcpPort: document.getElementById("tcp-port"),
  pollHz: document.getElementById("poll-hz"),
  debugChk: document.getElementById("debug-chk"),
  connectBtn: document.getElementById("connect-btn"),
  disconnectBtn: document.getElementById("disconnect-btn"),
  powerBtn: document.getElementById("power-btn"),
  refreshPorts: document.getElementById("refresh-ports"),
  serialRow: document.querySelector(".serial-row"),
  tcpRow: document.querySelector(".tcp-row"),
  sessionUi: document.getElementById("session-ui"),
  lcdPanel: document.getElementById("lcd"),
  lcdRows: [...document.querySelectorAll(".lcd-row")],
};

let connected = false;
let debugMode = false;
let tcpDefaultsLocked = false;
let eventSource = null;
let trafficTimer = null;
let suppressReceiverKeysUntil = 0;

const APP_TITLE_BASE = document.getElementById("title")?.textContent?.trim() || "JCMBpan";

function suppressReceiverKeys(ms = 300) {
  suppressReceiverKeysUntil = Date.now() + ms;
}

function receiverKeysSuppressed() {
  return Date.now() < suppressReceiverKeysUntil;
}

function isTouchUi() {
  const coarse = window.matchMedia("(hover: none) and (pointer: coarse)").matches;
  const shortSide = Math.min(window.innerWidth, window.innerHeight);
  const tabletLike = navigator.maxTouchPoints > 0 && shortSide <= 900;
  return coarse || tabletLike;
}

function updateDeviceUi() {
  document.body.classList.toggle("touch-ui", isTouchUi());
}

function setDebugMode(enabled) {
  debugMode = !!enabled;
  document.body.classList.toggle("debug-mode", debugMode);
}

function setConnectedUi(isConnected) {
  connected = !!isConnected;
  document.body.classList.toggle("connected", connected);
  document.body.classList.toggle("disconnected", !connected);
  els.disconnectBtn.classList.toggle("hidden", !connected);
  if (els.sessionUi) {
    els.sessionUi.classList.toggle("hidden", !connected);
  }
  if (connected) {
    requestAnimationFrame(() => fitLcdScale());
  }
}

window.addEventListener("resize", () => {
  updateDeviceUi();
  fitLcdScale();
});
window.addEventListener("orientationchange", () => {
  updateDeviceUi();
  fitLcdScale();
});
updateDeviceUi();

const lcdEl = document.getElementById("lcd");
if (lcdEl && typeof ResizeObserver !== "undefined") {
  new ResizeObserver(() => fitLcdScale()).observe(lcdEl);
}

async function api(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  const res = await fetch(path, {
    ...options,
    headers,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = data.detail || res.statusText || "Request failed";
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return data;
}

function showToast(message) {
  els.toast.textContent = message;
  els.toast.classList.remove("hidden");
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => els.toast.classList.add("hidden"), 5000);
}

function selectedMode() {
  return document.querySelector('input[name="mode"]:checked').value;
}

function setModeUi() {
  const serial = selectedMode() === "serial";
  els.serialRow.classList.toggle("hidden", !serial);
  els.tcpRow.classList.toggle("hidden", serial);
}

function setTcpFieldsLocked(locked) {
  tcpDefaultsLocked = !!locked;
  els.tcpHost.readOnly = tcpDefaultsLocked;
  els.tcpPort.readOnly = tcpDefaultsLocked;
  els.tcpHost.classList.toggle("locked-default", tcpDefaultsLocked);
  els.tcpPort.classList.toggle("locked-default", tcpDefaultsLocked);
}

function setConnectionControls(enabled) {
  document.querySelectorAll('input[name="mode"]').forEach((el) => {
    el.disabled = !enabled;
  });
  const serialMode = selectedMode() === "serial";
  els.serialPort.disabled = !enabled || !serialMode;
  els.refreshPorts.disabled = !enabled || !serialMode;
  els.tcpHost.disabled = !enabled || serialMode;
  els.tcpPort.disabled = !enabled || serialMode;
  if (tcpDefaultsLocked && enabled && !serialMode) {
    els.tcpHost.disabled = false;
    els.tcpPort.disabled = false;
  }
  els.connectBtn.disabled = !enabled;
}

const LCD_COLS = 40;
const LCD_ROWS = 4;

function fitLcdScale() {
  const panel = els.lcdPanel;
  if (!panel || !connected) return;

  const firstRow = panel.querySelector(".display-row");
  const segment = firstRow?.querySelector(".lcd-segment");
  if (!firstRow || !segment) return;

  const segStyle = getComputedStyle(segment);
  const padX = parseFloat(segStyle.paddingLeft) + parseFloat(segStyle.paddingRight);
  const availW = segment.clientWidth - padX;
  const rowHeight = firstRow.clientHeight;
  if (availW <= 0 || rowHeight <= 0) return;

  let probe = panel.querySelector(".lcd-probe");
  if (!probe) {
    probe = document.createElement("div");
    probe.className = "lcd-row lcd-probe";
    probe.setAttribute("aria-hidden", "true");
    probe.textContent = "M".repeat(LCD_COLS);
    panel.appendChild(probe);
  }

  let best = 10;
  for (let size = 64; size >= 8; size -= 1) {
    els.lcdRows.forEach((row) => {
      row.style.fontSize = `${size}px`;
    });
    probe.style.fontSize = `${size}px`;
    const probeRect = probe.getBoundingClientRect();
    const charW = probeRect.width / LCD_COLS;
    const textRowH = probeRect.height;
    if (charW * LCD_COLS <= availW && textRowH <= rowHeight) {
      best = size;
      break;
    }
  }
  els.lcdRows.forEach((row) => {
    row.style.fontSize = `${best}px`;
  });
}

function renderScreen(screen) {
  if (!connected) {
    return;
  }
  if (!screen || !screen.lines) {
    els.lcdRows.forEach((row) => { row.textContent = ""; });
    fitLcdScale();
    return;
  }
  for (let r = 0; r < LCD_ROWS; r += 1) {
    const row = els.lcdRows[r];
    row.textContent = "";
    const line = (screen.lines[r] || "").padEnd(LCD_COLS, " ");
    for (let c = 0; c < LCD_COLS; c += 1) {
      const span = document.createElement("span");
      span.textContent = line[c];
      span.className = "lcd-char";
      if (screen.has_cursor && screen.cursor_row === r && screen.cursor_col === c) {
        span.classList.add("cursor");
      }
      row.appendChild(span);
    }
  }
  fitLcdScale();
}

function formatBreak(identity) {
  if (!identity || !identity.raw_text) return "";
  return identity.raw_text;
}

function formatPageTitle(state) {
  const bits = [APP_TITLE_BASE];
  if (state.connecting && state.connection_desc) {
    bits.push(`Connecting ${state.connection_desc}`);
    return bits.join(" | ");
  }
  if (!state.connected) {
    bits.push("Disconnected");
    return bits.join(" | ");
  }
  if (state.connection_desc) {
    bits.push(state.is_serial ? `Host ${state.connection_desc}` : `TCP ${state.connection_desc}`);
  }
  if (state.identity && state.identity.receiver_port_label) {
    bits.push(state.identity.receiver_port_label);
  }
  if (state.is_serial && state.operational_baud) {
    bits.push(`${state.operational_baud} baud`);
  }
  if (state.poll_hz) {
    bits.push(`${state.poll_hz} Hz`);
  }
  return bits.join(" | ");
}

function applyState(state) {
  setConnectedUi(state.connected);
  setDebugMode(state.debug || els.debugChk.checked);

  if (state.poll_hz !== undefined && document.activeElement !== els.pollHz) {
    els.pollHz.value = state.poll_hz;
  }
  if (state.debug !== undefined && document.activeElement !== els.debugChk) {
    els.debugChk.checked = !!state.debug;
    setDebugMode(els.debugChk.checked);
  }

  if (debugMode) {
    els.statusBar.textContent = state.status || "Disconnected";
    els.statusBar.classList.remove("hidden");

    const breakText = formatBreak(state.identity);
    els.breakLine.textContent = breakText ? `Break: ${breakText}` : "";
    els.breakLine.classList.toggle("hidden", !breakText);

    els.debugLine.textContent = state.debug_message || "";
    els.debugLine.classList.toggle("hidden", !state.debug_message);

    els.traffic.textContent = `RX: ${state.bytes_rx}  TX: ${state.bytes_tx}`;
    els.traffic.classList.remove("hidden");
    els.traffic.classList.add("active");
    clearTimeout(trafficTimer);
    trafficTimer = setTimeout(() => els.traffic.classList.remove("active"), 250);
  } else {
    els.statusBar.classList.add("hidden");
    els.breakLine.classList.add("hidden");
    els.debugLine.classList.add("hidden");
    els.traffic.classList.add("hidden");
  }

  renderScreen(state.screen);
  setConnectionControls(!state.connected && !state.connecting);

  if (state.error) {
    showToast(state.error);
  }

  document.title = formatPageTitle(state);
  els.title.textContent = APP_TITLE_BASE;
}

async function loadPorts() {
  const data = await api("/api/ports");
  const current = els.serialPort.value;
  els.serialPort.innerHTML = "";
  for (const port of data.ports) {
    const opt = document.createElement("option");
    opt.value = port.device;
    opt.textContent = `${port.device} - ${port.description}`;
    els.serialPort.appendChild(opt);
  }
  if (current) {
    els.serialPort.value = current;
  }
}

async function loadConfig() {
  const cfg = await api("/api/config");
  document.querySelector(`input[name="mode"][value="${cfg.connection_mode}"]`).checked = true;
  els.tcpHost.value = cfg.tcp_host || "";
  els.tcpPort.value = cfg.tcp_port || 5017;
  setTcpFieldsLocked(cfg.lock_tcp_defaults);
  els.pollHz.value = cfg.poll_hz || 1;
  els.debugChk.checked = !!cfg.debug;
  setDebugMode(els.debugChk.checked);
  setModeUi();
  await loadPorts();
  if (cfg.serial_port) {
    els.serialPort.value = cfg.serial_port;
  }
}

async function savePollHz() {
  const params = new URLSearchParams({
    poll_hz: String(Number(els.pollHz.value)),
  });
  const state = await api(`/api/config?${params.toString()}`, { method: "POST" });
  applyState(state);
}

async function saveDebug() {
  const params = new URLSearchParams({
    debug: els.debugChk.checked ? "true" : "false",
  });
  const state = await api(`/api/config?${params.toString()}`, { method: "POST" });
  applyState(state);
}

async function saveOptions() {
  const params = new URLSearchParams({
    poll_hz: String(Number(els.pollHz.value)),
    debug: els.debugChk.checked ? "true" : "false",
    connection_mode: selectedMode(),
    tcp_host: els.tcpHost.value.trim(),
    tcp_port: String(Number(els.tcpPort.value)),
  });
  const serial = els.serialPort.value;
  if (serial) {
    params.set("serial_port", serial);
  }
  await api(`/api/config?${params.toString()}`, { method: "POST" });
}

async function connect() {
  const mode = selectedMode();
  const params = new URLSearchParams({ mode });
  params.set("poll_hz", String(Number(els.pollHz.value)));

  if (mode === "serial") {
    const serialPort = els.serialPort.value;
    if (!serialPort) {
      showToast("Select a serial port.");
      return;
    }
    params.set("serial_port", serialPort);
  } else {
    const host = els.tcpHost.value.trim();
    const port = Number(els.tcpPort.value);
    if (!tcpDefaultsLocked) {
      if (!host) {
        showToast("Enter a TCP host.");
        return;
      }
      if (!Number.isFinite(port) || port < 1 || port > 65535) {
        showToast("Enter a valid TCP port (1-65535).");
        return;
      }
    }
    if (host) {
      params.set("tcp_host", host);
    }
    if (Number.isFinite(port) && port >= 1 && port <= 65535) {
      params.set("tcp_port", String(port));
    }
  }

  document.title = formatPageTitle({
    connecting: true,
    connection_desc: mode === "serial" ? params.get("serial_port") : `${params.get("tcp_host")}:${params.get("tcp_port")}`,
  });
  els.connectBtn.disabled = true;

  try {
    await saveOptions();
    const state = await api(`/api/connect?${params.toString()}`, { method: "POST" });
    applyState(state);
  } catch (err) {
    showToast(err.message);
    document.title = formatPageTitle({ connected: false });
    setConnectionControls(true);
  }
}

async function disconnect() {
  try {
    const data = await api("/api/disconnect", { method: "POST" });
    applyState(data.state);
  } catch (err) {
    showToast(err.message);
  }
}

async function sendKey(keyId) {
  if (!connected) return;
  try {
    const state = await api(`/api/key?key_id=${keyId}`, { method: "POST" });
    applyState(state);
  } catch (err) {
    showToast(err.message);
  }
}

async function sendPower() {
  if (!connected) return;
  suppressReceiverKeys(500);
  const ok = window.confirm(
    "Send POWER to the receiver?\n\nThis may turn off or reboot it."
  );
  suppressReceiverKeys(350);
  if (!ok) {
    els.powerBtn?.blur();
    return;
  }
  try {
    const data = await api("/api/power", { method: "POST" });
    applyState(data.state);
  } catch (err) {
    showToast(err.message);
  }
}

function handleEventMessage(event) {
  try {
    const msg = JSON.parse(event.data);
    if (msg.snapshot) {
      applyState(msg.snapshot);
    }
  } catch {
    // ignore malformed events
  }
}

function connectEvents() {
  if (eventSource) {
    eventSource.close();
    eventSource = null;
  }
  eventSource = new EventSource("/api/events");
  eventSource.onmessage = handleEventMessage;
}

document.querySelectorAll('input[name="mode"]').forEach((el) => {
  el.addEventListener("change", setModeUi);
});

els.refreshPorts.addEventListener("click", () => loadPorts().catch((err) => showToast(err.message)));
els.connectBtn.addEventListener("click", () => connect());
els.disconnectBtn.addEventListener("click", () => disconnect());
els.pollHz.addEventListener("change", () => savePollHz().catch((err) => showToast(err.message)));
els.pollHz.addEventListener("input", () => savePollHz().catch((err) => showToast(err.message)));
els.debugChk.addEventListener("change", () => saveDebug().catch((err) => showToast(err.message)));

document.querySelectorAll("[data-key]").forEach((btn) => {
  btn.addEventListener("click", () => {
    sendKey(Number(btn.dataset.key));
  });
});

document.querySelectorAll(".softkey").forEach((btn) => {
  btn.addEventListener("click", () => {
    const index = Number(btn.dataset.softkey);
    sendKey(SOFTKEY_IDS[index]);
  });
});

els.powerBtn?.addEventListener("click", () => sendPower());

document.addEventListener("keydown", (event) => {
  if (receiverKeysSuppressed()) return;
  if (event.target.matches("input, select, textarea, button")) return;
  if (event.repeat) return;
  if (event.key === "Enter") sendKey(13);
  else if (["Backspace", "Delete", "Escape"].includes(event.key)) sendKey(127);
  else if (event.key === "ArrowLeft") sendKey(29);
  else if (event.key === "ArrowRight") sendKey(28);
  else if (event.key === "ArrowUp") sendKey(253);
  else if (event.key === "ArrowDown") sendKey(254);
  else if (/^[0-9]$/.test(event.key)) sendKey(0x30 + Number(event.key));
});

loadConfig()
  .then(() => api("/api/state"))
  .then((state) => {
    applyState(state);
    fitLcdScale();
  })
  .catch((err) => showToast(err.message));

connectEvents();
