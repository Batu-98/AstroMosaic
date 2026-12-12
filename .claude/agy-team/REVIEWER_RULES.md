AstroMosaic is a Python 3.13 astronomy mosaic app (PySide6 UI, Astropy, NumPy, SciPy).

Project rules to check: Qt or GPU imports in processing or CLI code; numerical code in widgets; image data not float32 or geometry not float64; validity mask mixed into intensity; input files modified; side effects at import time. Style that ruff enforces is not a finding.

Verification example: `.venv\Scripts\python.exe -m pytest <test paths or ::test ids> -q -p no:cacheprovider`.
