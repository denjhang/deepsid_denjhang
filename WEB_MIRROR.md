# DeepSID 前端源码镜像

`web/` 是 https://deepsid.chordian.net 的静态前端，2026-12-09 抓取。
这是**原样下载的第三方代码**，不属于本项目产物，仅作参考/研究用。
版权归原作者 Jens-Christian Huus (Chordian) 所有，仓库根目录的
`LICENSE` 不覆盖本目录。

抓取脚本：`crawl_site.py`
站点数据镜像（.sid/.mus 文件树）：`music/`（不进 git）

## 目录

```
index.html                     主页面（单页应用）
changes.htm / tags.htm         静态说明页
css/style.css                  全部样式（含 C64 字体 @font-face）
css/chartist.css               图表库样式
fonts/                         C64 Pro Mono 字体（woff2/woff/ttf）
images/                        86 个图标/logo/播放器控件
js/main.js                     入口：页面装配、事件绑定
js/browser.js                  目录浏览 + php/music.php 调用
js/player.js                   ★ 音频后端调度中枢
js/commands.js / controls.js   UI 命令与控件
js/viz.js                      ★ 可视化（示波器/频谱/记忆图/钢琴）
js/select.js / cookies.min.js  UI 依赖
js/lib/opl.js                  OPL(FM) 仿真（SID+FM 用）
js/opljs-if.js                 OPL 接口层
js/handlers/                   ★ 各音频后端
```

## 音频后端（`js/handlers/`）

| 后端 | 文件 | 说明 |
|---|---|---|
| **JSIDPlay2** | `jsidplay2-005.wasm_gc-worker.js`<br>`jsidplay2-005.wasm_gc-runtime.js`<br>`jsidplay2-005.wasm` (1.26 MB) | Java 版的完整 C64 仿真，TeaVM 编译成 WASM-GC，跑在 Web Worker 里。**功能最全**：PSID/RSID/MUS、磁带、磁盘、REU、打印机、SIDBlaster/HardSID/exSID/USBSID 映射 |
| **ReSIDfp** | `websidplay.wasm` (318 KB) | libsidplayfp 编译成 WASM。字符串可证：`PlaySID one-file format (PSID)`、`Real C64 one-file format (RSID)`、`C64 Sidplayer format (MUS)`、`C64 Stereo Sidplayer format (MUS+STR)`、`Tape image file (PRG)`、`Not a PRG inside X00`(=P00) |
| **WebSid** | `websid.wasm` (122 KB) | 高精度仿真的 SID 核心 |
| **TinyRSID** | `tinyrsid.wasm` (78 KB) | 精简 RSID 播放器，导出 `_envIsSID6581` / `_getRegisterSID` |
| Hermit's (+FM) | `jsSID-modified.js` | Hermit 的 jsSID 修改版 |
| JSIDPlay2 (reSID) | `backend_usplayer.js` | usPlayer 路径 |
| ASID / USBSID-Player | `backend_usplayer.js` / `channelstreamer.min.js` | 硬件 MIDI/SID 输出 |
| WebSid Legacy | `backend_websidplay.js` | 旧路径 |
| AudioWorklet 驱动 | `scriptprocessor_player.min.js` | 通用采样回调 |

## JSIDPlay2 的接口面（从 worker 源码提取）

Worker 用 postMessage 通信。**下行**（页面 → 内核）：

```js
INITIALISE  { verbose, quiet, debug }        // 启动 WASM
OPEN        { contents, tuneName, startSong, nthFrame, sidWrites,
              cartContents, cartName, command, songLength,
              sfxSoundExpander, ... }
SET_SAMPLING_RATE      /* 44100→LOW 48000→MEDIUM 96000→HIGH */
SET_*  （见下）         // 一大批配置项
TYPE_KEY / PRESS_KEY / RELEASE_KEY / JOYSTICK
```

**上行**（内核 → 页面）：

```js
SAMPLES / FRAME / OSC              // 音频与可视化数据
SID_WRITE  { sidNum, absTime, relTime, addr, value }   // ★寄存器级抓取
WHATSID    { wav }                 // 生成 SID 波形快照
TIMER_END / PRINTER
GOT_TUNE_INFO / GOT_PLAYER_INFO / GOT_PLAYLIST / GOT_STATUS
```

`js2*` 导出函数共 60 多个，覆盖：`js2tuneInfo` `js2playerInfo` `js2oscilloscope`
`js2stereo` `js2stereoSniffer` `js2detectPSID64ChipModel` `js2overrideChipModel`
`js2userChipModel` `js2sampling` `js2volumeLevels` `js2reverb` `js2mute`
`js2sidListenerEnable` `js2usbSidMapping` `js2hardSidMapping` `js2exSidMapping`
`js2sidBlasterMapping` `js2insertDisk` `js2insertTape` `js2insertREU` `js2typeKey`
`js2joystick` `js2freezeCartridge` `js2floppyType` `js2jiffyDosInstalled` …

## 对本项目的价值

1. **`SID_WRITE` 事件**就是本项目要的寄存器流——可以直接拿来和
   `sidplay`/`.sidreg` 的输出对拍。
2. **`websidplay.wasm` 里的格式清单**说明了 libsidplayfp 认哪些容器：
   PSID、RSID、MUS、MUS+STR、PRG、P00。Compute's Sidplayer `MUS` 明确
   *不支持*（`"Compute!'s Sidplayer MUS data is not supported yet"`）——
   这解释了 `_Compute's Gazette SID Collection` 那 16,610 个 `.mus`
   为什么在多数播放器里打不开。
3. **10 片 SID 支持**：`^035All multisid tunes`（574 首）和
   `_Exotic SID Tunes Collection`（10 首，最高 10SID）是现成的多片测试集，
   配合本项目 3 片总线正好能对比「仿真正确性」与「硬件行为」。

## 未能抓到的

`index.html` 里这些引用是 404 或死链，服务器上不存在，抓不到也不影响运行：

- `js/handlers/jsidplay2.js` —— 已注释掉，真正的实现在 `jsidplay2-005.*`
- `js/channelstreamer.js` —— 只有 `.min.js`
- `js/handlers/*.temp.asm.js` —— ASM.js 旧版本已删除
- `js/jquery.easing.1.3.js`、`php/*` —— 动态或外部
- `images/playlist.svg`、`images/avatar_c_olivi_128x128.png`

## 本地跑起来？

直接 `file://` 打不开（WASM 需要 HTTP + Worker 跨域），且 `php/music.php`
是服务端接口。要看播放器行为请直接上原站；本镜像只用于读源码。
若要跑，需要一个本地 HTTP 服务 + 自建 music.php 桩。
