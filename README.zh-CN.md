# GPS L1 C/A 数字信号源 · Python 版

[English](README.md) · [回放与复核](docs/validation.md) · [参数和文件格式](docs/guide.md) · [MITNC-1.0](LICENSE)

给定 GPS 广播星历、起始时刻和接收机位置，程序在本地合成 GPS L1 C/A 复基带样点。可以输入一个静态坐标，也可以导入运动轨迹。生成前，点击卫星天图或表格核对同一颗星的仰角和多普勒。生成后，打开「样点检查」查看频谱、I/Q 标准差和接收机读入参数。

**只想核对定位结果**，下载仓库后，在根目录用 Python 3.11 或 3.12 执行 `python audit_results.py`。脚本从接收机记录重新计算误差，只用标准库，不需要下载 IQ 文件。

![中文界面展示静态场景的星历、卫星天图和多普勒](docs/scenario-zh.png)

## 第一次运行

**[下载 Windows 64 位单文件版](https://github.com/daoyyy7777/gps-l1-sim-py/releases)**。在 Assets 下选择 `.exe` 文件，保存到可写目录后双击即可，无需安装 Python。按 F1 查看许可。校验、自检和打包方法见 [Windows 说明](windows/README.md)。

### 从 Python 运行

推荐 64 位 Python 3.12，也支持 3.11。Windows 下在项目目录打开 PowerShell，逐行执行。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\python.exe -m gpsl1 short --preview
.\.venv\Scripts\python.exe -m gpsl1 short
.\.venv\Scripts\python.exe -m gpsl1 --gui --lang zh
```

安装后也可以直接双击 [Start.cmd](Start.cmd)。图形界面需要 Tk，可以用 `python -m tkinter` 检查。Linux 和 macOS 在虚拟环境中使用 `python -m gpsl1 --gui --lang zh`。命令行生成无需桌面环境。

示例 `short` 的预览应显示 10 颗卫星。首次生成时 Numba 需要编译，完成后在 `runs/short/` 下可以找到 48,000,000 字节的 `signal.iq`。短示例适合检查安装和[样点频谱](docs/samples.png)。做定位实验时请选择 120 秒场景。重复运行会依次新建 `short_02` 等目录。

| 示例 | 接收机 | 时长 | 8 MS/s 样点大小 |
| --- | --- | ---: | ---: |
| `short` | 静止，检查样点 | 3 秒 | 48 MB |
| `static` | 静止，验证定位 | 120 秒 | 1.92 GB |
| `motion` | 先静止，再沿[弧形轨迹](gpsl1/examples/motion.csv)运动 | 120 秒 | 1.92 GB |
| `revisit` | 更换地点和起始时刻后静止 | 120 秒 | 1.92 GB |

## 独立接收机回放

使用 Pocket SDR 0.23 在新目录中搜索 GPS PRN 1 至 32。接收机只拿到样点和接收参数，没有提供真值、星历文件、可见卫星列表或上次定位缓存。三组场景的标称单星载噪比均为 50 dB-Hz。

| 场景 | 首解时刻（秒） | 有解秒数 / 总秒数 | 水平误差 P95（米） | 垂直绝对误差 P95（米） | 三维误差 P95（米） |
| --- | ---: | ---: | ---: | ---: | ---: |
| [静态](validation/static/summary.json) | 29.000 | 91 / 120 | 0.380 | 0.829 | 0.891 |
| [动态](validation/motion/summary.json) | 28.980 | 91 / 120 | 0.375 | 0.799 | 0.816 |
| [异地异时](validation/revisit/summary.json) | 28.000 | 92 / 120 | 0.616 | 4.454 | 4.519 |

首解前的无解时段计入总秒数。误差只统计有解时刻，P95 为第 95 百分位数。三组首解后直到第 119 秒均未缺秒。异地异时组最初的高程偏差较大，首解前有两次电文奇偶校验告警。动态组有 41 条失锁记录，全部来自该场景未合成的 G03、G15、G32。

在安装依赖并激活虚拟环境后，`python -m checks.validate` 会继续核对解出的 559 个子帧和 31 条星历。完整步骤见[中文回放说明](docs/validation.md#中文复测步骤)。在这版 Pocket SDR 中请选 **CS8**。文件按有符号 8 位 `I0 Q0 I1 Q1 …` 交织，直接把元数据里的 `INT8X2` 当作接收机参数会改变 Q 路符号。

## 适用范围

程序只写离线文件，没有射频发射和硬件控制功能。每颗卫星在一次任务中固定使用一条星历，信号等功率，可加入白噪声和简化的大气延迟。子帧 4、5 含仿真辅助页。上述数字仅对应这三次合成数据回放，无法据此推断实地精度、实时性能或导航可用性。

[输入参数与输出文件](docs/guide.md) · [来源说明](NOTICE.md) · [参与维护](CONTRIBUTING.md)

## 许可

本项目按 [MITNC-1.0](LICENSE)（MIT + NO CLAUDE）公开源码，包含排除条款和再分发条件。使用前请阅读许可全文。第三方软件和外部数据各自保留原有条款。
