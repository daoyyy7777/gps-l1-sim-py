# Contributing

Run from a checkout after installing the project in a virtual environment.

```sh
python -m unittest discover -s tests -v
python audit_results.py
python -m checks.validate
```

Set `GPSL1_GUI_TESTS=1` on a desktop with Tk to include the window test. For numerical changes, run `python -m checks.accuracy` and explain any change in the reference results. For interface changes, check both English and Chinese at the minimum window size.

Include a small reproducible scenario and the Python version in bug reports. Remove local paths and personal coordinates before posting. Keep raw I/Q, third-party programs and private logs out of commits. Submit only material you can share under the [project license](LICENSE).
