# Changelog

## 2.3.3

### 修复 / Fixed
- 接上一把扫码枪时，不再让其它扫码枪停顿 0.2 秒
  Attaching one scanner no longer pauses the others for 0.2 s
- 接管瞬间正好在扫的那一串整串作废，不会输出残缺条码
  A scan already in progress when a device is grabbed is discarded whole
- 不发送回车的扫码枪，等待时间从最多约 0.5 秒缩短到 0.3 秒
  Scanners that send no Enter wait 0.3 s instead of up to 0.5 s

### 变化 / Changed
- 单次扫码超过 200 毫秒时，日志会标「慢/SLOW」
  Scans slower than 200 ms are flagged in the log

## 2.3.2

### 修复 / Fixed
- 偶尔扫码卡顿：以前要等硬盘写完记录才输出条码，现在先输出，记录交给后台线程写
  Occasional lag — codes are now typed first; disk writes moved to a background thread
- 查找新扫码枪时不再反复打开其它输入设备
  Hot-plug scan no longer opens unrelated input devices
- 系统太忙丢了按键时，丢弃不完整的条码并记日志，不再输出错码
  Incomplete scans (kernel buffer overrun) are dropped instead of typed

### 变化 / Changed
- 日志里每次扫码带上耗时，例如 `[17ms]`
  The log shows how long each scan took
- 后台优先级提高并常驻内存；界面最小化时不再刷新
  Daemon runs at higher priority and stays in RAM; the UI stops polling when hidden

## 2.3.1

### 修复 / Fixed
- 「扫码枪」页勾不上：没保存的勾会被界面的自动刷新冲掉。现在一勾就保存，不用再点按钮
  Scanner ticks were wiped by the auto-refresh before being saved; ticking now saves at once
- 改动勾选时，不再把暂时没插的扫码枪从设置里删掉
  Changing the selection no longer forgets scanners that are currently unplugged
- 更正了「怎么认出哪个是扫码枪」的说明
  Corrected the hint on how to identify the scanner

## 2.3.0

### 变化 / Changed
- 大幅放宽系统要求：只需要系统自带的 Python 3.4 以上，不再依赖任何第三方库，断网也能装
  Needs only Python 3.4+ — no third-party packages, installs offline
  - 自带 evdev / uinput 接口，不再需要 `python3-evdev`
  - 自带 .xlsx 读取，不再需要 `python3-openpyxl`
- `.deb` 改用 gzip 压缩，老系统的 dpkg 才解得开（之前是 zstd）
  `.deb` is gzip-compressed so old dpkg versions can unpack it
- 界面只用 ES2015 语法，适配老版本浏览器
  The web UI sticks to ES2015 for older browsers

### 新增 / Added
- 通用安装包 `barcode-mapper-x.y.z-linux.tar.gz`，给非 Debian/Ubuntu 系的发行版
  Generic tarball with `install.sh` for non-Debian distributions
- 没有 systemd 的系统自动改用传统 init 脚本
  Falls back to a SysV init script when systemd is absent
- `sudo barcode-mapperd --check` 自检，看这台机器能不能用、缺什么
  Self-check command for new machines

### 修复 / Fixed
- 升级后旧界面进程没有退出，打开的还是旧界面
  The old GUI process survived upgrades

## 2.2.0

### 新增 / Added
- 勾选后可以「批量修改」：把选中的多条统一改成同一个新条码，
  或统一改备注、清空备注。改之前有实时预览，改之前自动备份
  Bulk edit for selected rows — point them all at the same replacement code,
  set or clear their notes. Live preview before applying, automatic backup
- 配合搜索使用：搜出一批 → 全选 → 一次改完，不用一条条点
  Works with search: filter, select all, change them in one go

## 2.1.0

### 新增 / Added
- 界面支持中英双语，首次打开按浏览器语言自动选择，右上角可随时切换并记住
  Bilingual UI (English / Chinese) — follows the browser language on first open,
  with a switch that is remembered
- 守护进程和后端的提示信息改为错误码，由界面按当前语言渲染
  Daemon and backend now emit error codes; the UI renders them in the chosen language

### 变化 / Changed
- 新增语言只需在 `src/web/index.html` 的 `I18N` 里加一段，无需构建步骤
  Adding a language means one more block in `I18N` in `src/web/index.html`

## 2.0.0

第一个公开版本。此前的 1.x 是一个未发布的单文件脚本。
First public release. Earlier 1.x was an unpublished single-file script.

### 新增 / Added
- 图形管理界面（本地网页，仅监听 127.0.0.1，一次性令牌鉴权）
  Local web GUI, bound to 127.0.0.1, one-time token auth
- 从 CSV / Excel 批量导入，导入前预览差异、自动备份
  Bulk import from CSV / Excel with diff preview and automatic backup
- 总开关：关闭后扫码枪直通，无需停服务
  Master switch — scanners pass through when off, no need to stop the service
- 扫码枪在界面上勾选即生效，支持热插拔
  Scanners selected in the GUI, hot-plug supported
- 「最近扫过的条码」列表，点一下填进映射表
  Recent-scan list, click to fill the mapping form
- 键盘 / 触摸屏 / 支付设备自动锁定，无法勾选
  Keyboards, touchscreens and payment dongles are locked out
- 输入节奏像人工打字的设备会被自动放开，防止误抓真键盘
  Devices typing at human speed are auto-released, protecting real keyboards
- Debian 包，自带 systemd 服务和桌面菜单项
  Debian package with systemd unit and desktop entry

### 变化 / Changed
- 配置从脚本内移到 `/var/lib/barcode-mapper/config.json`，升级不再覆盖
  Config moved out of the script into `/var/lib/barcode-mapper/config.json`
- 停用条码改为把总开关拨到「关」，不再退出进程
  The kill barcode now flips the master switch off instead of exiting
- 映射表和配置改动后 3 秒内自动生效，不需要重启服务
  Mapping and config changes take effect within 3 seconds, no restart

### 修复 / Fixed
- 启动瞬间可能截到半截条码（独占生效前的残留按键）
  Truncated barcode right after startup, from keys buffered before the grab
