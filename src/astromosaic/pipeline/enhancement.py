"""Panel enhancement through the user's RC Astro CLI (stage R9).

The enhancement works on the raw full-frame source, the reader that ``open_panel`` yields
without a sky or ground selection, so photo profiles, EV and tonal corrections still apply
afterwards and changing them never reruns RC Astro. One run:

1. reads the panel in strips into a temporary float32 TIFF, mapping the samples into
   [0, 1] with one invertible affine map, because the CLI rescales values outside that range
   and clamps negatives;
2. runs BlurXTerminator, blends its result with the input through a smoothed sky weight,
   then runs NoiseXTerminator;
3. inverts the map, keeps the original samples and validity outside the valid area, and
   stores the result in a rebuildable per-user cache entry.

The original files never change. AstroMosaic only calls the user's own licensed CLI.
"""

from __future__ import annotations

import gc
import json
import os
import shutil
import time
import traceback
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from hashlib import sha256
from pathlib import Path
from typing import Any, Literal, Protocol

import numpy as np
import tifffile
from astropy.io.fits import Header
from numpy.typing import NDArray
from scipy.ndimage import gaussian_filter

from astromosaic.core import PanelDescriptor, Region, SourceFingerprint, Tile
from astromosaic.core.job import DEFAULT_JOB_CONTEXT, JobContext
from astromosaic.external.rc_astro import RcAstroSetup, RunResult, run_product
from astromosaic.io import PanelSource
from astromosaic.io.tiff_metadata import TiffPhotoMetadata

ADAPTER_TAG = "rc-astro-enhance-v1"
PROVENANCE_PREFIX = "rc-astro:"
DEFAULT_LIMIT_BYTES = 20 * 1024**3
DEFAULT_READ_BYTES = 24 * 1024**2
DEFAULT_SKY_FEATHER_PX = 8.0  # source pixels; softens the coarse mask cells at the horizon
CACHE_ENV = "ASTROMOSAIC_ENHANCEMENT_CACHE"
LIMIT_ENV = "ASTROMOSAIC_ENHANCEMENT_CACHE_GIB"
_ENTRY_FILE = "entry.json"
_PIXELS_FILE = "pixels.npy"
_VALID_FILE = "valid.npy"
_STALE_PART_SECONDS = 24 * 3600
_MEDIAN_SAMPLES = 1_000_000

Product = Literal["bxt", "nxt"]


class ProductRunner(Protocol):
    def __call__(
        self,
        setup: RcAstroSetup,
        product: str,
        input_path: Path,
        output_path: Path,
        *,
        options: Mapping[str, float | int | bool] | None = None,
        device: str | None = None,
        context: JobContext = DEFAULT_JOB_CONTEXT,
    ) -> RunResult: ...


@dataclass(frozen=True, slots=True)
class BxtSettings:
    # Defaults chosen by the owner: sharpening on (2026-12-23) at 0.25 (2026-12-19).
    correct_only: bool = False
    sharpen_stars: float = 0.25
    adjust_star_halos: float = 0.25
    sharpen_nonstellar: float = 0.25
    auto_nonstellar_radius: bool = True
    sky_only: bool = True

    def options(self) -> dict[str, float | int | bool]:
        """CLI options; the CLI flag names, without dashes."""
        if self.correct_only:
            return {"correct-only": True}
        return {
            "sharpen-stars": self.sharpen_stars,
            "adjust-star-halos": self.adjust_star_halos,
            "sharpen-nonstellar": self.sharpen_nonstellar,
            "auto-nonstellar-radius": self.auto_nonstellar_radius,
        }


