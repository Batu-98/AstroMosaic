AstroMosaic is a Python 3.13 astronomy mosaic app (PySide6 UI, Astropy, NumPy, SciPy).

- Checks are `.venv\Scripts\...` commands. Code must be ruff-clean (line length 100, sorted imports, ruff format style) and fully type-hinted.
- Processing and CLI code (`src/astromosaic/` outside the UI package) must not import Qt or GPU code. Numerical code does not go into widgets.
- Image data float32, geometry float64. Keep validity masks separate from intensity. Never modify input image files.
- No side effects at import time.
- Protected files: `progression.md`, `questions_open_topics.md`, `docs/adr/`, `pyproject.toml`, `poetry.lock`.
