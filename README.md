# GPS L1 C/A simulator for Python

[简体中文](README.zh-CN.md) · [Receiver experiment](docs/validation.md) · [Configuration and files](docs/guide.md) · [MITNC-1.0](LICENSE)

Generate offline GPS L1 C/A complex baseband samples from a RINEX 2 GPS navigation file and a fixed position or a CSV trajectory. Inspect satellite geometry before writing, check the spectrum afterwards, then compare the positions decoded by [Pocket SDR](https://github.com/tomojitakasu/PocketSDR) with the configured trajectory.

The repository includes public broadcast ephemerides, a synthetic track and three sets of receiver records. **To check the published position errors without installing dependencies**, run `python audit_results.py` from the checkout with Python 3.11 or 3.12.

![Motion preset showing the sky plot, satellite table and local trajectory](docs/scenario.png)

## First run

**[Download the Windows x64 executable](https://github.com/daoyyy7777/gps-l1-sim-py/releases)** under Assets and double-click it in a writable folder. Python is included. Press F1 for licenses. See the [Windows guide](windows/README.md) for checksums, the built-in self-test and build instructions.

### Run from Python

Use 64-bit CPython 3.11 or 3.12. Run the following from the repository root.

```sh
python -m venv .venv
```

Activate with `.venv\Scripts\Activate.ps1` in PowerShell or `source .venv/bin/activate` in a POSIX shell. You can also replace `python` below with `.venv\Scripts\python.exe` on Windows.

```sh
python -m pip install .
python -m gpsl1 short --preview
python -m gpsl1 short
python -m gpsl1 --gui --lang en
```

The preview lists ten satellites for the included short example. The second command after the preview opens the optional desktop app. For the GUI, check that `python -m tkinter` opens a window. Windows users can double-click [Start.cmd](Start.cmd) after installing in `.venv`. The command line runs without a display. Numba compiles the sample loop on first use.

The three-second example writes **48,000,000 bytes** to `runs/short/signal.iq`. Use it to test installation, file format and [sample inspection](docs/samples.png). Use a 120-second preset for a receiver fix. Repeated runs get suffixes such as `_02`.

| Preset | Position | Duration | I/Q at 8 MS/s |
| --- | --- | ---: | ---: |
| `short` | Fixed point | 3 s | 48 MB |
| `static` | Fixed point | 120 s | 1.92 GB |
| `motion` | Initially stationary, then a curved [track](gpsl1/examples/motion.csv) | 120 s | 1.92 GB |
| `revisit` | Second fixed point at another GPS time | 120 s | 1.92 GB |

## What the receiver recovered

Pocket SDR 0.23 searched GPS PRNs 1–32 from the samples alone, starting with an empty working directory apart from the samples and receiver options. Each row covers one synthetic 120-second run at a nominal 50 dB-Hz per satellite. Errors use only valid fixes. The denominator includes startup.

| Case | First fix (s) | Fixes / 1 s slots | Horizontal P95 (m) | Absolute vertical P95 (m) | 3D P95 (m) |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Static](validation/static/summary.json) | 29.000 | 91 / 120 | 0.380 | 0.829 | 0.891 |
| [Motion](validation/motion/summary.json) | 28.980 | 91 / 120 | 0.375 | 0.799 | 0.816 |
| [Revisit](validation/revisit/summary.json) | 28.000 | 92 / 120 | 0.616 | 4.454 | 4.519 |

All three runs had a fix in each one-second slot from the first fix through second 119. The receiver reported two early parity errors in `revisit` and 41 signal-loss events on three unsimulated PRNs in `motion`. The [experiment notes](docs/validation.md) cover all warnings, clock correction, the 559 successfully decoded subframes and the 31 recovered ephemeris records.

```sh
python -m checks.validate
python -m unittest discover -s tests -v
```

For a fresh run, follow the [replay steps](docs/validation.md#fresh-replay). Use **CS8** on the tested Pocket SDR build. The file holds alternating signed bytes `I0 Q0 I1 Q1 …`. Its legacy metadata label `INT8X2` selects a different Q convention if passed directly to this receiver.

## Scope

The simulator writes files for offline receiver experiments. It has no RF output or device control. It uses one ephemeris per satellite per run, common signal strength, optional white noise and simplified propagation models. LNAV auxiliary pages are synthesized. The measurements above characterize the included experiments only. They do not establish field performance, real-time operation or suitability for navigation.

[Configuration, outputs and Python API](docs/guide.md) · [Source and data credits](NOTICE.md) · [Contributing](CONTRIBUTING.md)

## License

Source available under [MITNC-1.0](LICENSE), **MIT + NO CLAUDE**, with exclusions and redistribution conditions. Read the full license before use. External data and software retain their respective terms.
