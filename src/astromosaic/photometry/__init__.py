"""Relative photometric corrections in source coordinates."""

from dataclasses import dataclass, field, replace

import numpy as np
from numpy.typing import NDArray

type Triple = tuple[float, float, float]
_NO_GRADIENT: tuple[Triple, ...] = ((0.0, 0.0, 0.0),) * 5
_NO_VIGNETTING: tuple[Triple, ...] = ((0.0, 0.0, 0.0),) * 3


def _times(values: Triple, factor: float) -> Triple:
    return (values[0] * factor, values[1] * factor, values[2] * factor)


_MIN_VIGNETTING = 0.05  # the illumination floor shared with the tonal solve


def normalized_pixel(values: NDArray[np.float64], length: int) -> NDArray[np.float64]:
    return 2 * np.clip(values, 0, length - 1) / max(length - 1, 1) - 1


@dataclass(frozen=True, slots=True, eq=False)
class SkyWeight:
    """How much of each source pixel is open sky, 0 to 1, on a reduced grid.

    Pixel ``i`` of the grid covers source pixels ``[i f, (i + 1) f)``; values between
    pixel centers are interpolated bilinearly, as the GPU viewer's linear sampler does.
    """

    values: NDArray[np.uint8]  # 0 (foreground) to 255 (sky)
    factor: int

    def __post_init__(self) -> None:
        if self.values.ndim != 2 or self.factor < 1:
            raise ValueError("A sky weight needs a 2D grid and a positive reduction factor.")

    def at(self, x: NDArray[np.float64], y: NDArray[np.float64]) -> NDArray[np.float64]:
        height, width = self.values.shape
        gx = np.clip((x - (self.factor - 1) / 2) / self.factor, 0, width - 1)
        gy = np.clip((y - (self.factor - 1) / 2) / self.factor, 0, height - 1)
        x0 = np.minimum(gx.astype(np.int64), max(width - 2, 0))
        y0 = np.minimum(gy.astype(np.int64), max(height - 2, 0))
        x1, y1 = np.minimum(x0 + 1, width - 1), np.minimum(y0 + 1, height - 1)
        fx, fy = gx - x0, gy - y0
        grid = self.values
        top = grid[y0, x0] * (1 - fx) + grid[y0, x1] * fx
        bottom = grid[y1, x0] * (1 - fx) + grid[y1, x1] * fx
        return np.asarray((top * (1 - fy) + bottom * fy) / 255.0, dtype=np.float64)


@dataclass(frozen=True, slots=True)
class TonalTerms:
    """The R5a joint tonal correction of one panel: ``g * I / V(r) + o + G(u, v)``.

    Every term is per channel; a mono panel uses the first. The gradient terms are
    (u, v, u², uv, v²) over normalized source coordinates and the vignetting terms are
    (r², r⁴, r⁶) of ``V(r) = 1 + a1 r² + a2 r⁴ + a3 r⁶``;
    the radius is the distance from ``center`` divided by ``radius``, both in source
    pixels. The GPU viewer evaluates the same function (`ui/gpu_mosaic.py`).

    Offsets and gradients are fitted on the sky; with ``sky`` they are weighted by it,
    so the foreground keeps only the gain and the vignetting correction.
    """

    gain: Triple = (1.0, 1.0, 1.0)
    offset: Triple = (0.0, 0.0, 0.0)
    gradient: tuple[Triple, ...] = _NO_GRADIENT
    vignetting: tuple[Triple, ...] = _NO_VIGNETTING
    center: tuple[float, float] = (0.0, 0.0)
    radius: float = 1.0
    sky: SkyWeight | None = field(default=None, compare=False)

    def __post_init__(self) -> None:
        if len(self.gradient) != 5 or len(self.vignetting) != 3 or self.radius <= 0:
            raise ValueError(
                "Tonal terms need five gradient terms, three vignetting terms and a positive radius."
            )

    def apply(
        self,
        values: NDArray[np.float32] | NDArray[np.float64],
        x: NDArray[np.float64],
        y: NDArray[np.float64],
        width: int,
        height: int,
    ) -> None:
        if values.size == 0:
            return
        work = values.reshape(values.shape[0], -1)  # a view; values change in place
        x, y = np.ravel(x), np.ravel(y)
        channels = work.shape[1]
        scale = np.empty((work.shape[0], channels))
        scale[:] = np.asarray(self.gain[:channels], dtype=np.float64)
        if any(any(term) for term in self.vignetting):
            a1, a2, a3 = np.asarray(self.vignetting, dtype=np.float64)[:, :channels]
            r2 = (np.square(x - self.center[0]) + np.square(y - self.center[1])) / self.radius**2
            r2 = r2[:, None]
            scale /= np.maximum(1 + r2 * (a1 + r2 * (a2 + r2 * a3)), _MIN_VIGNETTING)
        shift = np.empty_like(scale)
        shift[:] = np.asarray(self.offset[:channels], dtype=np.float64)
        if any(any(term) for term in self.gradient):
            u, v = normalized_pixel(x, width), normalized_pixel(y, height)
            for basis, term in zip((u, v, u * u, u * v, v * v), self.gradient, strict=True):
                if any(term):
                    shift += basis[:, None] * np.asarray(term[:channels], dtype=np.float64)
        if self.sky is not None:
            shift *= self.sky.at(x, y)[:, None]
        work *= scale.astype(work.dtype)
        work += shift.astype(work.dtype)

    def scaled(self, factor: float) -> "TonalTerms":
        """The terms whose result is ``factor`` times this one's."""
        return replace(
            self,
            gain=_times(self.gain, factor),
            offset=_times(self.offset, factor),
            gradient=tuple(_times(term, factor) for term in self.gradient),
        )


@dataclass(frozen=True, slots=True)
class PanelCorrection:
    shift: tuple[float, float] = (0.0, 0.0)
    gain: float = 1.0
    background: tuple[float, float, float] = (0.0, 0.0, 0.0)
    tonal: TonalTerms | None = None

    def scaled(self, factor: float) -> "PanelCorrection":
        """The correction whose result is ``factor`` times this one's (an exposure change)."""
        if factor == 1.0:
            return self
        if self.tonal is not None:  # the tonal terms come last and are affine in their input
            return replace(self, tonal=self.tonal.scaled(factor))
        return replace(self, gain=self.gain * factor, background=_times(self.background, factor))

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
