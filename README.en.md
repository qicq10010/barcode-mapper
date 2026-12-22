<div align="center">

<img src="docs/icon-128.png" width="88" alt="">

# barcode-mapper

**Rewrite barcode scanner output on Linux, with a GUI and a master switch.**

Intercepts a USB barcode scanner before the keystrokes reach your application,
substitutes the scanned code using a lookup table, and types the replacement instead.

[中文说明](README.md) · [Changelog](CHANGELOG.md) · [Releases](../../releases)

</div>

---

```
 ┌─────────────┐   49305211    ┌────────────────┐  6901234567890  ┌─────────────┐
 │  scanner    │ ────────────► │ barcode-mapper │ ──────────────► │ your app    │
 │ (USB HID)   │   exclusive   │   lookup table │  virtual kbd    │ (POS, ERP…) │
 └─────────────┘     grab      └────────────────┘                 └─────────────┘
                                        │
 ┌─────────────┐                        │  unmapped codes pass through unchanged
 │  keyboard   │ ───────────────────────┴────────────────────────► (never touched)
 └─────────────┘
```

A scanner in HID-keyboard mode is just a keyboard that types very fast.
`barcode-mapper` takes exclusive control of that device (`EVIOCGRAB`), decodes the
keystrokes into a string, looks it up, and replays the result through a virtual
keyboard (`uinput`). Your application cannot tell the difference — no driver, no
integration, no changes on the application side.

## When this is useful

- **In-store or in-house labels** — you print your own barcodes for items that
  have none (fresh food, bulk goods, repacked items) and need them to resolve to
  an existing SKU.
- **A supplier changed the barcode** and your catalogue has not caught up yet.
- **Short codes** that need padding into a full EAN-13.
- **Old and new packaging in parallel** while you run down remaining stock.
- **Legacy systems you cannot modify** — warehouse, library, asset tracking —
  where the scanner output format does not match what the software expects.

If you can fix the mapping in the application itself, do that instead. This tool is
for the cases where you cannot.

## Screenshots

| Mappings | Scanners |
|---|---|
| ![](docs/screenshots/en/01-mappings.png) | ![](docs/screenshots/en/02-scanners.png) |

| Bulk import | Settings |
|---|---|
| ![](docs/screenshots/en/03-import.png) | ![](docs/screenshots/en/04-settings.png) |

The interface is available in **English and Chinese**. It follows your browser's
language on first open, and the 中文 / EN switch in the corner overrides that and is
remembered. Adding another language means adding one block to the `I18N` object in
[`src/web/index.html`](src/web/index.html) — no build step, no dependencies.

## Install

Grab the `.deb` from [Releases](../../releases):

```bash
sudo dpkg -i barcode-mapper_2.3.0_all.deb
```

On anything that is not Debian/Ubuntu based, use the `.tar.gz`:

```bash
tar xzf barcode-mapper-2.3.0-linux.tar.gz
sudo sh barcode-mapper-2.3.0/install.sh
```

Run `sudo barcode-mapperd --check` to see whether a machine is supported.

Then open **条码映射管理** from the application menu, or run `barcode-mapper-gui`.

Or build it yourself:

```bash
git clone https://github.com/qicq10010/barcode-mapper.git
cd barcode-mapper
./build.sh --install
```

### Requirements

| | |
|---|---|
| OS | Desktop Linux with Python 3.4+ and a kernel with uinput; no network needed |
| Install-tested on | Ubuntu 14.04 / 16.04 / 18.04 / 22.04 |
| Expected to work, untested | Debian 8+, Mint, Deepin, UOS, Kylin, CentOS/Fedora, openSUSE, Arch |
| Packages | none |
| Scanner | USB HID keyboard mode (the default for most scanners) |
| Browser | any — the GUI is a local page, Firefox and Chromium both work |

Serial (RS-232) and OPOS/JavaPOS scanners are **not** supported — this works at the
Linux input-device layer, so the scanner has to present itself as a keyboard.

## How to use it

Everything is done in the GUI; nothing needs `sudo` or a service restart.
Changes take effect within three seconds.

1. **Scanners tab** — tick the devices to take over. Hot-plug is supported, and
   matching is by device *name*, so `/dev/input/eventN` renumbering doesn't matter.
