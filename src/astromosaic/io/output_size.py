"""File size of a mosaic export, known before its destination is chosen."""

from astromosaic.io.output_format import JPEG_MAX_SIDE, OutputFormatName, PhotoEncoding


def raster_bytes(
    format_name: OutputFormatName,
    width: int,
    height: int,
    channels: int,
    *,
    layers: bool = False,
    halpha: bool = False,
    photo: PhotoEncoding | None = None,
) -> int:
    """Uncompressed bytes of the pixel, coverage and layer rasters."""
    pixels = width * height
    if photo is None:
        return pixels * (4 * channels + 1 + int(layers))
    if format_name != photo.format_name:
        raise ValueError(f"Expected {photo.format_name} photo settings for a {format_name} file.")
    sample = photo.bit_depth // 8
    if format_name == "FITS":
        # The linear picture, the coverage, the UInt16 display picture, and for a
        # composition the layer codes and the float32 ground weight. H-alpha light is float32.
        extras = 5 * int(layers) + 4 * int(halpha)
        return pixels * (channels * sample + 1 + 2 * channels + extras)
    if layers:
        raise ValueError("Only a FITS photo stores the layer rasters.")
    coverage = 0 if photo.alpha or format_name != "TIFF" else 1
    return pixels * (sample * (channels + int(photo.alpha)) + coverage)


def minimum_output_bytes(
    format_name: OutputFormatName,
    width: int,
    height: int,
    channels: int,
    *,
    layers: bool = False,
    halpha: bool = False,
    photo: PhotoEncoding | None = None,
) -> int:
    """The size that the file certainly exceeds.

    Headers, metadata and block padding add a few KiB to the rasters. The size of a
    compressed file is not known in advance, so its minimum is zero. The writers check the
    exact size against the output limit.
    """
    size = raster_bytes(
        format_name, width, height, channels, layers=layers, halpha=halpha, photo=photo
    )
    return 0 if format_name in ("PNG", "JPEG") else size


def photo_output_limit(
    limit: int, photo: PhotoEncoding, *, layers: bool = False, halpha: bool = False
) -> int:
    """The output limit of a photo whose pixels take more bytes than the default TIFF's.

    The project's limit guards against an unintended grid. A grid that it accepts as the
    default photo TIFF (eight bytes per pixel) is also accepted in every other encoding.
    """
    pixel = raster_bytes(photo.format_name, 1, 1, 3, layers=layers, halpha=halpha, photo=photo)
    return limit * max(8, pixel) // 8


def check_photo_sides(photo: PhotoEncoding, width: int, height: int) -> None:
    if photo.format_name == "JPEG" and max(width, height) > JPEG_MAX_SIDE:
        raise ValueError(
            f"A JPEG side holds at most {JPEG_MAX_SIDE:,} pixels; this photo has "
            f"{width:,} x {height:,}. Use another format, a crop or a coarser scale."
        )
