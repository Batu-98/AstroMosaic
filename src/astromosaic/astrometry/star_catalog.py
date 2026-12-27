"""The bundled wide-field star catalog: Gaia DR4 with a Hipparcos bright-star supplement.

A catalog component is a folder with ``manifest.json``, ``stars.npy`` (one
record per star, sorted by sky cell and, within a cell, by brightness),
``cells.npy`` (the first star of each cell, plus the total) and one
``quads-<band>.npy`` per pattern band. Files are memory-mapped; the manifest
holds their SHA-256, the catalog version, epochs and the data license.

Cells are 1-degree declination bands, each split into right-ascension cells of
about 1 degree. The component is data under its own license (CC BY-NC 3.0 IGO,
credit "ESA, Gaia DPAC"), not part of the GPL code
([Q-070](../../../questions_open_topics.md#q-070---gaia-dr4-and-bright-star-data-license-for-a-bundled-catalog)).
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from math import asin, ceil, cos, degrees, floor, isfinite, radians, sin
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from scipy.spatial import cKDTree

from astromosaic.astrometry.astap_catalog import CatalogStar
from astromosaic.astrometry.star_patterns import QUAD_BANDS, Quads, build_quads, local_maxima

FloatArray = NDArray[np.float64]
CATALOG_FORMAT = "astromosaic-star-catalog-1"
CATALOG_ENV = "ASTROMOSAIC_STAR_CATALOG"
STAR_DTYPE = np.dtype(
    [
        ("x", "<f4"),
        ("y", "<f4"),
        ("z", "<f4"),
        ("mag", "<i2"),  # millimag, G (Gaia) or Hp (Hipparcos)
        ("bp_rp", "i1"),  # 0.05 mag steps; -128 when missing
        ("pm_ra", "<i2"),  # mas/yr, times cos(dec), clipped
        ("pm_dec", "<i2"),  # mas/yr, clipped
        ("source", "u1"),  # 0 Gaia, 1 Hipparcos
    ]
)
QUAD_DTYPE = np.dtype([("stars", "<i4", (4,)), ("code", "<f4", (4,)), ("arc", "<f4")])
MISSING_COLOR = -128
_BAND_DEG = 1.0
_WIDE_CONE = radians(6.0)  # wider cones search the stars in brightness order
_BANDS = 180


def band_cells(band: int) -> int:
    """Right-ascension cells in declination band ``band`` (0 at the south pole)."""
    middle = -90.0 + (band + 0.5) * _BAND_DEG
    return max(1, round(360.0 * cos(radians(middle)) / _BAND_DEG))


_COUNTS = np.array([band_cells(band) for band in range(_BANDS)], dtype=np.int64)
_FIRST = np.concatenate(([0], np.cumsum(_COUNTS)))
CELL_COUNT = int(_FIRST[-1])


def cell_index(ra_deg: FloatArray, dec_deg: FloatArray) -> NDArray[np.int64]:
    """Sky cell of each position."""
    band = np.clip(((np.asarray(dec_deg) + 90.0) // _BAND_DEG).astype(np.int64), 0, _BANDS - 1)
    count = _COUNTS[band]
    cell = np.minimum((np.mod(ra_deg, 360.0) / 360.0 * count).astype(np.int64), count - 1)
    return _FIRST[band] + cell


def cone_cells(ra_deg: float, dec_deg: float, radius_deg: float) -> list[int]:
    """Cells that may hold stars within ``radius_deg`` of the position."""
    low = max(-90.0, dec_deg - radius_deg)
    high = min(90.0, dec_deg + radius_deg)
    # Largest right-ascension offset of the cone: asin(sin r / cos dec0), or all of it
    # when the cone reaches a pole.
    whole = low <= -90.0 or high >= 90.0
    reach = (
        180.0
        if whole
        else degrees(asin(min(1.0, sin(radians(radius_deg)) / cos(radians(dec_deg)))))
    )
    cells: list[int] = []
    for band in range(
        int((low + 90.0) // _BAND_DEG), min(_BANDS - 1, int((high + 90.0) // _BAND_DEG)) + 1
    ):
        count = int(_COUNTS[band])
        half = reach + 360.0 / count
        if half >= 180.0:
            cells.extend(range(int(_FIRST[band]), int(_FIRST[band]) + count))
            continue
        start = floor((ra_deg - half) / 360.0 * count)
        stop = ceil((ra_deg + half) / 360.0 * count)
        cells.extend(int(_FIRST[band]) + (cell % count) for cell in range(start, stop + 1))
    return sorted(set(cells))


def unit_from_records(
    records: NDArray[np.void], epoch: float | None, catalog_epoch: float
) -> FloatArray:
    """Unit vectors of catalog records, moved by proper motion to ``epoch`` when given."""
    vectors = np.stack([records["x"], records["y"], records["z"]], axis=1).astype(np.float64)
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    if epoch is None or epoch == catalog_epoch:
        return vectors
    years = epoch - catalog_epoch
    east = np.stack([-vectors[:, 1], vectors[:, 0], np.zeros(len(vectors))], axis=1)
    east_norm = np.linalg.norm(east, axis=1, keepdims=True)
    east = np.divide(east, east_norm, out=np.zeros_like(east), where=east_norm > 0)
    north = np.cross(vectors, east)
    mas = radians(1.0 / 3.6e6)
    shift = (
        years
        * mas
        * (
            records["pm_ra"].astype(np.float64)[:, None] * east
            + records["pm_dec"].astype(np.float64)[:, None] * north
        )
    )
    moved: FloatArray = vectors + shift
    return moved / np.linalg.norm(moved, axis=1, keepdims=True)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


class CatalogError(ValueError):
    """The catalog component is missing, incomplete or corrupt."""


REQUIRED_FILES = ("stars.npy", "cells.npy", *(f"quads-{n}.npy" for n in range(len(QUAD_BANDS))))


@dataclass(frozen=True)
class StarCatalog:
    """An opened catalog component."""

    directory: Path
    version: str
    epoch: float
    stars: NDArray[np.void]
    cells: NDArray[np.int64]
    quads: tuple[Quads, ...]  # one per QUAD_BANDS entry
    manifest: dict[str, object]
    _trees: dict[int, cKDTree] = field(default_factory=dict, init=False, repr=False, compare=False)
    # Star indices, vectors and vector lengths from the brightest star, filled on first use.
    _bright_first: list[tuple[NDArray[np.intp], FloatArray, FloatArray]] = field(
        default_factory=list, init=False, repr=False, compare=False
    )

    @classmethod
    def open(cls, directory: Path, *, verify: bool = True) -> StarCatalog:
        """Open a component; ``verify`` checks every file against the manifest's SHA-256."""
        manifest_path = directory / "manifest.json"
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise CatalogError(f"The star catalog manifest cannot be read: {error}") from error
        if not isinstance(manifest, dict) or manifest.get("format") != CATALOG_FORMAT:
            raise CatalogError(f"Unsupported star catalog format in {manifest_path}.")
        files = manifest.get("files")
        if not isinstance(files, dict) or any(name not in files for name in REQUIRED_FILES):
            raise CatalogError("The star catalog manifest does not list all its files.")
        try:
            epoch = float(manifest.get("epoch", 2017.5))
        except (TypeError, ValueError) as error:
            raise CatalogError("The star catalog manifest has an invalid epoch.") from error
        if not isfinite(epoch):
            raise CatalogError("The star catalog manifest has an invalid epoch.")
        for name, expected in files.items():
            path = directory / name
            if not path.is_file():
                raise CatalogError(f"The star catalog file {name} is missing.")
            if verify and _sha256(path) != expected:
                raise CatalogError(f"The star catalog file {name} does not match its checksum.")
        try:
            stars = np.load(directory / "stars.npy", mmap_mode="r")
            cells = np.load(directory / "cells.npy", mmap_mode="r")
            quads = []
            for number in range(len(QUAD_BANDS)):
                table = np.load(directory / f"quads-{number}.npy", mmap_mode="r")
                if table.dtype != QUAD_DTYPE or table.ndim != 1:
                    raise CatalogError(f"quads-{number}.npy has an unexpected layout.")
                quads.append(
                    Quads(
                        np.asarray(table["stars"]),
                        np.asarray(table["code"], dtype=np.float64),
                        np.asarray(table["arc"], dtype=np.float64),
                    )
                )
        except CatalogError:
            raise
        except (OSError, ValueError) as error:
            raise CatalogError(f"The star catalog cannot be read: {error}") from error
        if (
            stars.dtype != STAR_DTYPE
            or stars.ndim != 1
            or cells.shape != (CELL_COUNT + 1,)
            or cells.dtype != np.int64
        ):
            raise CatalogError("The star catalog has an unexpected layout.")
        if int(cells[0]) != 0 or int(cells[-1]) != len(stars) or np.any(np.diff(cells) < 0):
            raise CatalogError("The star catalog cell index does not match its stars.")
        for table in quads:
            if len(table) and (int(table.stars.min()) < 0 or int(table.stars.max()) >= len(stars)):
                raise CatalogError("A star catalog pattern table refers to missing stars.")
        return cls(
            directory,
            str(manifest.get("version", "")),
            epoch,
            stars,
            cells,
            tuple(quads),
            manifest,
        )

    def code_tree(self, band: int) -> cKDTree:
        """KD-tree of the pattern codes of one band, built on first use."""
        tree = self._trees.get(band)
        if tree is None:
            tree = cKDTree(self.quads[band].codes)
            self._trees[band] = tree
        return tree

    def vectors(self, indices: NDArray[np.intp], epoch: float | None = None) -> FloatArray:
        return unit_from_records(self.stars[indices], epoch, self.epoch)

    def magnitudes(self, indices: NDArray[np.intp]) -> FloatArray:
        return self.stars["mag"][indices].astype(np.float64) / 1000.0

    def cone(
        self, center: FloatArray, radius: float, brightest: int | None = None
    ) -> NDArray[np.intp]:
        """Indices of the stars within ``radius`` radians of unit vector ``center``, brightest first."""
        if brightest is not None and radius >= _WIDE_CONE:
            return self._wide_cone(center, radius, brightest)
        ra = degrees(np.arctan2(center[1], center[0])) % 360.0
        dec = degrees(np.arcsin(np.clip(center[2], -1.0, 1.0)))
        chunks = [
            np.arange(int(self.cells[cell]), int(self.cells[cell + 1]))
            for cell in cone_cells(ra, dec, degrees(radius) + _BAND_DEG)
        ]
        if not chunks:
            return np.empty(0, dtype=np.intp)
        indices = np.concatenate(chunks)
        records = self.stars[indices]
        vectors = np.stack([records["x"], records["y"], records["z"]], axis=1).astype(np.float64)
        inside = vectors @ center >= cos(radius) * np.linalg.norm(vectors, axis=1)
        indices = indices[inside]
        order = np.argsort(self.stars["mag"][indices], kind="stable")
        if brightest is not None:
            order = order[:brightest]
        return indices[order].astype(np.intp)

    def _wide_cone(self, center: FloatArray, radius: float, brightest: int) -> NDArray[np.intp]:
        """``cone`` for wide fields: walk the whole catalog from its brightest star.

        A wide cone spans thousands of cells, but its brightest stars lie near the start of
        a list sorted by brightness.
        """
        if not self._bright_first:
            order = np.argsort(self.stars["mag"], kind="stable").astype(np.intp)
            records = self.stars[order]
            vectors = np.stack([records["x"], records["y"], records["z"]], axis=1)
            vectors = vectors.astype(np.float64)
            self._bright_first.append((order, vectors, np.linalg.norm(vectors, axis=1)))
        order, vectors, norms = self._bright_first[0]
        limit = cos(radius)
        found: list[NDArray[np.intp]] = []
        count = start = 0
        size = 32 * max(brightest, 128)
        while start < len(order) and count < brightest:
            stop = min(start + size, len(order))
            inside = np.flatnonzero(vectors[start:stop] @ center >= limit * norms[start:stop])
            found.append(order[start + inside])
            count += len(inside)
            start, size = stop, 2 * size
        return np.concatenate(found)[:brightest] if found else np.empty(0, dtype=np.intp)


