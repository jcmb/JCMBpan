const SOFTKEY_IDS = [0x41, 0x42, 0x43, 0x44];

const els = {
  title: document.getElementById("title"),
  statusBar: document.getElementById("status-bar"),
  connectionLine: document.getElementById("connection-line"),
  breakLine: document.getElementById("break-line"),
  debugLine: document.getElementById("debug-line"),
  receiverLine: document.getElementById("receiver-line"),
  traffic: document.getElementById("traffic"),
  toast: document.getElementById("toast"),
  serialPort: document.getElementById("serial-port"),
  tcpHost: document.getElementById("tcp-host"),
  tcpPort: document.getElementById("tcp-port"),
  pollHz: document.getElementById("poll-hz"),
  debugChk: document.getElementById("debug-chk"),
  connectBtn: document.getElementById("connect-btn"),
  disconnectBtn: document.getElementById("disconnect-btn"),
  refreshPorts: document.getElementById("refresh-ports"),
  serialRow: document.querySelector(".serial-row"),
  tcpRow: document.querySelector(".tcp-row"),
  lcdRows: [...document.querySelectorAll(".lcd-row")],
};

let connected = false;
let ws = null;
let trafficTimer = null;

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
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

function setConnectionControls(enabled) {
  document.querySelectorAll('input[name="mode"]').forEach((el) => {
    el.disabled = !enabled;
  });
  els.serialPort.disabled = !enabled || selectedMode() !== "serial";
  els.refreshPorts.disabled = !enabled || selectedMode() !== "serial";
  els.tcpHost.disabled = !enabled || selectedMode() === "serial";
  els.tcpPort.disabled = !enabled || selectedMode() === "serial";
  els.connectBtn.disabled = !enabled;
}

function renderScreen(screen) {
  if (!screen || !screen.lines) {
    els.lcdRows.forEach((row) => { row.textContent = "Not connected"; });
    return;
  }
  for (let r = 0; r < 4; r += 1) {
    const row = els.lcdRows[r];
    row.textContent = "";
    const line = (screen.lines[r] || "").padEnd(40, " ");
    for (let c = 0; c < 40; c += 1) {
      const span = document.createElement("span");
      span.textContent = line[c];
      span.className = "lcd-char";
      if (screen.has_cursor && screen.cursor_row === r && screen.cursor_col === c) {
        span.classList.add("cursor");
      }
      row.appendChild(span);
    }
  }
}

function formatReceiver(identity, operationalBaud) {
  if (!identity) return "Receiver: -";
  const parts = [
    identity.product || "Unknown",
    identity.version ? `v${identity.version.split(",")[0]}` : "",
    identity.serial_number ? `S/N ${identity.serial_number}` : "",
    identity.receiver_port_label || "",
    identity.supports_dcol ? "DCOL" : "",
    operationalBaud ? `${operationalBaud} baud` : "",
  ].filter(Boolean);
  return `Receiver: ${parts.join(" | ")}`;
}

function formatBreak(identity) {
  if (!identity) return "";
  const parts = [];
  if (identity.receiver_port_label) {
    parts.push(`Receiver port: ${identity.receiver_port_label}`);
  }
  if (identity.raw_text) {
    parts.push(`Break: ${identity.raw_text}`);
  }
  return parts.join(" | ");
}

function formatConnectionLine(state) {
  if (!state.connected) return "Serial port: not connected";
  let line = state.is_serial ? `Host ${state.connection_desc}` : `TCP ${state.connection_desc}`;
  if (state.identity && state.identity.receiver_port_label) {
    line += ` -> receiver ${state.identity.receiver_port_label}`;
  }
  if (state.is_serial && state.operational_baud) {
    line += ` @ ${state.operational_baud} baud`;
  }
  return line;
}

