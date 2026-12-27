# Inputs and outputs · 参数与文件

[English home](../README.md) · [中文首页](../README.zh-CN.md) · [Replay](validation.md)

## Try a new scenario

Start from [static.json](../gpsl1/examples/static.json) or [motion.json](../gpsl1/examples/motion.json). Copy the JSON into a writable folder. The `@demo/` prefix resolves against the installed examples. Other relative input paths resolve against the JSON file's directory. A relative output folder resolves against the working directory. You can also use **Save config** in the desktop app.

```sh
python -m gpsl1 motion --preview --json
python -m gpsl1 static --output runs --name baseline
python -m gpsl1 path/to/scenario.json --preview
```

Substitute your own path for the last argument before `--preview`. A preview checks visibility and satellite geometry without writing I/Q. A full run creates a new folder, verifies the sample digest and reports the actual path. With `--json` the result goes to stdout and progress goes to stderr.

| JSON field | Meaning and units |
| --- | --- |
| `nav` | Uncompressed GPS RINEX 2.x NAV. Use a file covering the requested interval. |
| `start` | GPS time, `YYYY-MM-DD HH:MM:SS[.sss]`, millisecond resolution. No UTC suffix. |
| `seconds` | 0.001–3600, in whole milliseconds. Check disk space and ephemeris coverage. |
| `mode` | `static` uses `lat`, `lon` in degrees and `height` in metres above the WGS 84 ellipsoid. `motion` uses `track`. |
| `track` | CSV columns `t_s,lat_deg,lon_deg,h_m`. Start at 0, increase strictly, include the end or a later epoch. Natural cubic splines in ECEF interpolate the samples. |
| `fs_mhz` | Complex MS/s. Choose 4, 5, 6, 8, 10, 12 or 16. |
| `step_ms` | Interpolation interval in ms. Choose 1, 2, 5, 10 or 20. |
| `mask_deg` | Elevation mask from 3° to 75°. Visibility is evaluated every second and at the end. |
| `atmosphere` | Enable modelled ionospheric and tropospheric delays. The NAV header must contain ionospheric coefficients. |
| `noise`, `cn0`, `seed` | Enable white noise, nominal per-satellite C/N₀ from 25 to 65 dB-Hz and random seed in [0, 2⁶³). |
| `output`, `name` | Parent directory and a single run name. Existing folders are preserved. |

## Python

```python
from gpsl1.scene import Scene, Settings
from gpsl1.storage import generate

cfg = Settings.load("short")
cfg.output = "runs"
cfg.name = "first"
scene = Scene(cfg)
print([e.prn for e in scene.stars], scene.pdop)
folder = generate(scene)
print(folder / "signal.iq")
```

## Read a run

The file has no header. One complex sample takes two bytes. For example, the first 10 ms at 8 MS/s can be read as follows.

```python
from pathlib import Path
import numpy as np

path = Path("runs/short/signal.iq")
raw = np.fromfile(path, dtype=np.int8, count=2 * 80_000).reshape(-1, 2)
iq = raw[:, 0].astype(np.float32) + 1j * raw[:, 1].astype(np.float32)
```

| File | Contents |
| --- | --- |
| `config.json`, `run.json` | Inputs, status, satellite selection, sample rate, conventions, software versions and hashes. Use only completed runs. |
| `selection.json` | Ephemerides and visibility decisions, including rejected satellites. |
| `truth.csv`, `satellites.csv` | Receiver trajectory and per-satellite model values. Keep them out of the receiver input directory. |
| `samples.json` | Readback statistics from up to 50 ms each at the beginning, middle and end. The SHA-256 in `run.json` covers the full sample file. |
| `signal.iq` | Zero-IF complex samples, signed 8-bit I then Q. Size in bytes equals twice the sample rate in Hz times the duration in seconds. |

![Sample inspector showing the measured spectrum and file format](samples.png)

The spectrum averages two-sided Hann-windowed periodograms of at most the first 65,536 complex samples. Amplitudes are in digitizer counts. No absolute RF power calibration is implied.

## 中文操作

1. 从示例切换到「静态定位」或「动态轨迹」。自带星历对应 2025 年 6 月 5 日，起点按 GPS 时填写。更换日期时请换用覆盖该时段的 RINEX 2.x GPS 导航文件。
2. 静态坐标为 WGS 84 纬度、经度和椭球高。动态轨迹使用 `t_s,lat_deg,lon_deg,h_m` 四列，时间从 0 开始严格递增，至少覆盖仿真终点。程序在地心地固坐标系中作自然三次样条插值。
3. 按 F5 更新预览，核对卫星分布和预计文件大小。点选卫星或表格行可查看整段最低仰角。Ctrl+O 载入配置，Ctrl+S 保存配置。输入文件的相对路径以配置文件所在目录为准，输出的相对路径以启动目录为准。
4. 点击「开始生成」。需要中断时按 Esc，程序在分块完成后清除未完成的 IQ 文件。重新生成时会保留此前的任务目录。
5. 在「样点检查」中查看频谱。载入已有结果时，选择同一任务下的 `run.json` 或 `signal.iq`，保留同目录的 `config.json`。统计量抽取首、中、尾各不超过 50 毫秒，频谱使用开头最多 65,536 个复样点。整文件校验值保存在 `run.json`。

自定义配置、轨迹和运行日志可能含有绝对路径或位置。分享前请检查文件内容。