@dataclass(frozen=True)
class ColorStars:
    """Unit vectors, magnitudes and BP-RP colors of catalog stars."""

    vectors: FloatArray
    magnitude: FloatArray
    color: FloatArray


def catalog_id(directory: Path) -> str:
    """What the catalog in ``directory`` holds; its manifest lists the checksums of its files."""
    try:
        return _sha256(directory / "manifest.json")
    except OSError as error:
        raise CatalogError(f"The star catalog manifest cannot be read: {error}") from error


def load_color_stars(directory: Path, brightest: float, faintest: float) -> ColorStars:
    """All stars between two magnitudes that have a color, without opening the star patterns."""
    try:
        stars = np.load(directory / "stars.npy", mmap_mode="r")
    except (OSError, ValueError) as error:
        raise CatalogError(f"The star catalog cannot be read: {error}") from error
    if stars.dtype != STAR_DTYPE or stars.ndim != 1:
        raise CatalogError("The star catalog has an unexpected layout.")
    magnitude = stars["mag"].astype(np.float64) / 1000.0
    chosen = np.flatnonzero(
        (magnitude > brightest) & (magnitude < faintest) & (stars["bp_rp"] != MISSING_COLOR)
    )
    records = stars[chosen]
    return ColorStars(
        unit_from_records(records, None, 0.0),
        magnitude[chosen],
        records["bp_rp"].astype(np.float64) * 0.05,
    )