@dataclass(frozen=True, slots=True)
class NxtSettings:
    # Defaults chosen by the owner on 2026-12-19: intensity 0.6, separate color 0.9.
    denoise: float = 0.6
    denoise_color: float | None = 0.9  # None: one strength for intensity and color
    iterations: int = 2

    def options(self) -> dict[str, float | int | bool]:
        """One ``denoise`` strength, or separate intensity and color strengths.

        The CLI refuses ``denoise`` together with ``denoise-color``: both control the color
        band, so a separate color strength goes with ``denoise-intensity``.
        """
        if self.denoise_color is None:
            return {"denoise": self.denoise, "iterations": self.iterations}
        return {
            "denoise-intensity": self.denoise,
            "denoise-color": self.denoise_color,
            "iterations": self.iterations,
        }


@dataclass(frozen=True, slots=True)
class EnhancementSettings:
    bxt: BxtSettings | None = field(default_factory=BxtSettings)
    nxt: NxtSettings | None = field(default_factory=NxtSettings)

    @property
    def products(self) -> tuple[Product, ...]:
        """The products in run order: BXT on the input, NXT on BXT's blended result."""
        order: list[Product] = []
        if self.bxt is not None:
            order.append("bxt")
        if self.nxt is not None:
            order.append("nxt")
        return tuple(order)

    def canonical(self) -> str:
        """Stable text of every setting that changes the enhanced pixels."""
        return json.dumps(
            {
                "bxt": asdict(self.bxt) if self.bxt is not None else None,
                "nxt": asdict(self.nxt) if self.nxt is not None else None,
            },
            sort_keys=True,
        )


def _unit(name: str, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not 0 <= value <= 1:
        raise ValueError(f"The {name} strength must be a number from 0 to 1.")
    return float(value)


def _flag(name: str, value: object) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"The {name} setting must be true or false.")
    return value


def settings_from_json(value: object) -> EnhancementSettings:
    """Enhancement settings from their manifest object, with every value checked."""
    if not isinstance(value, dict):
        raise ValueError("Expected the enhancement settings object.")
    bxt = value.get("bxt")
    nxt = value.get("nxt")
    if bxt is not None:
        if not isinstance(bxt, dict):
            raise ValueError("Expected the BlurXTerminator settings object.")
        bxt = BxtSettings(
            correct_only=_flag("correct-only", bxt["correct_only"]),
            sharpen_stars=_unit("star sharpening", bxt["sharpen_stars"]),
            adjust_star_halos=_unit("star halo", bxt["adjust_star_halos"]),
            sharpen_nonstellar=_unit("nonstellar sharpening", bxt["sharpen_nonstellar"]),
            auto_nonstellar_radius=_flag("automatic PSF", bxt["auto_nonstellar_radius"]),
            sky_only=_flag("sky-only", bxt["sky_only"]),
        )
    if nxt is not None:
        if not isinstance(nxt, dict):
            raise ValueError("Expected the NoiseXTerminator settings object.")
        color = nxt["denoise_color"]
        iterations = nxt["iterations"]
        if (
            isinstance(iterations, bool)
            or not isinstance(iterations, int)
            or not (1 <= iterations <= 5)
        ):
            raise ValueError("The NoiseXTerminator iterations must be a whole number from 1 to 5.")
        nxt = NxtSettings(
            denoise=_unit("denoise", nxt["denoise"]),
            denoise_color=None if color is None else _unit("color denoise", color),
            iterations=iterations,
        )
    return EnhancementSettings(bxt, nxt)


@dataclass(frozen=True, slots=True)
class EnhancementTools:
    """The CLI and model versions a project's entries were last built with.

    The project records them when it builds entries, so entry keys and the alignment's
    sources key come from the manifest alone, without starting the CLI.
    """

    cli_version: str
    ml_versions: tuple[tuple[str, float], ...]  # (product, mlVersion), sorted by product

    def versions(self) -> dict[str, float]:
        return dict(self.ml_versions)

    def to_json(self) -> dict[str, object]:
        return {"cli_version": self.cli_version, "ml_versions": self.versions()}

    @classmethod
    def from_json(cls, value: object) -> EnhancementTools:
        if not isinstance(value, dict):
            raise ValueError("Expected the RC Astro tool versions object.")
        cli, models = value["cli_version"], value["ml_versions"]
        if not isinstance(cli, str) or not cli or not isinstance(models, dict):
            raise ValueError("Invalid RC Astro tool versions.")
        pairs = []
        for product, ml in models.items():
            if (
                product not in ("bxt", "nxt")
                or isinstance(ml, bool)
                or not isinstance(ml, int | float)
            ):
                raise ValueError("Invalid RC Astro model version.")
            pairs.append((product, float(ml)))
        return cls(cli, tuple(sorted(pairs)))


