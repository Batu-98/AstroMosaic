"""Derived TAN-SIP WCS of anchored panels, fitted to the camera model.

The alignment solution maps pixels to the sky through a camera model (lens
intrinsics and a rotation). Other tools and the existing sidecar readers expect
a FITS WCS, so each panel of an anchored frame gets a TAN-SIP that approximates
its camera model over the whole image ([reorientation plan, Section 5.5](
../../../docs/core_base_update.md#55-output-projection-and-persistence)).

The tangent point is the principal point, where the optical axis meets the
sensor, so a rectilinear lens needs only the SIP terms for its radial
distortion. The forward (A, B) and inverse (AP, BP) polynomials are fitted by
least squares on a pixel grid. The smallest order that meets the target error
is kept, and the fit is checked on a second, offset grid in pixels.
"""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

import numpy as np
from astropy.coordinates import SkyCoord
from astropy.io import fits
from astropy.wcs import WCS, Sip
from numpy.typing import NDArray

from astromosaic.alignment.solution import AlignmentSolution
from astromosaic.core.job import DEFAULT_JOB_CONTEXT, JobContext
from astromosaic.geometry import read_panel_geometry
from astromosaic.geometry.camera import PanelCamera, spherical
from astromosaic.io import PanelSource
from astromosaic.io.atomic import atomic_binary_file

FloatArray = NDArray[np.float64]

SIP_ORDERS = (3, 4, 5, 6)
TARGET_ERROR_PX = 0.05
MAX_ERROR_PX = 0.5
FIT_GRID = 41
# TAN cannot reach 90 degrees from the tangent point; stay well inside it.
_MAX_FIELD_ANGLE_DEG = 75.0


@dataclass(frozen=True, slots=True)
class DerivedWcs:
    """A TAN-SIP fitted to one panel's camera model, or the reason it was not."""

    header: fits.Header | None
    order: int | None
    max_error_px: float | None
    p95_error_px: float | None
    inverse_max_px: float | None
    reason: str | None = None

    @property
    def accepted(self) -> bool:
        return self.header is not None

    def report(self) -> dict[str, object]:
        return {
            "accepted": self.accepted,
            "model": None if self.order is None else f"TAN-SIP-{self.order}",
            "max_error_px": _rounded(self.max_error_px),
            "p95_error_px": _rounded(self.p95_error_px),
            "inverse_max_px": _rounded(self.inverse_max_px),
            "reason": self.reason,
        }


def _rounded(value: float | None) -> float | None:
    return None if value is None else round(value, 4)


def _grid(width: int, height: int, count: int, offset: float) -> tuple[FloatArray, FloatArray]:
    """A grid over the image; ``offset`` in (0, 1) shifts it between the fit nodes."""
    columns = np.linspace(0, width - 1, count)
    rows = np.linspace(0, height - 1, max(3, round(count * height / width)))
    if offset:
        columns = (columns[:-1] + offset * np.diff(columns))[None, :]
        rows = (rows[:-1] + offset * np.diff(rows))[:, None]
        x, y = np.broadcast_arrays(columns, rows)
    else:
        x, y = np.meshgrid(columns, rows)
    return x.ravel().astype(np.float64), y.ravel().astype(np.float64)


def _terms(order: int) -> list[tuple[int, int]]:
    """Polynomial exponents (i of u, j of v) from degree 1 to ``order``."""
    return [(i, degree - i) for degree in range(1, order + 1) for i in range(degree, -1, -1)]


def _design(u: FloatArray, v: FloatArray, terms: list[tuple[int, int]]) -> FloatArray:
    return np.column_stack([u**i * v**j for i, j in terms])


def _standard(vectors: FloatArray, center: FloatArray) -> tuple[FloatArray, FloatArray]:
    """Gnomonic standard coordinates (xi east, eta north) in degrees about ``center``."""
    ra, dec = (np.radians(value) for value in spherical(center[None, :]))
    east = np.array([-np.sin(ra[0]), np.cos(ra[0]), 0.0])
    north = np.array(
        [-np.sin(dec[0]) * np.cos(ra[0]), -np.sin(dec[0]) * np.sin(ra[0]), np.cos(dec[0])]
    )
    depth = vectors @ center
    return np.degrees(vectors @ east / depth), np.degrees(vectors @ north / depth)


