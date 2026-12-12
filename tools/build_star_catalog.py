"""Build the bundled wide-field star catalog component from the ESA Gaia archive.

Gaia DR4 ``gaia_source`` down to ``--g-limit`` and the Hipparcos new reduction
(``public.hipparcos_newreduction``) for bright stars Gaia lacks are fetched by
asynchronous TAP queries. The raw CSV downloads are kept in ``--inputs``; a
second run with the same inputs writes byte-identical files. See the
[R8 design](../docs/superpowers/specs/2026-12-12-r8-wide-field-catalog-design.md).

    .venv\\Scripts\\python.exe -m tools.build_star_catalog --inputs .tooling/r8-catalog/inputs --output .tooling/r8-catalog/catalog
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from math import radians
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

from astromosaic.astrometry.star_catalog import CATALOG_FORMAT, write_component

TAP = "https://gea.esac.esa.int/tap-server/tap"
AGENT = {"User-Agent": "astromosaic-catalog-builder"}
GAIA_EPOCH = 2017.5
HIPPARCOS_EPOCH = 1991.25
HIPPARCOS_LIMIT = 6.5  # Hp; brighter Hipparcos stars without a Gaia counterpart are added
MATCH_ARCSEC = 5.0
MAX_ROWS = 3_000_000  # the archive applies a 50,000-row default without it
LICENSE = "CC BY-NC 3.0 IGO"
CREDIT = "ESA, Gaia DPAC"


def gaia_query(g_limit: float, pixel: tuple[int, int] | None = None) -> str:
    """Gaia stars brighter than ``g_limit``, in one HEALPix ``(level, pixel)`` when given.

    A source_id starts with its HEALPix level-12 pixel (times 2**35), so a
    HEALPix pixel is a source_id range. The archive scans such a range through
    its primary key in seconds; a magnitude or declination cut alone scans the
    whole table and passes the 60 s limit of anonymous jobs.
    """
    where = f"phot_g_mean_mag < {g_limit}"
    if pixel is not None:
        level, number = pixel
        span = 2**35 * 4 ** (12 - level)
        where = f"source_id >= {number * span} AND source_id < {(number + 1) * span} AND " + where
    return (
        "SELECT source_id, ra, dec, pmra, pmdec, phot_g_mean_mag, bp_rp, ref_epoch "
        f"FROM gaiadr4.gaia_source WHERE {where}"
    )


GAIA_LEVEL = 2  # 192 pixels; a pixel that times out is fetched as its four children
_MAX_LEVEL = 6


HIPPARCOS_QUERY = (
    "SELECT hip, ra, dec, pm_ra, pm_de, hp_mag, b_v FROM public.hipparcos_newreduction "
    f"WHERE hp_mag < {HIPPARCOS_LIMIT}"
)


def _request(url: str, data: dict[str, str] | None = None) -> bytes:
    body = None if data is None else urllib.parse.urlencode(data).encode()
    for attempt in range(8):
        try:
            with urllib.request.urlopen(
                urllib.request.Request(url, data=body, headers=AGENT), timeout=150
            ) as response:
                content: bytes = response.read()
                return content
        except urllib.error.HTTPError as error:
            if error.code not in (500, 502, 503, 504) or attempt == 7:
                raise
            time.sleep(15 * (attempt + 1))
    raise RuntimeError("unreachable")


def run_query(query: str, destination: Path) -> None:
    """Run one synchronous TAP query and save its CSV result.

    Each query covers one HEALPix pixel, small enough for a synchronous job.
    """
    destination.write_bytes(
        _request(
            f"{TAP}/sync",
            {
                "REQUEST": "doQuery",
                "LANG": "ADQL",
                "FORMAT": "csv",
                "MAXREC": str(MAX_ROWS),
                "QUERY": query,
            },
        )
    )


def count_rows(query: str) -> int:
    """Rows the archive holds for ``query`` (a SELECT ... FROM ... WHERE ...), by a COUNT(*)."""
    tail = query[query.index(" FROM ") :]
    text = _request(
        f"{TAP}/sync",
        {
            "REQUEST": "doQuery",
            "LANG": "ADQL",
            "FORMAT": "csv",
            "QUERY": f"SELECT COUNT(*) AS n{tail}",
        },
    ).decode()
    return int(text.strip().splitlines()[-1])


def fetch_pixel(g_limit: float, pixel: tuple[int, int], destination: Path) -> None:
    """Save the Gaia stars of one pixel, splitting it while the archive times out.

    The row count of every query is checked against a COUNT(*) of the same range.
    """
    query = gaia_query(g_limit, pixel)
    try:
        expected = count_rows(query)
        run_query(query, destination)
    except (urllib.error.HTTPError, TimeoutError) as error:
        level, number = pixel
        timed_out = isinstance(error, TimeoutError) or error.code == 408
        if not timed_out or level >= _MAX_LEVEL:
            raise
        print(f"  level {level} pixel {number} timed out; splitting it", flush=True)
        parts = []
        for child in range(4 * number, 4 * number + 4):
            part = destination.with_suffix(f".part{child}")
            fetch_pixel(g_limit, (level + 1, child), part)
            parts.append(part)
        lines = [part.read_text(encoding="utf-8").splitlines(keepends=True) for part in parts]
        destination.write_text(
            "".join([lines[0][0], *(line for chunk in lines for line in chunk[1:])]),
            encoding="utf-8",
        )
        for part in parts:
            part.unlink()
        return
    got = len(_rows(destination))
    if got != expected:
        destination.unlink()
        raise RuntimeError(
            f"{destination.name}: {got} rows downloaded, the archive holds {expected}."
        )


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _float(value: str) -> float:
    return float(value) if value not in ("", "null", "NaN") else float("nan")


def _vectors(ra: np.ndarray, dec: np.ndarray) -> np.ndarray:
    ra, dec = np.radians(ra), np.radians(dec)
    return np.stack([np.cos(dec) * np.cos(ra), np.cos(dec) * np.sin(ra), np.sin(dec)], axis=1)


def _move(vectors: np.ndarray, pm_ra: np.ndarray, pm_dec: np.ndarray, years: float) -> np.ndarray:
    east = np.stack([-vectors[:, 1], vectors[:, 0], np.zeros(len(vectors))], axis=1)
    norm = np.linalg.norm(east, axis=1, keepdims=True)
    east = np.divide(east, norm, out=np.zeros_like(east), where=norm > 0)
    north = np.cross(vectors, east)
    shift = (
        years
        * radians(1 / 3.6e6)
        * (np.nan_to_num(pm_ra)[:, None] * east + np.nan_to_num(pm_dec)[:, None] * north)
    )
    moved: np.ndarray = vectors + shift
    result: np.ndarray = moved / np.linalg.norm(moved, axis=1, keepdims=True)
    return result


def build(inputs: Path, output: Path, g_limit: float, version: str) -> dict[str, object]:
    inputs.mkdir(parents=True, exist_ok=True)
    hip_csv = inputs / "hipparcos-newreduction.csv"
    gaia_parts = [
        (inputs / f"gaia-dr4-g{g_limit:g}-hpx{GAIA_LEVEL}-{pixel:03d}.csv", pixel)
        for pixel in range(12 * 4**GAIA_LEVEL)
    ]
    for path, pixel in gaia_parts:
        if not path.is_file():
            print(f"Querying {path.name} ...", flush=True)
            fetch_pixel(g_limit, (GAIA_LEVEL, pixel), path)
    if not hip_csv.is_file():
        print(f"Querying {hip_csv.name} ...", flush=True)
        expected = count_rows(HIPPARCOS_QUERY)
        run_query(HIPPARCOS_QUERY, hip_csv)
        if len(_rows(hip_csv)) != expected:
            hip_csv.unlink()
            raise RuntimeError(f"{hip_csv.name}: the row count does not match the archive.")
    gaia = [row for path, _ in gaia_parts for row in _rows(path)]
    hip = _rows(hip_csv)
    print(f"Gaia rows {len(gaia)}, Hipparcos rows {len(hip)}", flush=True)

    epochs = {float(row["ref_epoch"]) for row in gaia if row["ref_epoch"]}
    if epochs - {GAIA_EPOCH}:
        raise ValueError(f"Unexpected Gaia reference epochs: {sorted(epochs)}")
    g_ra = np.array([_float(r["ra"]) for r in gaia])
    g_dec = np.array([_float(r["dec"]) for r in gaia])
    g_vec = _vectors(g_ra, g_dec)
    g_pmra = np.array([_float(r["pmra"]) for r in gaia])
    g_pmdec = np.array([_float(r["pmdec"]) for r in gaia])
    g_mag = np.array([_float(r["phot_g_mean_mag"]) for r in gaia])
    g_color = np.array([_float(r["bp_rp"]) for r in gaia])

    h_vec = _vectors(
        np.array([_float(r["ra"]) for r in hip]), np.array([_float(r["dec"]) for r in hip])
    )
    h_pmra = np.array([_float(r["pm_ra"]) for r in hip])
    h_pmdec = np.array([_float(r["pm_de"]) for r in hip])
    h_vec = _move(h_vec, h_pmra, h_pmdec, GAIA_EPOCH - HIPPARCOS_EPOCH)
    h_mag = np.array([_float(r["hp_mag"]) for r in hip])
    distance, _ = cKDTree(g_vec).query(h_vec)
    missing = distance > radians(MATCH_ARCSEC / 3600)
    print(f"Hipparcos stars without a Gaia counterpart: {int(missing.sum())}", flush=True)

    vectors = np.concatenate([g_vec, h_vec[missing]])
    magnitude = np.concatenate([g_mag, h_mag[missing]])
    color = np.concatenate([g_color, np.full(int(missing.sum()), np.nan)])
    pm_ra = np.concatenate([g_pmra, h_pmra[missing]])
    pm_dec = np.concatenate([g_pmdec, h_pmdec[missing]])
    source = np.concatenate([np.zeros(len(g_vec), np.uint8), np.ones(int(missing.sum()), np.uint8)])
    stars, quad_counts = write_component(output, vectors, magnitude, color, pm_ra, pm_dec, source)
    for number, band in enumerate(quad_counts):
        print(f"Band {number}: {band['pattern_stars']} pattern stars, {band['quads']} quads")

    files = sorted(p.name for p in output.glob("*.npy"))
    manifest: dict[str, object] = {
        "format": CATALOG_FORMAT,
        "version": version,
        "epoch": GAIA_EPOCH,
        "license": LICENSE,
        "credit": CREDIT,
        "sources": [
            {
                "name": "Gaia DR4 gaia_source",
                "archive": TAP,
                "query": gaia_query(g_limit),
                "split": f"HEALPix level-{GAIA_LEVEL} pixels (source_id ranges), split further on timeouts",
                "rows": len(gaia),
                "epoch": GAIA_EPOCH,
                "inputs": {
                    path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                    for path, _ in gaia_parts
                },
            },
            {
                "name": "Hipparcos new reduction (van Leeuwen 2007)",
                "archive": TAP,
                "query": HIPPARCOS_QUERY,
                "rows": len(hip),
                "added": int(missing.sum()),
                "epoch": HIPPARCOS_EPOCH,
                "moved_to": GAIA_EPOCH,
                "match_arcsec": MATCH_ARCSEC,
                "input": hip_csv.name,
                "input_sha256": hashlib.sha256(hip_csv.read_bytes()).hexdigest(),
            },
        ],
        "stars": len(stars),
        "g_limit": g_limit,
        "quad_bands": quad_counts,
        "files": {name: hashlib.sha256((output / name).read_bytes()).hexdigest() for name in files},
    }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (output / "LICENSE-DATA.txt").write_text(
        f"The star data in this folder are derived from ESA Gaia DR4 and the Hipparcos new reduction,\n"
        f"distributed by the ESA Gaia archive under the {LICENSE} license\n"
        "(https://creativecommons.org/licenses/by-nc/3.0/igo/). Credit: ESA, Gaia DPAC.\n"
        "They are not covered by AstroMosaic's GPL license. Commercial use needs permission from ESA\n"
        "(data.licences@esa.int). https://www.cosmos.esa.int/web/gaia-users/license\n",
        encoding="utf-8",
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--g-limit", type=float, default=10.0)
    parser.add_argument("--version", default="dr4-g10-1")
    args = parser.parse_args()
    manifest = build(args.inputs, args.output, args.g_limit, args.version)
    print(json.dumps({k: manifest[k] for k in ("stars", "quad_bands")}, indent=1))


if __name__ == "__main__":
    main()