@dataclass(frozen=True, slots=True)
class ProjectEnhancement:
    """The project's enhancement block (manifest version 21). Off by default."""

    enabled: bool = False
    settings: EnhancementSettings = field(default_factory=EnhancementSettings)
    tools: EnhancementTools | None = None

    @property
    def is_default(self) -> bool:
        return self == ProjectEnhancement()

    def alignment_token(self) -> str:
        """What an enhanced panel adds to the alignment's sources key.

        Settings and recorded tool versions only: no CLI probe and no mask, so editing a
        mask does not make the alignment stale, while new settings or rebuilt entries do.
        """
        tools = self.tools.to_json() if self.tools is not None else None
        text = json.dumps({"settings": self.settings.canonical(), "tools": tools}, sort_keys=True)
        return sha256(text.encode("utf-8")).hexdigest()[:32]


@dataclass(frozen=True, slots=True)
class ValueMap:
    """``mapped = (x - lo) / (hi - lo)``; [0, 1] data passes unchanged."""

    lo: float
    hi: float

    def forward(self, pixels: NDArray[np.floating]) -> NDArray[np.float32]:
        return ((pixels - self.lo) / (self.hi - self.lo)).astype(np.float32, copy=False)

    def inverse(self, pixels: NDArray[np.floating]) -> NDArray[np.float32]:
        return (pixels * (self.hi - self.lo) + self.lo).astype(np.float32, copy=False)


def value_map(minimum: float, maximum: float) -> ValueMap:
    """The map for valid samples between ``minimum`` and ``maximum``.

    The range always includes [0, 1], so data already inside it is not rescaled and the
    CLI never sees a value it would rescale or clamp.
    """
    if not (np.isfinite(minimum) and np.isfinite(maximum)):
        raise ValueError("The panel has no finite valid samples to enhance.")
    return ValueMap(min(0.0, float(minimum)), max(1.0, float(maximum)))


def sky_weight(
    ground: NDArray[np.bool_], sigma: float = DEFAULT_SKY_FEATHER_PX
) -> NDArray[np.float32]:
    """1 well inside the sky, 0 well inside the ground, smoothed across the horizon."""
    if sigma <= 0:
        return (~ground).astype(np.float32)
    alpha = gaussian_filter(ground.astype(np.float32), sigma, mode="nearest", truncate=3.0)
    return np.asarray(1.0 - np.clip(alpha, 0.0, 1.0), dtype=np.float32)


def blend(
    before: NDArray[np.float32], after: NDArray[np.float32], weight: NDArray[np.float32]
) -> NDArray[np.float32]:
    """``weight * after + (1 - weight) * before``; ``weight`` is YX."""
    w = weight if before.ndim == 2 else weight[..., None]
    return np.asarray(before + w * (after - before), dtype=np.float32)


