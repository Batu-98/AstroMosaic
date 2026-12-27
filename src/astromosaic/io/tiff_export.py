"""Write an atomic TIFF mosaic with embedded WCS and coverage."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from importlib.resources import files
from pathlib import Path
from shutil import disk_usage

from astropy.io import fits
from tifffile import EXTRASAMPLE, TiffWriter

from astromosaic.io import TIFF_SUFFIXES
from astromosaic.io.atomic import atomic_binary_file
from astromosaic.io.output_format import PhotoEncoding
from astromosaic.io.output_size import minimum_output_bytes
from astromosaic.io.raster import RasterMosaicWriter
from astromosaic.io.tiff import COMPOSITION_VERSION, DESCRIPTION_LIMIT, DESCRIPTION_VERSION


@contextmanager
def open_tiff_mosaic(
    path: Path,
    width: int,
    height: int,
    channels: int,
    header: fits.Header,
    max_output_bytes: int,
    *,
    layers: bool = False,
    photo: PhotoEncoding | None = None,
    publish_check: Callable[[], None] | None = None,
) -> Iterator[RasterMosaicWriter]:
    path = path.absolute()
    if path.suffix.lower() not in TIFF_SUFFIXES:
        raise ValueError("The TIFF output path must end in .tif or .tiff.")
    if channels not in (1, 3):
        raise ValueError("Expected mono or RGB channels for TIFF export.")
    if photo is not None and (channels != 3 or layers):
        raise ValueError("Photo TIFF export requires a three-channel sky layer.")
    if min(width, height) < 1 or max(width, height) >= 2**32:
        raise ValueError("The mosaic dimensions exceed the supported TIFF range.")
    description = (COMPOSITION_VERSION if layers else DESCRIPTION_VERSION) + header.tostring(
        sep="\n", padding=False
    )
    if len(description) > DESCRIPTION_LIMIT:
        raise ValueError("The TIFF mosaic metadata exceeds its size limit.")
    profile = files("astromosaic.io").joinpath("sRGB2014.icc").read_bytes() if photo else None
    alpha = photo is not None and photo.alpha
    subimages = 0 if alpha else 1 + int(layers)
    stored_samples = channels + int(alpha)
    depth = 32 if photo is None else photo.bit_depth
    dtype = "float32" if depth == 32 else f"uint{depth}"
    raster_bytes = minimum_output_bytes("TIFF", width, height, channels, layers=layers, photo=photo)
    minimum_bytes = raster_bytes + len(description) + (len(profile) if profile else 0)
    if minimum_bytes > max_output_bytes:
        raise ValueError("The TIFF mosaic exceeds the configured output byte limit.")
    free = disk_usage(path.parent).free
    if minimum_bytes > free:
        raise OSError("There is insufficient disk space for the TIFF mosaic.")

    rgb = channels == 3
    shape = (height, width, stored_samples) if rgb else (height, width)
    bigtiff = minimum_bytes >= 2**32 - 4096
    with atomic_binary_file(path, publish_check=publish_check) as stream:
        # The writer reserves the rasters on disk and returns their byte offsets.
        with TiffWriter(stream, byteorder="<", bigtiff=bigtiff) as tiff:
            pixels = tiff.write(
                None,
                shape=shape,
                dtype=dtype,
                photometric="rgb" if rgb else "minisblack",
                planarconfig="contig" if rgb else None,
                extrasamples=(EXTRASAMPLE.ASSOCALPHA,) if alpha else None,
                metadata=None,
                description=description,
                iccprofile=profile,
                subifds=subimages,
                returnoffset=True,
            )
            offsets = []
            for _ in range(subimages):
                raster = tiff.write(
                    None,
                    shape=(height, width),
                    dtype="uint8",
                    photometric="minisblack",
                    metadata=None,
                    returnoffset=True,
                )
                if raster is None:
                    raise RuntimeError("Could not reserve contiguous TIFF mask rasters.")
                offsets.append(raster[0])
        if pixels is None:
            raise RuntimeError("Could not reserve a contiguous TIFF image raster.")
        size = stream.seek(0, 2)
        if size > max_output_bytes:
            raise ValueError("The TIFF mosaic exceeds the configured output byte limit.")
        if size > free:
            raise OSError("There is insufficient disk space for the TIFF mosaic.")
        yield RasterMosaicWriter(
            stream,
            width,
            pixels[0],
            offsets[0] if offsets else None,
            f"<{'f' if depth == 32 else 'u'}{depth // 8}",
            offsets[1] if layers else None,
            alpha=alpha,
        )