function applyState(state) {
  connected = !!state.connected;
  els.statusBar.textContent = state.status || "Disconnected";
  els.connectionLine.textContent = formatConnectionLine(state);
  els.receiverLine.textContent = formatReceiver(state.identity, state.operational_baud);

  const breakText = formatBreak(state.identity);
  els.breakLine.textContent = breakText;
  els.breakLine.classList.toggle("hidden", !breakText);

  if (state.debug || els.debugChk.checked) {
    els.debugLine.textContent = state.debug_message || "";
    els.debugLine.classList.toggle("hidden", !state.debug_message);
  } else {
    els.debugLine.classList.add("hidden");
  }

  renderScreen(state.screen);
  els.traffic.textContent = `RX: ${state.bytes_rx}  TX: ${state.bytes_tx}`;
  els.traffic.classList.add("active");
  clearTimeout(trafficTimer);
  trafficTimer = setTimeout(() => els.traffic.classList.remove("active"), 250);

  els.disconnectBtn.disabled = !connected;
  setConnectionControls(!connected);

  if (state.error) {
    showToast(state.error);
  }

  const titleBits = ["JCMBpan"];
  if (state.connected && state.connection_desc) {
    titleBits.push(state.connection_desc);
  }
  document.title = titleBits.join(" | ");
  els.title.textContent = titleBits[0];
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
  els.pollHz.value = cfg.poll_hz || 1;
  els.debugChk.checked = !!cfg.debug;
  setModeUi();
  await loadPorts();
  if (cfg.serial_port) {
    els.serialPort.value = cfg.serial_port;
  }
}

async function saveOptions() {
  await api("/api/config", {
    method: "POST",
    body: JSON.stringify({
      poll_hz: Number(els.pollHz.value),
      debug: els.debugChk.checked,
      connection_mode: selectedMode(),
      serial_port: els.serialPort.value,
      tcp_host: els.tcpHost.value.trim(),
      tcp_port: Number(els.tcpPort.value),
    }),
  });
}

async function connect() {
  await saveOptions();
  const body = { mode: selectedMode() };
  if (body.mode === "serial") {
    body.serial_port = els.serialPort.value;
    if (!body.serial_port) {
      showToast("Select a serial port.");
      return;
    }
  } else {
    body.tcp_host = els.tcpHost.value.trim();
    body.tcp_port = Number(els.tcpPort.value);
  }
  try {
    const state = await api("/api/connect", { method: "POST", body: JSON.stringify(body) });
    applyState(state);
  } catch (err) {
    showToast(err.message);
  }
}

async function disconnect() {
  try {
    const data = await api("/api/disconnect", { method: "POST", body: "{}" });
    applyState(data.state);
  } catch (err) {
    showToast(err.message);
  }
}

async function sendKey(keyId) {
  if (!connected) return;
  try {
    const state = await api("/api/key", {
      method: "POST",
      body: JSON.stringify({ key_id: keyId }),
    });
    applyState(state);
  } catch (err) {
    showToast(err.message);
  }
}

async function sendPower() {
  if (!connected) return;
  if (!window.confirm(
    "Send POWER to the receiver?\n\nThis may turn the unit off or reboot it."
  )) {
    return;
  }
  try {
    const data = await api("/api/power", { method: "POST", body: "{}" });
    applyState(data.state);
  } catch (err) {
    showToast(err.message);
  }
}

function connectWebSocket() {
  const scheme = window.location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${scheme}://${window.location.host}/ws`);
  ws.onmessage = (event) => {
    const msg = JSON.parse(event.data);
    if (msg.snapshot) {
      applyState(msg.snapshot);
    }
  };
  ws.onclose = () => {
    setTimeout(connectWebSocket, 1500);
  };
}

document.querySelectorAll('input[name="mode"]').forEach((el) => {
  el.addEventListener("change", setModeUi);
});

els.refreshPorts.addEventListener("click", () => loadPorts().catch((err) => showToast(err.message)));
els.connectBtn.addEventListener("click", () => connect());
els.disconnectBtn.addEventListener("click", () => disconnect());
els.pollHz.addEventListener("change", () => saveOptions().catch((err) => showToast(err.message)));
els.debugChk.addEventListener("change", () => saveOptions().catch((err) => showToast(err.message)));

document.querySelectorAll("[data-key]").forEach((btn) => {
  btn.addEventListener("click", () => {
    const keyId = Number(btn.dataset.key);
    if (btn.id === "power-btn") {
      sendPower();
    } else {
      sendKey(keyId);
    }
  });
});

document.querySelectorAll(".softkey").forEach((btn) => {
  btn.addEventListener("click", () => {
    const index = Number(btn.dataset.softkey);
    sendKey(SOFTKEY_IDS[index]);
  });
});

document.addEventListener("keydown", (event) => {
  if (event.target.matches("input, select, textarea")) return;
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
  .then(applyState)
  .catch((err) => showToast(err.message));

connectWebSocket();
