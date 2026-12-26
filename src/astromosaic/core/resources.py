"""Machine-scaled defaults for working memory and render workers."""

import ctypes
import os
import sys
from functools import cache

GIB = 1024**3
MEMORY_FRACTION = 0.4
MAX_DEFAULT_WORKING_BYTES = 8 * GIB
FALLBACK_WORKING_BYTES = 1 * GIB
WORKERS_ENV = "ASTROMOSAIC_RENDER_WORKERS"
# Mapping holds the GIL and a shared WCS lock; more threads were slower in R1 measurements.
MAX_DEFAULT_WORKERS = 8


class _MemoryStatus(ctypes.Structure):
    _fields_ = [
        ("length", ctypes.c_ulong),
        ("memory_load", ctypes.c_ulong),
        ("total_physical", ctypes.c_ulonglong),
        ("available_physical", ctypes.c_ulonglong),
        ("total_page_file", ctypes.c_ulonglong),
        ("available_page_file", ctypes.c_ulonglong),
        ("total_virtual", ctypes.c_ulonglong),
        ("available_virtual", ctypes.c_ulonglong),
        ("available_extended_virtual", ctypes.c_ulonglong),
    ]


@cache
def physical_memory_bytes() -> int | None:
    """Return the installed physical memory, or ``None`` when it cannot be read."""
    try:
        if sys.platform == "win32":
            status = _MemoryStatus()
            status.length = ctypes.sizeof(_MemoryStatus)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return None
            return int(status.total_physical) or None
        return int(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")) or None
    except (AttributeError, OSError, ValueError):
        return None


def default_working_bytes() -> int:
    """Return the smaller of 40% of physical memory and 8 GiB (1 GiB when unknown)."""
    total = physical_memory_bytes()
    if total is None:
        return FALLBACK_WORKING_BYTES
    return max(1, min(MAX_DEFAULT_WORKING_BYTES, int(total * MEMORY_FRACTION)))


def cpu_workers() -> int:
    """Return the render thread limit: ``ASTROMOSAIC_RENDER_WORKERS``, else the usable CPUs up to 8."""
    setting = os.environ.get(WORKERS_ENV, "").strip()
    if setting:
        try:
            count = int(setting)
        except ValueError:
            raise ValueError(f"{WORKERS_ENV} must be a positive integer.") from None
        if count < 1:
            raise ValueError(f"{WORKERS_ENV} must be a positive integer.")
        return count
    return min(MAX_DEFAULT_WORKERS, os.process_cpu_count() or 1)


def lower_process_priority() -> None:
    """Let other programs and windows run first; a failure changes nothing."""
    try:
        if sys.platform == "win32":
            kernel = ctypes.WinDLL("kernel32")
            kernel.GetCurrentProcess.restype = ctypes.c_void_p
            kernel.SetPriorityClass.argtypes = (ctypes.c_void_p, ctypes.c_ulong)
            kernel.SetPriorityClass(kernel.GetCurrentProcess(), 0x4000)  # below normal
        else:
            os.nice(5)
    except (AttributeError, OSError):
        pass
