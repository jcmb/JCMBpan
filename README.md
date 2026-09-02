# JCMBpan

Trimble WinPan-style remote front panel for GNSS receivers on **macOS** and **Linux**.

Uses Data Collector format packets: **6Fh/6Eh** (break/identity), **82h** (screen dump), **81h** (key press).

## Install

```bash
cd jcmbpan
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -U pip setuptools wheel
pip install -e ".[dev]"
```

For the browser UI (remote access):

```bash
pip install -e ".[dev,web]"
```

On older Linux pip, if editable install fails, upgrade pip first (as above) or use:

```bash
pip install ".[dev,web]"
```

If `JCMBpan` is not found after moving the repo, reinstall:

```bash
source .venv/bin/activate
pip install -e ".[dev,web]"
```

Or use the launcher (creates/repairs the venv automatically):

```bash
./run.sh
```

## Run GUI (desktop)

```bash
JCMBpan
./run.sh
./run.sh --debug
python -m JCMBpan --debug
```

On Linux you need PySide6 platform libraries (Qt). For a headless or remote machine, use **web mode** instead.

## Run web UI (remote browser access)

Install web extras, then start the server:

```bash
pip install -e ".[web]"
JCMBpan --web
python -m JCMBpan --web --host 0.0.0.0 --port 7010
```

Set the default receiver TCP address on the server (useful when the unit is behind a proxy and browsers should not change it):

```bash
JCMBpan --web \
  --tcp-host 192.168.1.50 \
  --tcp-port 5017 \
  --connection-mode tcp \
  --lock-tcp-defaults
```

Or edit `config.json` (see **Config** below).

Open `http://<host>:7010/` from any browser on the network. The page mirrors the desktop panel: LCD, keypad, soft keys, connect/disconnect, and poll rate.

**Security:** default bind address is `0.0.0.0` (all interfaces). Anyone who can reach the port can operate the receiver. Use only on trusted networks, or bind to `127.0.0.1` and put a VPN or reverse proxy in front.

```bash
JCMBpan --web --host 127.0.0.1 --port 7010
```

If you put **nginx** (or similar) in front, disable buffering on the live-update stream (`/api/events` uses Server-Sent Events):

```nginx
location / {
    proxy_pass http://127.0.0.1:7010;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_buffering off;
}

location /api/events {
    proxy_pass http://127.0.0.1:7010;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_buffering off;
    proxy_read_timeout 86400s;
}
```

## CLI probe (headless)

```bash
JCMBpan-probe --list-ports
JCMBpan-probe --serial /dev/ttyUSB0
JCMBpan-probe --serial /dev/cu.usbserial-1410 --debug
JCMBpan-probe --tcp 192.168.1.50:5017 --poll 1
JCMBpan-probe --serial /dev/ttyUSB0 --key 0x0D
./probe.sh --serial /dev/ttyUSB0 --debug
python -m JCMBpan.tools.cli_probe --list-ports
```

On macOS, serial ports are usually `/dev/cu.*`. On Linux, `/dev/ttyUSB*` or `/dev/ttyACM*`.

## Debug mode

```bash
./run.sh --debug
JCMBpan --web --debug
```

Or enable **Debug** in the UI (or set `"debug": true` in config). Reconnect to see lines like:

`[debug] 0x82 sent -> 2 x 0x82 frame(s), valid=yes, rx=1234 tx=56`

## Config

| Platform | Path |
|----------|------|
| macOS | `~/Library/Application Support/JCMBpan/config.json` |
| Linux | `~/.config/JCMBpan/config.json` (or `$XDG_CONFIG_HOME/JCMBpan/config.json`) |

Optional settings:

```json
{
  "connection_mode": "tcp",
  "tcp_host": "192.168.1.50",
  "tcp_port": 5017,
  "lock_tcp_defaults": true,
  "poll_hz": 1,
  "debug": false,
  "web_host": "0.0.0.0",
  "web_port": 7010,
  "key_up": 253,
  "key_down": 254,
  "key_next": 10
}
```

`lock_tcp_defaults` keeps the web UI from changing `tcp_host` / `tcp_port`; connect uses those saved values. `connection_mode` can be `serial` or `tcp`.

`key_next` is not in the official KEYSIM table. Values are decimal or use CLI hex style when testing with `JCMBpan-probe --key 0x1E`.

## Linux notes

- Add your user to the `dialout` group (Debian/Ubuntu) if serial permission is denied.
- Only one JCMBpan instance can open a given serial port (file lock under the config directory).
- Desktop GUI requires a display; web mode does not.