def entry_key(
    path: Path,
    descriptor: PanelDescriptor,
    *,
    settings: EnhancementSettings,
    cli_version: str,
    ml_versions: Mapping[str, float],
    ground_fingerprint: str | None,
    raw_settings: str | None = None,
) -> str:
    """The cache entry of one source, its enhancement settings, tool and model versions.

    ``ground_fingerprint`` identifies the ground mask that limited BXT; ``None`` when BXT ran
    on the whole frame (or not at all). ``raw_settings`` describes the development and white
    balance of a camera RAW panel.
    """
    identity: dict[str, object] = dict(
        tag=ADAPTER_TAG,
        path=str(path.resolve()).lower() if os.name == "nt" else str(path.resolve()),
        size_bytes=descriptor.fingerprint.size_bytes,
        modified_ns=descriptor.fingerprint.modified_ns,
        width=descriptor.width,
        height=descriptor.height,
        channel_layout=descriptor.channel_layout,
        settings=settings.canonical(),
        cli_version=cli_version,
        ml_versions={key: float(ml_versions[key]) for key in settings.products},
        ground=ground_fingerprint,
    )
    if raw_settings is not None:
        identity["raw"] = raw_settings
    return sha256(json.dumps(identity, sort_keys=True).encode("utf-8")).hexdigest()[:32]


@dataclass(frozen=True, slots=True)
class EnhancementRecord:
    key: str
    width: int
    height: int
    channels: int
    lo: float
    hi: float
    products: tuple[str, ...]
    settings: str
    cli_version: str
    ml_versions: Mapping[str, float]
    seconds: Mapping[str, float]
    warnings: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class EnhancedRaster:
    record: EnhancementRecord
    pixels: NDArray[np.float32]  # read-only memory map, YX or YXC
    valid: NDArray[np.bool_]  # read-only memory map, YX

    def wrap(self, source: PanelSource) -> PanelSource:
        """``source`` with its pixels served from this entry; for ``open_panel``."""
        return EnhancedPanelSource(source, self)

    def __reduce__(self) -> tuple[Callable[..., EnhancedRaster], tuple[Any, ...]]:
        """Another process opens the entry's files itself instead of receiving its pixels."""
        pixels, valid = self.pixels, self.valid
        if isinstance(pixels, np.memmap) and isinstance(valid, np.memmap):
            if pixels.filename is not None and valid.filename is not None:
                return _open_raster, (self.record, str(pixels.filename), str(valid.filename))
        return EnhancedRaster, (self.record, np.asarray(pixels), np.asarray(valid))


def _open_raster(record: EnhancementRecord, pixels: str, valid: str) -> EnhancedRaster:
    return EnhancedRaster(record, np.load(pixels, mmap_mode="r"), np.load(valid, mmap_mode="r"))


class EnhancementCache:
    """A folder of enhanced panels, one folder per entry key, trimmed least recently used."""

    def __init__(self, root: Path, limit_bytes: int = DEFAULT_LIMIT_BYTES) -> None:
        self.root = root
        self.limit_bytes = limit_bytes

    def entry(self, key: str) -> Path:
        return self.root / key

    def is_complete(self, key: str) -> bool:
        return _read_record(self.entry(key)) is not None

    def open(self, key: str) -> EnhancedRaster | None:
        """The stored entry, or ``None`` when it is missing or incomplete; marks it used."""
        folder = self.entry(key)
        record = _read_record(folder)
        if record is None:
            return None
        pixels = np.load(folder / _PIXELS_FILE, mmap_mode="r")
        valid = np.load(folder / _VALID_FILE, mmap_mode="r")
        os.utime(folder / _ENTRY_FILE)
        return EnhancedRaster(record, pixels, valid)

    def size_bytes(self) -> int:
        if not self.root.is_dir():
            return 0
        return sum(path.stat().st_size for path in self.root.rglob("*") if path.is_file())

    def trim(self, keep: frozenset[str] = frozenset()) -> int:
        """Delete least recently used entries until the cache fits its limit; returns the size."""
        if not self.root.is_dir():
            return 0
        now = time.time()
        entries: list[tuple[float, Path, int]] = []
        for folder in self.root.iterdir():
            if not folder.is_dir():
                continue
            if folder.name.endswith(".part"):
                if now - folder.stat().st_mtime > _STALE_PART_SECONDS:
                    shutil.rmtree(folder, ignore_errors=True)
                continue
            marker = folder / _ENTRY_FILE
            if not marker.exists():
                shutil.rmtree(folder, ignore_errors=True)
                continue
            size = sum(path.stat().st_size for path in folder.rglob("*") if path.is_file())
            entries.append((marker.stat().st_mtime, folder, size))
        total = sum(size for _, _, size in entries)
        for _, folder, size in sorted(entries, key=lambda item: item[0]):
            if total <= self.limit_bytes:
                break
            if folder.name in keep:
                continue
            # Rename first: on Windows an entry a reader has memory-mapped cannot be moved,
            # so it is skipped whole instead of losing its entry file and keeping its pixels.
            doomed = folder.with_name(f"{folder.name}.{uuid.uuid4().hex}.part")
            try:
                folder.rename(doomed)
            except OSError:
                continue
            total -= size
            shutil.rmtree(doomed, ignore_errors=True)
        return total