def _header(
    camera: PanelCamera, crval: tuple[float, float], cd: FloatArray, sip: Sip
) -> fits.Header:
    width, height = camera.intrinsics.width, camera.intrinsics.height
    cx, cy = camera.intrinsics.principal_point
    wcs = WCS(naxis=2)
    wcs.wcs.radesys = "ICRS"
    wcs.wcs.ctype = ["RA---TAN-SIP", "DEC--TAN-SIP"]
    wcs.wcs.crval = crval
    wcs.wcs.crpix = (cx + 1, cy + 1)
    wcs.wcs.cd = cd
    wcs.sip = sip
    wcs.pixel_shape = (width, height)
    return wcs.to_header(relax=True)


def _fit_order(
    camera: PanelCamera,
    order: int,
    x: FloatArray,
    y: FloatArray,
    xi: FloatArray,
    eta: FloatArray,
    crval: tuple[float, float],
) -> fits.Header:
    cx, cy = camera.intrinsics.principal_point
    norm = max(camera.intrinsics.width, camera.intrinsics.height) / 2
    u, v = (x - cx) / norm, (y - cy) / norm
    terms = _terms(order)
    coefficients, *_ = np.linalg.lstsq(_design(u, v, terms), np.column_stack((xi, eta)), rcond=None)
    linear = coefficients[:2].T  # columns: u, v in normalized pixels
    cd = linear / norm
    inverse = np.linalg.inv(linear)
    size = order + 1
    a, b = np.zeros((size, size)), np.zeros((size, size))
    for (i, j), term in zip(terms[2:], coefficients[2:], strict=True):
        a[i, j], b[i, j] = inverse @ term / norm ** (i + j - 1)
    # Inverse polynomials: pixel offset from the linear intermediate pixel.
    intermediate = np.column_stack((xi, eta)) @ np.linalg.inv(cd).T
    pu, pv = intermediate.T / norm
    correction = np.column_stack((x - cx, y - cy)) - intermediate
    back, *_ = np.linalg.lstsq(_design(pu, pv, terms), correction, rcond=None)
    ap, bp = np.zeros((size, size)), np.zeros((size, size))
    for (i, j), term in zip(terms, back, strict=True):
        ap[i, j], bp[i, j] = term / norm ** (i + j)
    return _header(camera, crval, cd, Sip(a, b, ap, bp, (cx + 1, cy + 1)))


def _errors(
    camera: PanelCamera, header: fits.Header, x: FloatArray, y: FloatArray
) -> tuple[FloatArray, FloatArray]:
    """Forward and inverse errors of the WCS against the camera model, in pixels."""
    width, height = camera.intrinsics.width, camera.intrinsics.height
    geometry = read_panel_geometry(header, width, height)
    sky = geometry.forward(x, y).icrs
    px, py, valid = camera.sky_to_pixels(sky.ra.deg, sky.dec.deg)
    forward = np.where(valid, np.hypot(px - x, py - y), np.inf)
    ra, dec, _ = camera.pixels_to_sky(x, y)
    pixels = geometry.inverse(SkyCoord(ra, dec, unit="deg", frame="icrs"))
    inverse = np.hypot(pixels[:, 0] - x, pixels[:, 1] - y)
    return forward, np.where(np.isfinite(inverse), inverse, np.inf)


