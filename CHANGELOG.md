# Changelog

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