2. **Mappings tab** — add pairs, or click one of the *recent scans* to fill the form
   without typing thirteen digits by hand. Tick several rows and hit **Bulk edit** to
   point them all at the same replacement code, or to set or clear their notes —
   combine it with the search box to filter, select all and change them in one pass.
3. **Bulk import tab** — load a CSV or Excel file. You get a diff preview
   (added / changed / unchanged) before anything is written, and the current table is
   backed up automatically.
4. **The master switch** — off means the scanners pass through completely, exactly as
   if the tool were not installed. This is the first thing to reach for if something
   looks wrong.

### Safety mechanisms

This runs on machines where a broken scanner means a queue of waiting customers, so:

- **Keyboards, touchscreens, mice and payment dongles cannot be selected** — they are
  filtered out of the device list entirely.
- Devices whose name contains `keyboard` ask for confirmation before being grabbed.
- **Human-typing detection** — if a grabbed device produces three consecutive inputs
  at human typing speed rather than scanner speed, it is released automatically and
  the GUI says so. This is the backstop against grabbing a real keyboard and losing
  the ability to type.
- Any crash or signal releases every grabbed device, so the scanner reverts to normal
  rather than going dead.
- systemd restarts the daemon after 2 seconds.
- A configurable **kill barcode** (default `99900000000001`) flips the master switch
  off. Print it, keep it at the counter — anyone can recover without a terminal.

## Configuration

Everything lives in `/var/lib/barcode-mapper/`, owned by the desktop user, so the GUI
writes it without privilege escalation:

| File | |
|---|---|
| `mapping.csv` | `original,replacement,note` — one pair per line, UTF-8 |
| `config.json` | master switch, selected scanners, timing, kill barcode |
| `status.json` | written by the daemon; read by the GUI |
| `recent.json` | last 40 scanned codes |

`mapping.csv` is plain CSV and safe to edit by hand or generate from a script. If you
edit it in a spreadsheet, beware: Excel and LibreOffice will happily turn
`6901234567890` into `6.90123E+12`. The importer detects this and skips those rows
with a clear message rather than writing a broken table.

### Tuning

`key_delay` (default 2 ms per character) is the gap between synthesized keystrokes.
If the receiving application drops characters, raise it — a dropped digit silently
becomes a *different* valid code, which is far worse than being slow.

## Troubleshooting

```bash
sudo systemctl status barcode-mapper     # is it running
sudo journalctl -u barcode-mapper -f     # live log
sudo systemctl stop barcode-mapper       # emergency: scanners back to normal
barcode-mapper-gui                       # open the interface
```

| Symptom | Cause |
|---|---|
| Both original *and* replacement appear | The grab failed — check the log for `独占失败`; another process holds the device |
| Nothing happens when scanning | Device not selected, or the daemon is not running |
| Characters missing or out of order | Raise `key_delay` in Settings |
| A device was released on its own | Human-typing detection fired; re-tick it if it really is a scanner |

The GUI binds to `127.0.0.1` only and requires a one-time token, so it is not
reachable from the network — but for the same reason you must launch it from the menu
or via `barcode-mapper-gui`. Typing the URL by hand will be rejected.

## A note on responsible use

Substituting a barcode means the **replacement** code is what lands in your sales,
inventory and audit records — not what the customer actually took off the shelf. For
in-house labels and supplier code changes that is exactly what you want, because both
codes refer to the same product.

If the two codes refer to *different* products, you are writing records that do not
match reality. Depending on where you are and what you sell, that may break
traceability obligations (food, pharmaceuticals, alcohol, tobacco, controlled goods),
franchise agreements, or tax reporting. Keep a reconciliation log, and check the rules
that apply to you first. That is your call, not this tool's.

## Contributing

Issues and pull requests welcome, particularly:

- **UI translations** — all strings are in `src/web/index.html`
- **Scanner compatibility reports** — model, vendor, and whether it worked
- **Distro reports** beyond Ubuntu 22.04

Keep it dependency-free where possible: everything is Python 3.4 standard library, and the GUI is
Python standard library plus one HTML file, which is deliberate — this runs on
machines nobody wants to debug.

## Credits

Built by Jabari ([@qicq10010](https://github.com/qicq10010)) together with
[Claude](https://claude.ai) (Anthropic).

## License

MIT — see [LICENSE](LICENSE).