def default_enhancement_cache() -> EnhancementCache | None:
    """The per-user enhancement cache beside the decode cache, or ``None`` when turned off.

    ``ASTROMOSAIC_ENHANCEMENT_CACHE`` selects another folder, or ``off``;
    ``ASTROMOSAIC_ENHANCEMENT_CACHE_GIB`` sets the disk limit (20 GiB).
    """
    setting = os.environ.get(CACHE_ENV, "").strip()
    if setting.lower() in {"off", "0", "false", "no"}:
        return None
    if setting:
        root = Path(setting)
    elif os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        root = Path(os.environ["LOCALAPPDATA"]) / "AstroMosaic" / "cache" / "enhancement"
    else:
        root = Path.home() / ".cache" / "astromosaic" / "enhancement"
    limit = DEFAULT_LIMIT_BYTES
    if os.environ.get(LIMIT_ENV):
        try:
            limit = max(0, int(float(os.environ[LIMIT_ENV]) * 1024**3))
        except ValueError as error:
            raise ValueError(f"{LIMIT_ENV} must be a number of GiB.") from error
    return EnhancementCache(root, limit)


PROGRESS_SCALE = 1000


def sub_context(
    context: JobContext, start: float, span: float, *, stage_prefix: str | None = None
) -> JobContext:
    """A context whose progress fills ``[start, start + span]`` of the parent's whole run.

    The parent receives progress on one scale of ``PROGRESS_SCALE`` units, so nested steps
    (panels, then products within a panel) advance one bar instead of restarting it.
    Stages get ``stage_prefix`` in front when given.
    """
    parent_progress = context.on_progress
    parent_stage = context.on_stage

    def progress(done: int, total: int) -> None:
        if parent_progress is None or total <= 0:
            return
        fraction = start + span * min(max(done / total, 0.0), 1.0)
        parent_progress(round(PROGRESS_SCALE * fraction), PROGRESS_SCALE)

    def stage(text: str) -> None:
        if parent_stage is not None:
            parent_stage(f"{stage_prefix} · {text}" if stage_prefix else text)

    return JobContext(
        is_cancelled=context.is_cancelled,
        on_progress=progress if parent_progress is not None else None,
        checkpoint=context.checkpoint,
        on_cleanup=context.on_cleanup,
        on_stage=stage if parent_stage is not None else None,
    )


