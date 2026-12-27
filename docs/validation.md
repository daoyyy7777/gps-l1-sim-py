# Receiver experiment

[Home](../README.md) · [中文复测步骤](#中文复测步骤) · [Archived observations](../validation)

## Recalculate the results

Run these commands from the repository root. The first uses only the Python standard library. The others require the project dependencies.

```sh
python audit_results.py --json
python -m checks.validate
python -m checks.accuracy --output runs/accuracy
```

- `audit_results.py` verifies the example and observation digests, NMEA checksums, paired receiver times, satellite counts, GSA PRNs, position agreement and the reported statistics. It computes the trajectory from the supplied JSON and CSV independently of the simulator.
- `checks.validate` also uses the simulator to reconstruct each successfully decoded 240-bit LNAV payload at the epoch identified by its handover word. It compares recovered broadcast fields in the receiver's final GPS ephemeris cache with the selected RINEX records. This part shares the simulator's LNAV encoder, so it is a consistency check. Pocket SDR performs the independent decoding.
- `checks.accuracy` compares interpolated model values with a separate scalar calculation. The three reference runs sampled 75,764 points, with zero chip-index mismatches and a maximum absolute Doppler difference below 0.000255 Hz. This is a numerical check of the model.

These commands neither fetch software nor rerun Pocket SDR. The archive contains selected `$POS`, `$NAV` and warning records in `receiver.txt`, NMEA sentences in `nmea.txt`, GPS-only cache rows in `ephemeris.csv` and each run's metadata in `summary.json`. It excludes wall-clock messages, full tracking logs, binaries and raw I/Q. File hashes allow comparisons with these fixtures. They do not independently attest to how the run was performed.

## Fresh replay

Use an installed [Pocket SDR](https://github.com/tomojitakasu/PocketSDR) executable with its runtime dependencies available, then place `pocket_trk` on PATH or pass `--exe` and its full path. The reference runs used Windows x64, CPython 3.12.7, the [pinned packages](../requirements.txt) and the [upstream 0.23 executable](https://github.com/tomojitakasu/PocketSDR/tree/b7e40136afa2e19e3237fdb25044794dab6d8284/bin) with the SoapySDR 0.9.0 runtime. The executable SHA-256 is `a7dc059876ad2b24577cbed1861298a5626dcfe97d6cc647f43591dbd306caef`. Other builds may need different options or produce different output.

Allow at least 4 GB free per active replay. A 120-second input takes 1.92 GB and the replay wrapper uses a temporary private copy. Use a fresh replay directory each time. These commands assume the first run used the unsuffixed folder.

```sh
python -m gpsl1 motion
python -m checks.replay runs/motion/signal.iq runs/rx-motion
python -m checks.validate motion --run runs/motion --replay runs/rx-motion
```

Repeat with `static` or `revisit`, substituting the preset name in every path. Use the directory actually printed by the generator. Optional `--save runs/evidence-motion` on the last command exports a compact record to a new directory. The validator expects the supplied 120-second presets, the matching I/Q file and the tested log format. The generator itself accepts custom scenarios.

The wrapper starts in a fresh directory containing `input.iq` and `options.conf` with `epoch = 1.0` and `el_mask = 10.0`. It supplies no trajectory, ephemerides, start time, precomputed positions or satellite mask. The receiver searches PRNs 1–32. The wrapper records input hashes before and after replay, then removes its private I/Q copy. The tested invocation was

```text
pocket_trk -sig L1CA -prn 1-32 -fmt CS8 -f 8 -fo 1575.42 -IQ 2 -ti 0 -opt options.conf -log receiver.log -nmea solution.nmea input.iq
```

The [upstream input decoder](https://github.com/tomojitakasu/PocketSDR/blob/b7e40136afa2e19e3237fdb25044794dab6d8284/src/sdr_rcv.c#L1002-L1015) preserves I+jQ with `CS8`. Its `INT8X2` path flips Q. The untagged file produced `tag file open error input.iq.tag` on stderr during the reference runs. The format, rate and LO were supplied explicitly. All three processes exited successfully with position and navigation output.

## Timing and accuracy

The generator produces one static point or a natural cubic spline in ECEF. Position errors are projected onto the local east, north and up axes at the configured position for each receiver time. Horizontal error is the norm of east and north. Vertical error uses the absolute up component. The 3D error is the ECEF distance. P95 uses inclusive linear interpolation over valid fixes.

The [receiver's position logger](https://github.com/tomojitakasu/PocketSDR/blob/b7e40136afa2e19e3237fdb25044794dab6d8284/src/sdr_pvt.c#L222) adds the estimated receiver clock offset to the calendar fields. The audit subtracts this offset and checks the stream time against NMEA UTC converted to GPS time with the 18-second offset for 2025-06-05. In the motion run the first fix occurs at 28.980 s. Its error uses 28.980 s, while its availability counts in the nearest second, slot 29. The grid covers slots 0–119.

| Run | Satellites simulated / used per fix | Valid fixes | Decoded subframes compared | Ephemerides compared | Pre-fix position errors |
| --- | --- | ---: | ---: | ---: | ---: |
| Static | 10 / 8–10 | 91 | 181 | 10 | 12 |
| Motion | 10 / 8–10 | 91 | 181 | 10 | 12 |
| Revisit | 11 / 9–11 | 92 | 197 | 11 | 11 |

No post-fix one-second gaps occurred. The receiver reported insufficient satellite data before its first solution. In motion, signal loss was logged 13 times for G03, 19 for G15 and 9 for G32. None of these PRNs was simulated in that run. In revisit, G06 and G20 each had one LNAV parity error before the first fix. All 559 successfully decoded payloads matched. A count of successful payloads cannot measure the loss rate. The experiment does not cover multipath, obstruction, antenna response or real-world receiver dynamics.

## 中文复测步骤

在仓库根目录运行 `python audit_results.py`，即可从保存的 NMEA 和位置记录重算三组误差。安装依赖后执行 `python -m checks.validate`，还能复核电文和星历字段。若需重新生成并回放，请自行安装上面给出的 Pocket SDR 版本和所需运行库，将 `pocket_trk` 加入 PATH，或用 `--exe` 指定程序完整路径。

```sh
python -m gpsl1 static
python -m checks.replay runs/static/signal.iq runs/rx-static
python -m checks.validate static --run runs/static --replay runs/rx-static
```

上面命令以首次生成的静态目录为例。重复运行请使用生成器实际输出的目录，并为接收机另取一个新目录。回放期间会临时复制样点，建议预留至少 4 GB 空间。输入格式为 CS8，采样率 8 MS/s，中心频率 1575.42 MHz。动态首解按 28.980 秒插值，按最接近的整秒计入第 29 秒。保存的回放记录供复查本次试验，其他平台、接收机版本和线程调度可能产生差异。
