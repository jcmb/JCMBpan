# JCMBpan

Trimble WinPan-style remote front panel for GNSS receivers on macOS.

Uses Data Collector format packets: **6Fh/6Eh** (break/identity), **82h** (screen dump), **81h** (key press).

## Install

```bash
cd /Users/gkirk/Documents/GitHub/JCMBpan
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

If `JCMBpan` is not found after moving the repo, reinstall:

```bash
source .venv/bin/activate
pip install -e ".[dev]"
```

Or use the launcher (creates/repairs the venv automatically):

```bash
./run.sh
```

## Run GUI

```bash
JCMBpan
./run.sh
./run.sh --debug
python -m JCMBpan --debug
```

## CLI probe (headless)

Install the package first (creates `JCMBpan-probe` on your PATH inside the venv):

```bash
pip install -e ".[dev]"
```

Then run via any of:

```bash
JCMBpan-probe --list-ports
JCMBpan-probe --serial /dev/cu.usbserial-1410
JCMBpan-probe --serial /dev/cu.usbserial-1410 --debug
JCMBpan-probe --tcp 192.168.1.50:5017 --poll 1
JCMBpan-probe --serial /dev/cu.usbserial-1410 --key 0x0D
./probe.sh --serial /dev/cu.usbserial-1410 --debug
python -m JCMBpan.tools.cli_probe --list-ports
```

`--debug` logs each 0x82 screen-dump request and how many 0x82 reply frames arrive (stderr).

## Debug mode (GUI)

```bash
./run.sh --debug
```

Or check **Debug** in the Connection panel (or set `"debug": true` in config). Reconnect to see lines like:

`[debug] 0x82 sent -> 2 x 0x82 frame(s), valid=yes, rx=1234 tx=56`

That shows whether the receiver sends multiple 0x82 replies to one request.

## Config

`~/Library/Application Support/JCMBpan/config.json`

Optional key overrides (normally not needed — up/down use official IDs 0xFD / 0xFE):

```json
{
  "key_up": 253,
  "key_down": 254,
  "key_next": 10
}
```

`key_next` is not in the official KEYSIM table. Values are decimal or use CLI hex style when testing with `JCMBpan-probe --key 0x1E`.