def enhance_panel(
    source: PanelSource,
    *,
    key: str,
    cache: EnhancementCache,
    settings: EnhancementSettings,
    setup: RcAstroSetup,
    ml_versions: Mapping[str, float],
    linear: bool,
    ground: Callable[[Region], NDArray[np.bool_]] | None = None,
    sky_feather_px: float = DEFAULT_SKY_FEATHER_PX,
    device: str | None = None,
    read_bytes: int = DEFAULT_READ_BYTES,
    runner: ProductRunner = run_product,
    context: JobContext = DEFAULT_JOB_CONTEXT,
) -> EnhancedRaster:
    """Build (or reuse) the cache entry ``key`` for ``source``.

    ``source`` is the raw full-frame reader. ``linear`` says whether its samples are linear;
    BXT needs linear data and is refused otherwise. ``ground`` returns the ground pixels of a
    region; with ``settings.bxt.sky_only`` BXT then applies to the sky only. A failed or
    cancelled run leaves no entry and no temporary files.
    """
    products = settings.products
    if not products:
        raise ValueError("No RC Astro product is enabled.")
    if "bxt" in products and not linear:
        raise ValueError("BlurXTerminator needs linear samples; this panel is display-encoded.")
    existing = cache.open(key)
    if existing is not None:
        return existing
    descriptor = source.descriptor
    width, height = descriptor.width, descriptor.height
    channels = 1 if descriptor.channel_layout == "mono" else 3
    strips = _strips(source, width, height, read_bytes)

    cache.root.mkdir(parents=True, exist_ok=True)
    part = cache.root / f"{key}.{uuid.uuid4().hex[:8]}.part"
    part.mkdir()
    try:
        shape: tuple[int, ...] = (height, width) if channels == 1 else (height, width, channels)
        pixels = np.lib.format.open_memmap(part / _PIXELS_FILE, "w+", np.float32, shape)
        valid = np.lib.format.open_memmap(part / _VALID_FILE, "w+", np.bool_, (height, width))
        minimum, maximum, fill = _read_source(source, strips, pixels, valid, context)
        mapping = value_map(minimum, maximum)

        work = part / "work"
        work.mkdir()
        current = work / "input.tif"
        _write_mapped(current, pixels, valid, mapping, fill, strips, channels, context)

        seconds: dict[str, float] = {}
        warnings: list[str] = []
        for position, product in enumerate(products):
            chosen = settings.bxt if product == "bxt" else settings.nxt
            options = chosen.options() if chosen is not None else {}
            output = work / f"{product}.tif"
            step = sub_context(context, position / len(products), 1 / len(products))
            result = runner(
                setup, product, current, output, options=options, device=device, context=step
            )
            seconds[product] = result.seconds
            warnings.extend(result.warnings)
            if (
                product == "bxt"
                and settings.bxt is not None
                and settings.bxt.sky_only
                and ground is not None
            ):
                output = _blend_sky(current, output, ground, strips, sky_feather_px, context)
            current = output

        _store_result(current, pixels, valid, mapping, strips, (height, width, channels), context)
        pixels.flush()
        valid.flush()
        del pixels, valid
        shutil.rmtree(work)
        record = EnhancementRecord(
            key=key,
            width=width,
            height=height,
            channels=channels,
            lo=mapping.lo,
            hi=mapping.hi,
            products=products,
            settings=settings.canonical(),
            cli_version=setup.cli_version,
            ml_versions={product: float(ml_versions[product]) for product in products},
            seconds=seconds,
            warnings=tuple(warnings),
        )
        (part / _ENTRY_FILE).write_text(json.dumps(asdict(record), indent=1), encoding="utf-8")
        target = cache.entry(key)
        if target.exists():
            shutil.rmtree(target)
        part.rename(target)
    except BaseException as error:
        # Memory maps held by this frame or the traceback keep Windows from deleting files.
        pixels = valid = None  # type: ignore[assignment]  # noqa: F841
        traceback.clear_frames(error.__traceback__)
        gc.collect()
        shutil.rmtree(part, ignore_errors=True)
        raise
    opened = cache.open(key)
    if opened is None:
        raise RuntimeError("The enhancement cache entry could not be opened after writing it.")
    return opened


