# Sources and acknowledgements

The simulator code, synthetic trajectory, documentation and experiment material are published under [MITNC-1.0](LICENSE). The license template comes from the [versioned MITNC-1.0 text](https://github.com/the-shop/mitnc/blob/main/versions/MITNC-1.0/LICENSE). No additional rights in third-party material are asserted here.

## Broadcast navigation files

The following GPS navigation files are uncompressed copies of [NOAA CORS](https://geodesy.noaa.gov/CORS/data.shtml) archives. [The source tests](tests/test_source.py) check their SHA-256 digests. The bundled trajectory is simulated. No field recordings are included.

| File | Use | NOAA archive |
| --- | --- | --- |
| `gpsl1/examples/brdc1560.25n` | Four presets · 2025-06-05 | [Day 156](https://noaa-cors-pds.s3.amazonaws.com/rinex/2025/156/brdc1560.25n.gz) |
| `tests/data/brdc1550.25n` | Midnight boundary · 2025-06-04 | [Day 155](https://noaa-cors-pds.s3.amazonaws.com/rinex/2025/155/brdc1550.25n.gz) |
| `tests/data/brdc1000.08n` | Historical navigation data · 2008-04-09 | [Day 100](https://noaa-cors-pds.s3.amazonaws.com/rinex/2008/100/brdc1000.08n.gz) |

The implementation refers to the [GPS public interface specifications](https://www.gps.gov/interface-control-documents-icds-interface-specifications-iss), particularly IS-GPS-200N, and the [IERS leap-second history](https://hpiers.obspm.fr/iers/bul/bulc/Leap_Second.dat). The historical offsets in the package are static. Check new leap-second announcements before using later epochs.

## Software

[Pocket SDR](https://github.com/tomojitakasu/PocketSDR) by Tomoji Takasu was run separately to produce the archived receiver observations. No receiver source or binaries are bundled. NumPy, SciPy, Numba and llvmlite are external dependencies. The interface review used [unslop](https://heydamir.design/unslop) by Damir Sokolovsky. No skill files or third-party artwork are included.
