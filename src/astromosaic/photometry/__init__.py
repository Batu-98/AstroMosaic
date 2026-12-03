"""Relative photometric corrections in source coordinates."""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

type Triple = tuple[float, float, float]
_NO_GRADIENT: tuple[Triple, ...] = ((0.0, 0.0, 0.0),) * 5
_MIN_VIGNETTING = 0.05  # the illumination floor shared with the tonal solve


def normalized_pixel(values: NDArray[np.float64], length: int) -> NDArray[np.float64]:
    return 2 * np.clip(values, 0, length - 1) / max(length - 1, 1) - 1


@dataclass(frozen=True, slots=True)
class TonalTerms:
    """The R5a joint tonal correction of one panel: ``g * I / V(r) + o + G(u, v)``.

    Gains, offsets and gradient terms are per channel; a mono panel uses the first.
    The gradient terms are (u, v, u², uv, v²) over normalized source coordinates;
    the radius is the distance from ``center`` divided by ``radius``, both in source
    pixels. The GPU viewer evaluates the same function (`ui/gpu_mosaic.py`).
    """

    gain: Triple = (1.0, 1.0, 1.0)
    offset: Triple = (0.0, 0.0, 0.0)
    gradient: tuple[Triple, ...] = _NO_GRADIENT
    vignetting: Triple = (0.0, 0.0, 0.0)
    center: tuple[float, float] = (0.0, 0.0)
    radius: float = 1.0

    def __post_init__(self) -> None:
        if len(self.gradient) != 5 or self.radius <= 0:
            raise ValueError("Tonal terms need five gradient terms and a positive radius.")

    def apply(
        self,
        values: NDArray[np.float32] | NDArray[np.float64],
        x: NDArray[np.float64],
        y: NDArray[np.float64],
        width: int,
        height: int,
    ) -> None:
        work = values.reshape(values.shape[0], -1)  # a view; values change in place
        x, y = np.ravel(x), np.ravel(y)
        channels = work.shape[1]
        scale = np.empty((work.shape[0], channels))
        scale[:] = np.asarray(self.gain[:channels], dtype=np.float64)
        if any(self.vignetting):
            a1, a2, a3 = self.vignetting
            r2 = (np.square(x - self.center[0]) + np.square(y - self.center[1])) / self.radius**2
            scale /= np.maximum(1 + r2 * (a1 + r2 * (a2 + r2 * a3)), _MIN_VIGNETTING)[:, None]
        shift = np.empty_like(scale)
        shift[:] = np.asarray(self.offset[:channels], dtype=np.float64)
        if any(any(term) for term in self.gradient):
            u, v = normalized_pixel(x, width), normalized_pixel(y, height)
            for basis, term in zip((u, v, u * u, u * v, v * v), self.gradient, strict=True):
                if any(term):
                    shift += basis[:, None] * np.asarray(term[:channels], dtype=np.float64)
        work *= scale.astype(work.dtype)
        work += shift.astype(work.dtype)


@dataclass(frozen=True, slots=True)
class PanelCorrection:
    shift: tuple[float, float] = (0.0, 0.0)
    gain: float = 1.0
    background: tuple[float, float, float] = (0.0, 0.0, 0.0)
    tonal: TonalTerms | None = None

    def apply(
        self,
        values: NDArray[np.float32] | NDArray[np.float64],
        x: NDArray[np.float64],
        y: NDArray[np.float64],
        width: int,
        height: int,
    ) -> None:
        offset, gradient_x, gradient_y = self.background
        values *= self.gain
        values += offset
        if gradient_x:
            values += gradient_x * normalized_pixel(x, width)
        if gradient_y:
            values += gradient_y * normalized_pixel(y, height)
        if self.tonal is not None:
            self.tonal.apply(values, x, y, width, height)