def tan_sip_from_camera(camera: PanelCamera, *, grid: int = FIT_GRID) -> DerivedWcs:
    """Fit a TAN-SIP to ``camera`` over its whole image.

    The camera must map to ICRS, so only cameras of anchored frames qualify.
    """
    intrinsics = camera.intrinsics
    cx, cy = intrinsics.principal_point
    center, valid = camera.pixels_to_vectors(np.array([cx]), np.array([cy]))
    x, y = _grid(intrinsics.width, intrinsics.height, grid, 0.0)
    vectors, inside = camera.pixels_to_vectors(x, y)
    if not (valid.all() and inside.all()):
        return DerivedWcs(None, None, None, None, None, "The lens model is undefined at the edges.")
    axis = center[0]
    angle = np.degrees(np.arccos(np.clip(vectors @ axis, -1, 1))).max()
    if angle > _MAX_FIELD_ANGLE_DEG:
        reason = f"The field reaches {angle:.0f} degrees from the optical axis; TAN cannot fit it."
        return DerivedWcs(None, None, None, None, None, reason)
    ra, dec = spherical(axis[None, :])
    crval = (float(ra[0]), float(dec[0]))
    xi, eta = _standard(vectors, axis)
    check_x, check_y = _grid(intrinsics.width, intrinsics.height, grid, 0.5)
    best: tuple[float, DerivedWcs] | None = None
    for order in SIP_ORDERS:
        try:
            header = _fit_order(camera, order, x, y, xi, eta, crval)
            forward, inverse = _errors(camera, header, check_x, check_y)
        except (ValueError, np.linalg.LinAlgError):
            continue
        worst = float(max(forward.max(), inverse.max()))
        result = DerivedWcs(
            header,
            order,
            float(forward.max()),
            float(np.percentile(forward, 95)),
            float(inverse.max()),
        )
        if best is None or worst < best[0]:
            best = worst, result
        if worst <= TARGET_ERROR_PX:
            return result
    if best is None:
        return DerivedWcs(None, None, None, None, None, "No SIP order produced a valid WCS.")
    worst, result = best
    if worst > MAX_ERROR_PX:
        reason = (
            f"The best TAN-SIP misses the camera model by {worst:.2f} px (limit {MAX_ERROR_PX} px)."
            if np.isfinite(worst)
            else "The best TAN-SIP does not invert over the whole field."
        )
        return DerivedWcs(
            None, result.order, result.max_error_px, result.p95_error_px, None, reason
        )
    return result


def write_derived_sidecar(
    folder: Path,
    name: str,
    source: PanelSource,
    derived: DerivedWcs,
    context: JobContext = DEFAULT_JOB_CONTEXT,
) -> tuple[Path, Path]:
    """Write the JSON sidecar and a FITS header file for one derived WCS.

    The JSON sidecar uses the existing sidecar format with the stage
    ``camera-model``, so it is bound to the panel source and sky mask and can be
    attached to a project panel. The ``.wcs`` file holds the same header in a
    data-less FITS file for other tools.
    """
    from astromosaic.astrometry.solve import SolveResult, write_solution

    if derived.header is None:
        raise ValueError("Only an accepted derived WCS can be written.")
    descriptor = source.descriptor
    geometry = read_panel_geometry(derived.header, descriptor.width, descriptor.height)
    report = derived.report()
    quality: dict[str, object] = {
        "grade": "geometry-only",
        "derived_from": "alignment-camera-model",
        **{key: report[key] for key in ("model", "max_error_px", "p95_error_px", "inverse_max_px")},
    }
    sidecar = folder / f"{name}.wcs.json"
    write_solution(
        sidecar,
        source,
        SolveResult(geometry, "camera-model", (), "solved", quality=quality),
        context,
    )
    # A data-less primary HDU, like the .wcs files of astrometry.net.
    hdu = fits.PrimaryHDU()
    hdu.header.update(derived.header)
    hdu.header["IMAGEW"], hdu.header["IMAGEH"] = descriptor.width, descriptor.height
    hdu.header.add_comment("TAN-SIP derived from the AstroMosaic alignment camera model.")
    buffer = BytesIO()
    hdu.writeto(buffer)
    plain = folder / f"{name}.wcs"
    with atomic_binary_file(plain, publish_check=context.check_cancelled) as stream:
        stream.write(buffer.getvalue())
    return sidecar, plain


def derived_solution_wcs(
    solution: AlignmentSolution, context: JobContext = DEFAULT_JOB_CONTEXT
) -> dict[int, DerivedWcs]:
    """Derived WCS of every panel; panels outside an anchored frame get a reason."""
    results: dict[int, DerivedWcs] = {}
    for index, panel in enumerate(solution.panels):
        frame = solution.frames[panel.frame] if panel.frame is not None else None
        if frame is None or panel.status == "unplaced":
            reason = "The panel is not placed by the alignment."
        elif frame.status != "anchored":
            reason = "The panel's frame is not anchored on the sky."
        else:
            continue
        results[index] = DerivedWcs(None, None, None, None, None, reason)
    for number, frame in enumerate(solution.frames):
        if frame.status != "anchored":
            continue
        for index, camera in solution.render_cameras(number).items():
            context.check_cancelled()
            results[index] = tan_sip_from_camera(camera)
    return dict(sorted(results.items()))