class EnhancedPanelSource:
    """The raw source with its pixels served from an enhancement entry.

    The entry key joins ``mask_provenance``, so every decode-cache key derived from this
    source (photo or linear, bare or wrapped by a sky or ground selection) differs from the
    plain source's.
    """

    def __init__(self, source: PanelSource, raster: EnhancedRaster) -> None:
        panel = source.descriptor
        record = raster.record
        if (record.width, record.height) != (panel.width, panel.height):
            raise ValueError("The enhanced raster does not match the source dimensions.")
        self._source = source
        self._raster = raster
        self.descriptor: PanelDescriptor = replace(
            panel, mask_provenance=(*panel.mask_provenance, PROVENANCE_PREFIX + record.key)
        )
        self.sky_mask_fingerprint: SourceFingerprint | str | None = source.sky_mask_fingerprint
        self.photo_metadata: TiffPhotoMetadata | None = source.photo_metadata

    @property
    def header(self) -> Header:
        return self._source.header

    @property
    def record(self) -> EnhancementRecord:
        return self._raster.record

    def tile_bytes(self, region: Region) -> int:
        channels = self._raster.record.channels
        return (4 * channels + 1) * region.width * region.height

    def read_tile(self, region: Region, *, halo: int = 0) -> Tile:
        actual = region.with_halo(self.descriptor.width, self.descriptor.height, halo)
        rows = slice(actual.y, actual.y + actual.height)
        columns = slice(actual.x, actual.x + actual.width)
        pixels = np.array(self._raster.pixels[rows, columns], dtype=np.float32)
        valid = np.array(self._raster.valid[rows, columns], dtype=np.bool_)
        return Tile(actual, pixels, valid)