def catalog_query(
    catalog: StarCatalog, epoch: float | None = None
) -> Callable[[tuple[float, float], float, int], Sequence[CatalogStar]]:
    """A ``CatalogQuery`` (center in degrees, radius in degrees, count) over the catalog."""

    def query(center: tuple[float, float], radius: float, brightest: int) -> Sequence[CatalogStar]:
        ra, dec = radians(center[0]), radians(center[1])
        vector = np.array([cos(dec) * cos(ra), cos(dec) * np.sin(ra), np.sin(dec)])
        indices = catalog.cone(vector, radians(radius), max(brightest, 1))
        vectors = catalog.vectors(indices, epoch)
        ras = np.degrees(np.arctan2(vectors[:, 1], vectors[:, 0])) % 360.0
        decs = np.degrees(np.arcsin(np.clip(vectors[:, 2], -1.0, 1.0)))
        magnitudes = catalog.magnitudes(indices)
        return [
            CatalogStar(f"am{int(index)}", float(r), float(d), float(m))
            for index, r, d, m in zip(indices, ras, decs, magnitudes, strict=True)
        ]

    return query


def default_catalog_dirs() -> list[Path]:
    """Where the application looks for the component, in order."""
    places = []
    if getattr(sys, "frozen", False):
        places.append(Path(sys.executable).resolve().parent / "catalog")
    local = os.environ.get("LOCALAPPDATA")
    if local:
        places.append(Path(local) / "AstroMosaic" / "catalog")
    return places


