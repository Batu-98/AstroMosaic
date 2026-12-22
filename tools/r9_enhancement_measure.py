"""R9.6 acceptance measurements on pano16 (plain against enhanced): sky noise and corner FWHM.

Usage: python tools/r9_enhancement_measure.py <work folder> (with plain_sky.tif, enh_sky.tif
and enh.astromosaic from the R9.6 run; see progression 2026-12-18).

Rules, fixed before any result was seen (2026-12-18):

- Noise: both linear sky exports are rendered on the same output grid (the plain
  project's render block). Boxes of 128 x 128 px on a 256 px stride; a box is used only
  when it is fully valid in both exports. Luminance is the mean of the colour channels.
  Per box, a least-squares plane is subtracted and the robust sigma is 1.4826 * MAD.
  The result is the median over boxes of sigma_enhanced / sigma_plain; the criterion is
  a reduction of at least 30 % (ratio <= 0.70).
- Corner FWHM: per panel, stars are detected with AstroMosaic's own detector on the sky
  selection of the plain source and of the enhanced entry (same geometry). Corners are
  the outer 25 % of width and height. A star counts when both detections lie within
  1.5 px. The result per corner is the median FWHM, enhanced and plain; the criterion is
  enhanced <= plain in every corner with at least 10 matched stars.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import tifffile
from scipy.spatial import cKDTree

from astromosaic.alignment.features import detect_stars
from astromosaic.core.job import DEFAULT_JOB_CONTEXT
from astromosaic.pipeline.project_enhancement import resolve_enhancements
from astromosaic.storage.project import load_project, open_project_sky_panel

WORK = 512 * 1024**2


def _read(path: Path) -> tuple[np.ndarray, np.ndarray]:
    data = tifffile.imread(path)
    if data.ndim == 2:
        data = data[..., None]
    if data.shape[-1] in (2, 4):
        color, alpha = data[..., :-1], data[..., -1]
        valid = alpha > 0
    else:
        color = data
        valid = np.ones(data.shape[:2], dtype=bool)
    lum = color.astype(np.float32).mean(axis=-1)
    valid &= np.isfinite(lum)
    return lum, valid


def _sigma(box: np.ndarray) -> float:
    h, w = box.shape
    yy, xx = np.mgrid[0:h, 0:w]
    a = np.column_stack([np.ones(box.size), xx.ravel(), yy.ravel()])
    coef, *_ = np.linalg.lstsq(a, box.ravel().astype(np.float64), rcond=None)
    res = box.ravel() - a @ coef
    return float(1.4826 * np.median(np.abs(res - np.median(res))))


def noise(plain: Path, enhanced: Path) -> dict[str, object]:
    lp, vp = _read(plain)
    le, ve = _read(enhanced)
    if lp.shape != le.shape:
        raise SystemExit(f"grids differ: {lp.shape} vs {le.shape}")
    ratios, sp_all, se_all = [], [], []
    for top in range(0, lp.shape[0] - 128 + 1, 256):
        for left in range(0, lp.shape[1] - 128 + 1, 256):
            sl = np.s_[top : top + 128, left : left + 128]
            if not (vp[sl].all() and ve[sl].all()):
                continue
            sp, se = _sigma(lp[sl]), _sigma(le[sl])
            if sp > 0:
                ratios.append(se / sp)
                sp_all.append(sp)
                se_all.append(se)
    r = np.array(ratios)
    return {
        "boxes": int(r.size),
        "ratio_median": float(np.median(r)),
        "ratio_p10_p90": [float(np.percentile(r, 10)), float(np.percentile(r, 90))],
        "sigma_plain_median": float(np.median(sp_all)),
        "sigma_enhanced_median": float(np.median(se_all)),
        "reduction_pct": float(100 * (1 - np.median(r))),
        "pass": bool(np.median(r) <= 0.70),
    }


def _stars(panel, enhancement):  # type: ignore[no-untyped-def]
    with open_project_sky_panel(panel, WORK, DEFAULT_JOB_CONTEXT, enhancement) as source:
        return detect_stars(source, WORK, DEFAULT_JOB_CONTEXT)


def corners(enhanced_project: Path) -> list[dict[str, object]]:
    project = load_project(enhanced_project)
    entries = resolve_enhancements(project, range(len(project.panels)), required=True)
    rows = []
    for index, panel in enumerate(project.panels):
        plain = _stars(panel, None)
        enh = _stars(panel, entries.get(index))
        tree = cKDTree(np.column_stack([enh.x, enh.y]))
        dist, nearest = tree.query(np.column_stack([plain.x, plain.y]))
        ok = dist <= 1.5
        w, h = plain.width, plain.height
        x, y = plain.x[ok], plain.y[ok]
        fp, fe = plain.fwhm[ok], enh.fwhm[nearest[ok]]
        for name, cx, cy in (
            ("top-left", x < 0.25 * w, y < 0.25 * h),
            ("top-right", x > 0.75 * w, y < 0.25 * h),
            ("bottom-left", x < 0.25 * w, y > 0.75 * h),
            ("bottom-right", x > 0.75 * w, y > 0.75 * h),
        ):
            sel = cx & cy
            n = int(sel.sum())
            row: dict[str, object] = {"panel": index + 1, "corner": name, "matched": n}
            if n:
                mp, me = float(np.median(fp[sel])), float(np.median(fe[sel]))
                row.update(fwhm_plain=mp, fwhm_enhanced=me, counted=n >= 10, pass_=me <= mp)
            rows.append(row)
        print(
            f"panel {index + 1}: plain {plain.x.size} stars, enhanced {enh.x.size}, matched {int(ok.sum())}",
            flush=True,
        )
    return rows


def main() -> None:
    work = Path(sys.argv[1])
    out: dict[str, object] = {}
    out["noise"] = noise(work / "plain_sky.tif", work / "enh_sky.tif")
    print(json.dumps(out["noise"], indent=1), flush=True)
    out["corners"] = corners(work / "enh.astromosaic")
    counted = [r for r in out["corners"] if r.get("counted")]
    out["corners_pass"] = all(r["pass_"] for r in counted) and bool(counted)
    (work / "measure.json").write_text(json.dumps(out, indent=1))
    print("corners counted", len(counted), "pass", out["corners_pass"])


if __name__ == "__main__":
    main()
