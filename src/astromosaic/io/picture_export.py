"""Write a photo mosaic as an atomic PNG or JPEG file.

Neither format can take tiles in any order, so the tiles go to a temporary raster beside
the output, and the finished raster is encoded from there.
"""

import os
import struct
import zlib
from collections import deque
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from importlib.resources import files
from pathlib import Path
from shutil import disk_usage
from tempfile import TemporaryFile
from typing import IO

import numpy as np

from astromosaic.io.atomic import atomic_binary_file
from astromosaic.io.output_format import PhotoEncoding, photo_format
from astromosaic.io.output_size import check_photo_sides, raster_bytes
from astromosaic.io.raster import RasterMosaicWriter

_STRIP_BYTES = 4 * 1024**2
_MAX_WORKERS = 8
_LEVEL = 4
_LIMIT_ERROR = "The {} photo exceeds the configured output byte limit."


@contextmanager
def open_picture(
    path: Path,
    width: int,
    height: int,
    encoding: PhotoEncoding,
    max_output_bytes: int,
    *,
    publish_check: Callable[[], None] | None = None,
) -> Iterator[RasterMosaicWriter]:
    path = path.absolute()
    name = encoding.format_name
    if name not in ("PNG", "JPEG") or photo_format(path) != name:
        raise ValueError(f"The {name} output path has the suffix of another format.")
    if min(width, height) < 1 or max(width, height) >= 2**31:
        raise ValueError(f"The mosaic dimensions exceed the supported {name} range.")
    check_photo_sides(encoding, width, height)
    size = raster_bytes(name, width, height, 3, photo=encoding)
    if 2 * size > disk_usage(path.parent).free:  # the raster, and at worst as much again
        raise OSError(f"There is insufficient disk space for the {name} photo.")
    check = publish_check if publish_check is not None else lambda: None
    dtype = ">u2" if encoding.bit_depth == 16 else "u1"
    with (
        atomic_binary_file(path, publish_check=publish_check) as stream,
        TemporaryFile(dir=path.parent, prefix=".astromosaic-", suffix=".part") as raster,
    ):
        raster.truncate(size)
        yield RasterMosaicWriter(raster, width, 0, None, dtype, alpha=encoding.alpha)
        raster.flush()
        if name == "PNG":
            _encode_png(raster, stream, width, height, encoding, max_output_bytes, check)
        else:
            _encode_jpeg(raster, stream, width, height, encoding, max_output_bytes, check)


def _profile() -> bytes:
    return files("astromosaic.io").joinpath("sRGB2014.icc").read_bytes()


def _chunk(kind: bytes, data: bytes) -> bytes:
    checksum = zlib.crc32(data, zlib.crc32(kind))
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", checksum)


def _deflate(rows: bytes, last: bool) -> bytes:
    """One strip as part of a longer raw deflate stream."""
    packer = zlib.compressobj(_LEVEL, zlib.DEFLATED, -zlib.MAX_WBITS)
    return packer.compress(rows) + packer.flush(zlib.Z_FINISH if last else zlib.Z_SYNC_FLUSH)


def _encode_png(
    raster: IO[bytes], stream: IO[bytes], width: int, height: int, encoding: PhotoEncoding,
    max_output_bytes: int, check: Callable[[], None],
) -> None:
    pixel = (4 if encoding.alpha else 3) * encoding.bit_depth // 8
    line = width * pixel
    strip = max(1, _STRIP_BYTES // line)
    written = 0

    def put(data: bytes) -> None:
        nonlocal written
        written += len(data)
        if written > max_output_bytes:
            raise ValueError(_LIMIT_ERROR.format("PNG"))
        stream.write(data)

    color = 6 if encoding.alpha else 2
    put(b"\x89PNG\r\n\x1a\n")
    put(_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, encoding.bit_depth, color, 0, 0, 0)))
    put(_chunk(b"iCCP", b"sRGB\0\0" + zlib.compress(_profile())))
    checksum = zlib.adler32(b"")
    workers = min(_MAX_WORKERS, os.cpu_count() or 1)
    pending: deque[Future[bytes]] = deque()
    put(_chunk(b"IDAT", b"\x78\x5e"))  # the zlib header; the strips are one deflate stream
    raster.seek(0)
    pool = ThreadPoolExecutor(workers)
    try:
        for top in range(0, height, strip):
            check()
            count = min(strip, height - top)
            source = np.frombuffer(raster.read(count * line), np.uint8).reshape(count, line)
            rows = np.empty((count, line + 1), np.uint8)
            rows[:, 0] = 1  # the Sub filter: each byte less that of the pixel on its left
            rows[:, 1 : 1 + pixel] = source[:, :pixel]
            np.subtract(source[:, pixel:], source[:, :-pixel], out=rows[:, 1 + pixel :])
            filtered = rows.tobytes()
            checksum = zlib.adler32(filtered, checksum)
            pending.append(pool.submit(_deflate, filtered, top + count == height))
            if len(pending) > 2 * workers:
                put(_chunk(b"IDAT", pending.popleft().result()))
        while pending:
            check()
            put(_chunk(b"IDAT", pending.popleft().result()))
    finally:
        pool.shutdown(cancel_futures=True)
    put(_chunk(b"IDAT", struct.pack(">I", checksum)))
    put(_chunk(b"IEND", b""))


def _encode_jpeg(
    raster: IO[bytes], stream: IO[bytes], width: int, height: int, encoding: PhotoEncoding,
    max_output_bytes: int, check: Callable[[], None],
) -> None:
    from imagecodecs import jpeg8_encode

    check()
    # The encoder reads the mapped rows in order, so only the result is held in memory.
    pixels = np.memmap(raster, np.uint8, "r", shape=(height, width, 3))
    try:
        data = jpeg8_encode(
            pixels, level=encoding.quality, subsampling="444", iccprofile=_profile()
        )
    finally:
        del pixels  # Windows cannot delete a mapped file
    check()
    if len(data) > max_output_bytes:
        raise ValueError(_LIMIT_ERROR.format("JPEG"))
    stream.write(data)