def find_catalog(configured: Path | None = None) -> Path | None:
    """The first folder holding a catalog manifest: ``configured``, ``CATALOG_ENV``, then defaults."""
    places: list[Path] = []
    if configured is not None:
        places.append(configured)
    env = os.environ.get(CATALOG_ENV)
    if env:
        places.append(Path(env))
    places.extend(default_catalog_dirs())
    for place in places:
        if (place / "manifest.json").is_file():
            return place
    return None


def write_component(
    output: Path,
    vectors: FloatArray,
    magnitude: FloatArray,
    color: FloatArray,
    pm_ra: FloatArray,
    pm_dec: FloatArray,
    source: NDArray[np.uint8],
) -> tuple[NDArray[np.void], list[dict[str, object]]]:
    """Write ``stars.npy``, ``cells.npy`` and the pattern tables of a component.

    ``vectors`` are unit vectors at the catalog epoch; a missing color is NaN.
    The caller writes ``manifest.json`` (``files`` lists the SHA-256 of every
    ``.npy``). Returns the stored stars and a summary of each pattern band.
    """
    ra = np.degrees(np.arctan2(vectors[:, 1], vectors[:, 0])) % 360.0
    dec = np.degrees(np.arcsin(np.clip(vectors[:, 2], -1, 1)))
    cells = cell_index(ra, dec)
    mag_milli = np.round(magnitude * 1000).astype(np.int64)
    # Stable order: cell, brightness, then position (ties between equal magnitudes).
    order = np.lexsort((np.round(dec * 1e7), np.round(ra * 1e7), mag_milli, cells))

    stars = np.zeros(len(order), dtype=STAR_DTYPE)
    stars["x"], stars["y"], stars["z"] = (
        vectors[order, axis].astype(np.float32) for axis in range(3)
    )
    stars["mag"] = np.clip(mag_milli[order], -32768, 32767)
    stars["bp_rp"] = np.where(
        np.isfinite(color[order]),
        np.clip(np.round(np.nan_to_num(color[order]) * 20), -127, 127),
        MISSING_COLOR,
    )
    stars["pm_ra"] = np.clip(np.round(np.nan_to_num(pm_ra[order])), -32767, 32767)
    stars["pm_dec"] = np.clip(np.round(np.nan_to_num(pm_dec[order])), -32767, 32767)
    stars["source"] = source[order]
    offsets = np.searchsorted(cells[order], np.arange(CELL_COUNT + 1)).astype(np.int64)

    output.mkdir(parents=True, exist_ok=True)
    np.save(output / "stars.npy", stars)
    np.save(output / "cells.npy", offsets)

    stored = np.stack([stars["x"], stars["y"], stars["z"]], axis=1).astype(np.float64)
    stored /= np.linalg.norm(stored, axis=1, keepdims=True)
    by_brightness = np.argsort(stars["mag"], kind="stable")
    quad_counts = []
    for number, band in enumerate(QUAD_BANDS):
        wanted = min(len(stars), int(3 * 4 * np.pi / band.radius**2))
        brightest = by_brightness[:wanted]
        pattern = brightest[local_maxima(stored[brightest], np.arange(wanted), band.radius)]
        quads = build_quads(stored, pattern, band)
        table = np.zeros(len(quads), dtype=QUAD_DTYPE)
        table["stars"], table["code"], table["arc"] = quads.stars, quads.codes, quads.arcs
        np.save(output / f"quads-{number}.npy", table)
        quad_counts.append(
            {
                "band_deg": [round(np.degrees(band.low), 1), round(np.degrees(band.high), 1)],
                "pattern_stars": int(len(pattern)),
                "quads": int(len(quads)),
            }
        )

    return stars, quad_counts