def _strips(source: PanelSource, width: int, height: int, read_bytes: int) -> list[Region]:
    """Full-width row strips whose reads stay within ``read_bytes``."""
    rows = height
    while rows > 1 and source.tile_bytes(Region(0, 0, width, rows)) > read_bytes:
        rows = max(1, rows // 2)
    return [Region(0, y, width, min(rows, height - y)) for y in range(0, height, rows)]


def _read_source(
    source: PanelSource,
    strips: Sequence[Region],
    pixels: NDArray[np.float32],
    valid: NDArray[np.bool_],
    context: JobContext,
) -> tuple[float, float, NDArray[np.float32]]:
    """Copy the source into the entry arrays; return the valid range and per-channel fill.

    The fill is the median of a fixed-stride sample of valid samples, so invalid pixels do
    not steer the networks.
    """
    minimum, maximum = np.inf, -np.inf
    total = sum(strip.width * strip.height for strip in strips)
    stride = max(1, total // _MEDIAN_SAMPLES)
    samples: list[NDArray[np.float32]] = []
    offset = 0
    for strip in strips:
        context.check_cancelled()
        tile = source.read_tile(strip)
        rows = slice(strip.y, strip.y + strip.height)
        good = tile.valid & (
            np.isfinite(tile.pixels).all(axis=-1)
            if tile.pixels.ndim == 3
            else np.isfinite(tile.pixels)
        )
        pixels[rows] = tile.pixels
        valid[rows] = good
        values = tile.pixels[good]
        if values.size:
            minimum = min(minimum, float(values.min()))
            maximum = max(maximum, float(values.max()))
        flat = tile.pixels.reshape(strip.height * strip.width, -1)
        picks = np.arange((-offset) % stride, flat.shape[0], stride)
        picked = flat[picks][good.reshape(-1)[picks]]
        if picked.size:
            samples.append(picked)
        offset += flat.shape[0]
    channels = 1 if pixels.ndim == 2 else pixels.shape[2]
    fill = (
        np.median(np.concatenate(samples), axis=0).astype(np.float32).reshape(channels)
        if samples
        else np.zeros(channels, dtype=np.float32)
    )
    return minimum, maximum, fill


def _write_mapped(
    path: Path,
    pixels: NDArray[np.float32],
    valid: NDArray[np.bool_],
    mapping: ValueMap,
    fill: NDArray[np.float32],
    strips: Sequence[Region],
    channels: int,
    context: JobContext,
) -> None:
    """A contiguous float32 TIFF of the mapped samples, invalid pixels set to the fill."""
    mapped = tifffile.memmap(
        path,
        shape=pixels.shape,
        dtype=np.float32,
        photometric="minisblack" if channels == 1 else "rgb",
    )
    mapped_fill = mapping.forward(fill)
    for strip in strips:
        context.check_cancelled()
        rows = slice(strip.y, strip.y + strip.height)
        block = mapping.forward(np.asarray(pixels[rows]))
        bad = ~np.asarray(valid[rows])
        if channels == 1:
            block[bad] = mapped_fill[0]
        else:
            block[bad] = mapped_fill
        mapped[rows] = block
    mapped.flush()
    del mapped


def _read_output(path: Path) -> NDArray[np.float32]:
    """The CLI's output as a float32 array (a memory map when the TIFF layout allows it)."""
    data: NDArray[np.generic]
    try:
        data = tifffile.memmap(path, mode="r")
    except ValueError:
        data = tifffile.imread(path)
    if data.dtype != np.float32:
        raise ValueError(f"RC Astro wrote {data.dtype} samples; expected float32.")
    return np.asarray(data)


def _blend_sky(
    before_path: Path,
    after_path: Path,
    ground: Callable[[Region], NDArray[np.bool_]],
    strips: Sequence[Region],
    sigma: float,
    context: JobContext,
) -> Path:
    """BXT inside the sky, its input on the ground, mixed across a smoothed horizon."""
    before = _read_output(before_path)
    after = _read_output(after_path)
    if before.shape != after.shape:
        raise ValueError("RC Astro BlurXTerminator changed the image dimensions.")
    height, width = before.shape[:2]
    mask = np.zeros((height, width), dtype=np.bool_)
    for strip in strips:
        context.check_cancelled()
        mask[strip.y : strip.y + strip.height] = ground(strip)
    weight = sky_weight(mask, sigma)
    out_path = after_path.with_name(after_path.stem + "-sky.tif")
    out = tifffile.memmap(
        out_path,
        shape=before.shape,
        dtype=np.float32,
        photometric="minisblack" if before.ndim == 2 else "rgb",
    )
    for strip in strips:
        context.check_cancelled()
        rows = slice(strip.y, strip.y + strip.height)
        out[rows] = blend(before[rows], after[rows], weight[rows])
    out.flush()
    del out, before, after
    return out_path


def _store_result(
    path: Path,
    pixels: NDArray[np.float32],
    valid: NDArray[np.bool_],
    mapping: ValueMap,
    strips: Sequence[Region],
    expected: tuple[int, int, int],
    context: JobContext,
) -> None:
    """Invert the map into ``pixels`` on valid samples; invalid samples keep the source."""
    height, width, channels = expected
    result = _read_output(path)
    shape = (height, width) if channels == 1 else (height, width, channels)
    if result.shape != shape:
        raise ValueError(f"RC Astro returned an image of shape {result.shape}; expected {shape}.")
    for strip in strips:
        context.check_cancelled()
        rows = slice(strip.y, strip.y + strip.height)
        block = np.asarray(result[rows])
        good = np.asarray(valid[rows])
        if not np.isfinite(block[good]).all():
            raise ValueError("RC Astro returned non-finite samples.")
        restored = mapping.inverse(block)
        current = np.asarray(pixels[rows])
        where = good if channels == 1 else good[..., None]
        pixels[rows] = np.where(where, restored, current)
    del result


def _read_record(folder: Path) -> EnhancementRecord | None:
    marker = folder / _ENTRY_FILE
    if not (
        marker.is_file() and (folder / _PIXELS_FILE).is_file() and (folder / _VALID_FILE).is_file()
    ):
        return None
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
        return EnhancementRecord(
            key=str(data["key"]),
            width=int(data["width"]),
            height=int(data["height"]),
            channels=int(data["channels"]),
            lo=float(data["lo"]),
            hi=float(data["hi"]),
            products=tuple(str(item) for item in data["products"]),
            settings=str(data["settings"]),
            cli_version=str(data["cli_version"]),
            ml_versions={str(k): float(v) for k, v in data["ml_versions"].items()},
            seconds={str(k): float(v) for k, v in data["seconds"].items()},
            warnings=tuple(str(item) for item in data["warnings"]),
        )
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
