# Windows x64

[Releases](https://github.com/daoyyy7777/gps-l1-sim-py/releases) · [中文说明](../README.zh-CN.md) · [Examples](../docs/guide.md)

## Run

Download `gps-l1-sim-py-1.1.0-windows-x64.exe` under **Assets**, save it in a writable directory and double-click it. The binary includes Python and the sample inputs. It unpacks its runtime into a temporary directory on startup. The first generation in a session also compiles the sample loop.

Choose **Quick check** and click **Generate I/Q**. The default output is `runs\short\signal.iq` next to the executable. The 3 s example writes 48 MB. Each 120 s example writes 1.92 GB. You can change the output folder before generating.

The language switch is at the top right. Press **F1** for licenses, **F5** to refresh the preview, or **Esc** to cancel generation after the current block. For independent receiver experiments, see [Pocket SDR replay](../docs/validation.md). The receiver itself is distributed separately.

## Check a download

The binary is unsigned. Compare its SHA-256 digest with `SHA256SUMS.txt` in the same release. Run the following commands in PowerShell from the download directory.

```powershell
$app = '.\gps-l1-sim-py-1.1.0-windows-x64.exe'
Get-FileHash $app -Algorithm SHA256
```

The optional self-test switches the interface language, previews all four examples, generates one I/Q run through the desktop worker and reloads the result. It uses the same Tk application with its window hidden. Pass a **new** directory name. The samples and the report remain there for inspection.

```powershell
$job = Start-Process -FilePath $app -ArgumentList '--self-test', 'verify-short', 'short' -WindowStyle Hidden -Wait -PassThru
$job.ExitCode
Get-Content .\verify-short\check.json
```

Expect exit code 0, `"ok": true`, `"reloaded": true` and 48,000,000 bytes. To test `static`, `motion` or `revisit` instead, change the preset and choose a new directory.

## Build from source

Run these commands from a clean checkout in PowerShell. The reference build used 64-bit CPython 3.12.16 for Windows with Tcl/Tk 8.6.15. The installation needs the Python and Tk license files. The Tcl text in this folder is from [Tcl 8.6.15](https://github.com/tcltk/tcl/blob/core-8-6-15/license.terms).

```powershell
python -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r requirements.txt pyinstaller==6.22.3 pyinstaller-hooks-contrib==2026.11
$env:GPSL1_GUI_TESTS = '1'
& $py -m unittest discover -s tests -v
& $py windows\build.py
```

The builder writes the executable and `SHA256SUMS.txt` to `dist`. Use `--work` and `--out` for other directories. It draws the icon from PRNs 1 and 2, bundles the examples and includes generator sources for the run manifest. Each published SHA-256 identifies a specific executable. Local builds may have different digests.

## 中文

在 Releases 的 Assets 中下载 `.exe` 文件，放在可写目录后双击。首次启动会解压运行库，第一次生成时需要编译采样循环，请等待程序响应。按 F1 查看许可，按 F5 更新预览，按 Esc 取消当前任务。

默认输出在程序旁的 `runs` 文件夹。先用「快速检查」生成 3 秒样点，再按需选择 120 秒定位场景。自动自检使用上面的 PowerShell 命令。自检目录须为新目录，程序会保留样点和 `check.json` 供核对。此版本未做数字签名，可将本地 SHA-256 与发布页中的校验值比对。
