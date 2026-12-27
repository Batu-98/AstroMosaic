"""Machine-scaled defaults for working memory and render workers."""

import ctypes
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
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


def available_memory_bytes() -> int | None:
    """Return the physical memory that is free now, or ``None`` when it cannot be read."""
    try:
        if sys.platform == "win32":
            status = _MemoryStatus()
            status.length = ctypes.sizeof(_MemoryStatus)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return None
            return int(status.available_physical)
        return int(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_AVPHYS_PAGES"))
    except (AttributeError, OSError, ValueError):
        return None


class _CpuSet(ctypes.Structure):
    """SYSTEM_CPU_SET_INFORMATION of Windows, for one logical processor."""

    _fields_ = [
        ("size", ctypes.c_uint32),
        ("type", ctypes.c_uint32),
        ("id", ctypes.c_uint32),
        ("group", ctypes.c_uint16),
        ("logical_processor", ctypes.c_uint8),
        ("core", ctypes.c_uint8),
        ("last_level_cache", ctypes.c_uint8),
        ("numa_node", ctypes.c_uint8),
        ("efficiency_class", ctypes.c_uint8),
        ("flags", ctypes.c_uint8),
        ("scheduling_class", ctypes.c_uint32),
        ("allocation_tag", ctypes.c_uint64),
    ]


@cache
def performance_cpu_sets() -> tuple[int, ...]:
    """The CPU set IDs of the logical processors on performance cores.

    Empty when all cores are of one kind and when Windows does not tell.
    """
    if sys.platform != "win32":
        return ()
    try:
        kernel = ctypes.WinDLL("kernel32")
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        query = kernel.GetSystemCpuSetInformation
        query.argtypes = (
            ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong), ctypes.c_void_p,
            ctypes.c_ulong,
        )
        process, length = kernel.GetCurrentProcess(), ctypes.c_ulong()
        query(None, 0, ctypes.byref(length), process, 0)
        buffer = ctypes.create_string_buffer(length.value)
        if not length.value or not query(buffer, length, ctypes.byref(length), process, 0):
            return ()
    except (AttributeError, OSError):
        return ()
    found, offset = [], 0
    while offset + ctypes.sizeof(_CpuSet) <= length.value:
        entry = _CpuSet.from_buffer_copy(buffer, offset)
        if entry.size < ctypes.sizeof(_CpuSet):
            return ()
        if entry.type == 0:  # CpuSetInformation
            found.append((entry.efficiency_class, entry.id))
        offset += entry.size
    kinds = {kind for kind, _ in found}
    return tuple(number for kind, number in found if kind == max(kinds)) if len(kinds) > 1 else ()


def performance_workers() -> int:
    """The thread limit of work that scales past `cpu_workers`.

    That is ``ASTROMOSAIC_RENDER_WORKERS``, else the logical processors of the performance
    cores, or all usable ones when the cores are of one kind.
    """
    if os.environ.get(WORKERS_ENV, "").strip():
        return cpu_workers()
    usable = os.process_cpu_count() or 1
    return min(usable, len(performance_cpu_sets()) or usable)


def prefer_performance_cores() -> None:
    """Keep this process on the performance cores, if there are any; a failure changes nothing."""
    sets = performance_cpu_sets()
    if not sets or sys.platform != "win32":
        return
    try:
        kernel = ctypes.WinDLL("kernel32")
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        kernel.SetProcessDefaultCpuSets.argtypes = (
            ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong), ctypes.c_ulong,
        )
        kernel.SetProcessDefaultCpuSets(
            kernel.GetCurrentProcess(), (ctypes.c_ulong * len(sets))(*sets), len(sets)
        )
    except (AttributeError, OSError):
        pass


@contextmanager
def on_performance_cores(prefer: bool = True) -> Iterator[None]:
    """Let the calling thread prefer the performance cores inside the block."""
    if prefer:
        prefer_performance_cores_here()
    try:
        yield
    finally:
        if prefer:
            prefer_performance_cores_here(False)


def prefer_performance_cores_here(prefer: bool = True) -> None:
    """The same for the calling thread alone; ``prefer=False`` lifts it.

    Windows gives the threads of a program in the background mostly efficiency cores, which
    took twice as long for an export.
    """
    sets = performance_cpu_sets()
    if not sets or sys.platform != "win32":
        return
    try:
        kernel = ctypes.WinDLL("kernel32")
        kernel.GetCurrentThread.restype = ctypes.c_void_p
        kernel.SetThreadSelectedCpuSets.argtypes = (
            ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong), ctypes.c_ulong,
        )
        ids = (ctypes.c_ulong * len(sets))(*sets) if prefer else None
        kernel.SetThreadSelectedCpuSets(kernel.GetCurrentThread(), ids, len(sets) if prefer else 0)
    except (AttributeError, OSError):
        pass
