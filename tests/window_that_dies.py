"""A window that starts a preview process and dies: ``window_that_dies.py PID_FILE``."""

import os
import sys
from pathlib import Path

if __name__ == "__main__":
    from preview_entries import small_jobs

    from astromosaic.ui.preview_client import PreviewClient

    client = PreviewClient(small_jobs)
    client.start()
    process = client._process
    assert process is not None and process.ready.wait(60)
    Path(sys.argv[1]).write_text(str(client.pid), encoding="utf-8")
    os._exit(1)
