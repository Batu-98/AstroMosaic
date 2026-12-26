"""Composite mosaic panels on the GPU from node grids and pyramid levels (R4a core).

The compositor maps each output pixel through the panel's verified warp node grid,
samples the panel's pyramid level with four `texelFetch` reads and full-support
coverage (as `resampling.sample_visual`), applies the panel correction and adds
``weight × value`` and ``weight`` into an RGBA32F target. Export stays on the CPU.
It needs a current OpenGL 3.3 core context; failures raise `GpuMosaicUnavailable`
so callers can use the CPU preview.
"""

import logging
from collections.abc import Callable, Iterator, Sequence, Set
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from math import ceil, floor
from time import perf_counter
from typing import Any, Literal, cast

import numpy as np
from numpy.typing import NDArray
from PySide6.QtCore import QSize
from PySide6.QtGui import QOffscreenSurface, QOpenGLContext, QOpenGLFunctions, QSurfaceFormat
from PySide6.QtOpenGL import (
    QOpenGLFramebufferObject,
    QOpenGLFramebufferObjectFormat,
    QOpenGLShader,
    QOpenGLShaderProgram,
    QOpenGLTexture,
    QOpenGLVertexArrayObject,
)
from scipy.spatial.transform import Rotation
from shiboken6 import VoidPtr, isValid

from astromosaic.core import Region
from astromosaic.geometry.analytic_warp import ViewFrame
from astromosaic.geometry.camera_sky import CameraGeometry
from astromosaic.geometry.node_grid import MISSING, MISSING_LIMIT, PanelNodeGrid
from astromosaic.photometry import PanelCorrection, TonalTerms
from astromosaic.pipeline.composition import LayerView
from astromosaic.pipeline.feather import FEATHER_FLOOR
from astromosaic.pipeline.gpu_scene import ALPHA_SIGMA_PX, GpuDetail, GpuLevel, GpuPanel
from astromosaic.pipeline.native_pixels import NativePixels
from astromosaic.ui.analytic_glsl import ANALYTIC_GLSL, set_analytic_uniforms

__all__ = [
    "GpuMosaicCompositor",
    "GpuMosaicUnavailable",
    "GpuPanel",
    "offscreen_compositor",
    "software_renderer",
]

_GL_RGBA = 0x1908
_GL_FLOAT = 0x1406
_GL_RGBA32F = 0x8814
_GL_BLEND = 0x0BE2
_GL_ONE = 1
_GL_TRIANGLES = 0x0004
_GL_COLOR_BUFFER_BIT = 0x4000
_GL_UNPACK_ALIGNMENT = 0x0CF5
_GL_PACK_ALIGNMENT = 0x0D05
_GL_RENDERER = 0x1F01
_GL_TEXTURE0 = 0x84C0
_GL_TEXTURE_2D = 0x0DE1
_ALPHA_TRUNCATE = 3.0  # as pipeline.composition: the Gaussian reaches int(3 sigma + 0.5)
_GL_MAX_TEXTURE_SIZE = 0x0D33
_SOFTWARE_RENDERERS = ("llvmpipe", "softpipe", "software", "gdi generic", "swiftshader")
_ATLAS_EDGE = 4096  # override atlas width in texels

_VERTEX = """#version 330 core
void main() {
    vec2 uv = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    gl_Position = vec4(2.0 * uv - 1.0, 0.0, 1.0);
}
"""

_SMOOTH = """#version 330 core
// First half of the blend edge: the ground coverage smoothed along each row. The final pass
// smooths the result along the columns; the Gaussian and its clamped border are separable,
// so close views cost 2 x (2 radius + 1) samples per pixel instead of (2 radius + 1) squared.
uniform sampler2D groundLayer;
uniform float sigma;    // framebuffer pixels
uniform int radius;
out vec4 result;

void main() {
    ivec2 p = ivec2(gl_FragCoord.xy);
    int last = textureSize(groundLayer, 0).x - 1;
    float covered = 0.0;
    float total = 0.0;
    for (int d = -radius; d <= radius; ++d) {
        float w = exp(-0.5 * float(d * d) / (sigma * sigma));
        ivec2 q = ivec2(clamp(p.x + d, 0, last), p.y);
        covered += w * (texelFetch(groundLayer, q, 0).a > 0.0 ? 1.0 : 0.0);
        total += w;
    }
    result = vec4(covered / total);
}
"""

_BLEND = """#version 330 core
// Final pass of a Sky + Ground scene: alpha is the Gaussian-smoothed ground coverage and the
// layers blend as pipeline.composition.blend_layers does. Inputs are the two accumulation
// targets (weight x value in RGB, weight in A) and, for the composite and alpha views, the
// coverage smoothed along the rows; the output holds value in RGB, 1 where covered.
uniform sampler2D skyLayer;
uniform sampler2D groundLayer;
uniform sampler2D rowCoverage;
uniform int view;       // 0 composite, 1 sky, 2 ground, 3 horizon-check, 4 alpha
uniform float sigma;    // framebuffer pixels
uniform int radius;
out vec4 result;

vec3 valueOf(vec4 sample) {
    return sample.a > 0.0 ? sample.rgb / sample.a : vec3(0.0);
}

void main() {
    ivec2 p = ivec2(gl_FragCoord.xy);
    vec4 above = texelFetch(skyLayer, p, 0);
    vec4 below = texelFetch(groundLayer, p, 0);
    bool hasSky = above.a > 0.0;
    bool hasGround = below.a > 0.0;
    float alpha = 0.5;
    if (view == 0 || view == 4) {
        int last = textureSize(rowCoverage, 0).y - 1;
        float covered = 0.0;
        float total = 0.0;
        for (int d = -radius; d <= radius; ++d) {
            float w = exp(-0.5 * float(d * d) / (sigma * sigma));
            covered += w * texelFetch(rowCoverage, ivec2(p.x, clamp(p.y + d, 0, last)), 0).r;
            total += w;
        }
        alpha = clamp(covered / total, 0.0, 1.0);
    }
    if (view == 4) {
        result = vec4(vec3(alpha), 1.0);
        return;
    }
    if (view == 1) {
        if (!hasSky) { discard; }
        result = vec4(valueOf(above), 1.0);
        return;
    }
    if (view == 2) {
        if (!hasGround) { discard; }
        result = vec4(valueOf(below), 1.0);
        return;
    }
    if (!hasSky && !hasGround) {
        discard;
    }
    vec3 mixed = hasSky && hasGround
        ? alpha * valueOf(below) + (1.0 - alpha) * valueOf(above)
        : (hasGround ? valueOf(below) : valueOf(above));
    result = vec4(mixed, 1.0);
}
"""

_FRAGMENT = f"""#version 330 core
uniform sampler2D nodes;
uniform isampler2D cells;
uniform sampler2D overrides;
uniform sampler2D image;
uniform sampler2D validity;
uniform int spacing;
uniform ivec2 phase;
uniform ivec2 firstCell;
uniform int atlasColumns;
uniform vec2 viewOrigin;
uniform vec2 viewStep;
uniform float factor;
uniform ivec2 levelSize;
uniform ivec2 pageOrigin;
uniform ivec4 owned;
uniform vec2 sourceSize;
uniform float weight;
uniform float feather;  // pipeline.feather: the weight fades over this many source pixels
uniform float gain;
uniform vec3 background;
// R5a tonal terms (photometry.TonalTerms): g * I / V(r) + o + G(u, v).
uniform int tonal;
uniform vec3 tonalGain;
uniform vec3 tonalOffset;
uniform vec3 tonalGradient[5];
uniform vec3 vignetting[3];
uniform vec2 opticalCenter;
uniform float vignettingRadius;
// Open-sky weight (photometry.SkyWeight): offsets and gradients fade out over the foreground.
uniform sampler2D skyWeight;
uniform int hasSky;
uniform float skyFactor;
uniform int mono;
uniform int mode;
// Detail window: both passes compute the same detail raster position, so the overview
// pass (clipMode -1) and the detail pass (clipMode 1) draw complementary fragments.
uniform vec2 clipOrigin;
uniform vec2 clipStep;
uniform vec4 clipWindow;
uniform int clipMode;
// Analytic mode (R4b): while the view is dragged, the camera model replaces the node grid.
uniform int analytic;
uniform vec2 rasterScale;
uniform vec2 outputShift;
out vec4 result;
{ANALYTIC_GLSL}

const float MISSING_LIMIT = {MISSING_LIMIT:.1e};

vec4 catmullRom(float t) {{
    float t2 = t * t;
    float t3 = t2 * t;
    return 0.5 * vec4(-t3 + 2.0 * t2 - t, 3.0 * t3 - 5.0 * t2 + 2.0,
                      -3.0 * t3 + 4.0 * t2 + t, t3 - t2);
}}

float skyAt(vec2 source) {{
    // Bilinear between grid centers with texelFetch, as SkyWeight.at does.
    ivec2 size = textureSize(skyWeight, 0);
    vec2 grid = clamp((source - 0.5 * (skyFactor - 1.0)) / skyFactor,
                      vec2(0.0), vec2(size - 1));
    ivec2 low = min(ivec2(grid), max(size - 2, ivec2(0)));
    ivec2 high = min(low + 1, size - 1);
    vec2 t = grid - vec2(low);
    float top = mix(texelFetch(skyWeight, low, 0).r,
                    texelFetch(skyWeight, ivec2(high.x, low.y), 0).r, t.x);
    float bottom = mix(texelFetch(skyWeight, ivec2(low.x, high.y), 0).r,
                       texelFetch(skyWeight, high, 0).r, t.x);
    return mix(top, bottom, t.y);
}}

bool sourcePixel(vec2 raster, out vec2 source) {{
    vec2 global = raster + vec2(phase);
    // The output begins half a raster pixel before index 0; the first cell reaches there.
    vec2 within = max(raster, vec2(0.0)) + vec2(phase);
    ivec2 cell = ivec2(floor(within / float(spacing)));
    ivec2 local = cell - firstCell;
    if (any(lessThan(local, ivec2(0))) || any(greaterThanEqual(local, textureSize(cells, 0)))) {{
        return false;
    }}
    int state = texelFetch(cells, local, 0).r;
    if (state < 0) {{
        return false;
    }}
    if (state == 0) {{
        vec2 t = (global - vec2(cell * spacing)) / float(spacing);
        vec4 wx = catmullRom(t.x);
        vec4 wy = catmullRom(t.y);
        source = vec2(0.0);
        for (int j = 0; j < 4; ++j) {{
            vec2 row = vec2(0.0);
            for (int i = 0; i < 4; ++i) {{
                row += wx[i] * texelFetch(nodes, local + ivec2(i, j), 0).rg;
            }}
            source += wy[j] * row;
        }}
        return true;
    }}
    ivec2 offset = ivec2(floor(within)) - cell * spacing;
    int slot = state - 1;
    ivec2 atlas = ivec2(slot % atlasColumns, slot / atlasColumns) * spacing + offset;
    source = texelFetch(overrides, atlas, 0).rg;
    return source.x > MISSING_LIMIT;
}}

float normalized(float value, float length) {{
    return 2.0 * clamp(value, 0.0, length - 1.0) / max(length - 1.0, 1.0) - 1.0;
}}

void main() {{
    if (clipMode != 0) {{
        vec2 q = clipOrigin + (gl_FragCoord.xy - 0.5) * clipStep;
        bool inside = all(greaterThanEqual(q, clipWindow.xy)) && all(lessThan(q, clipWindow.zw));
        if (inside != (clipMode > 0)) {{
            discard;
        }}
    }}
    vec2 raster = viewOrigin + (gl_FragCoord.xy - 0.5) * viewStep;
    vec2 source;
    bool found;
    if (analytic != 0) {{
        vec2 outputPixel = (raster + 0.5) * rasterScale - 0.5 - outputShift;
        found = analyticSource(outputPixel, source);
    }} else {{
        found = sourcePixel(raster, source);
    }}
    if (!found) {{
        discard;
    }}
    if (mode == 1) {{
        result = vec4(source, 1.0, 0.0);
        return;
    }}
    // A reduced pixel i averages source pixels [i f, (i + 1) f); its center is i f + (f - 1) / 2.
    vec2 level = (source - 0.5 * (factor - 1.0)) / factor;
    ivec2 size = levelSize;
    if (any(lessThan(level, vec2(-0.5))) || any(greaterThanEqual(level, vec2(size) - 0.5))) {{
        discard;
    }}
    vec2 position = clamp(level, vec2(0.0), vec2(size - 1));
    ivec2 base = ivec2(floor(position));
    // Each level pixel belongs to one page, so a panel drawn page by page adds every
    // sample once. The page texture holds its owned pixels plus one column and row.
    if (any(lessThan(base, owned.xy)) || any(greaterThanEqual(base, owned.zw))) {{
        discard;
    }}
    vec2 fraction = position - vec2(base);
    float support = 0.0;
    vec3 value = vec3(0.0);
    for (int dy = 0; dy < 2; ++dy) {{
        for (int dx = 0; dx < 2; ++dx) {{
            ivec2 tap = base + ivec2(dx, dy);
            float w = (dx == 0 ? 1.0 - fraction.x : fraction.x)
                    * (dy == 0 ? 1.0 - fraction.y : fraction.y);
            if (w > 0.0 && all(lessThan(tap, size))
                && texelFetch(validity, tap - pageOrigin, 0).r > 0.5) {{
                vec4 texel = texelFetch(image, tap - pageOrigin, 0);
                support += w;
                value += w * (mono != 0 ? texel.rrr : texel.rgb);
            }}
        }}
    }}
    if (support < 1.0 - 1e-5) {{
        discard;
    }}
    float u = normalized(source.x, sourceSize.x);
    float v = normalized(source.y, sourceSize.y);
    value = value / support * gain + background.x + background.y * u + background.z * v;
    if (tonal != 0) {{
        vec2 offset = (source - opticalCenter) / vignettingRadius;
        float r2 = dot(offset, offset);
        vec3 curve = 1.0 + r2 * (vignetting[0] + r2 * (vignetting[1] + r2 * vignetting[2]));
        vec3 shift = tonalOffset
              + tonalGradient[0] * u + tonalGradient[1] * v
              + tonalGradient[2] * (u * u) + tonalGradient[3] * (u * v)
              + tonalGradient[4] * (v * v);
        value = tonalGain * value / max(curve, vec3(0.05))
              + (hasSky != 0 ? skyAt(source) : 1.0) * shift;
    }}
    float w = weight;
    if (feather > 0.0) {{
        vec2 edge = min(source + 0.5, sourceSize - 0.5 - source);
        float t = clamp(min(edge.x, edge.y) / feather, 0.0, 1.0);
        w *= max(t * t * (3.0 - 2.0 * t), {FEATHER_FLOOR:.1e});
    }}
    result = vec4(w * value, w);
}}
"""


def _set_tonal_uniforms(
    gl: Any, location: Callable[[bytes], int], terms: TonalTerms | None, *, mono: bool
) -> None:
    """Upload the R5a tonal terms; a mono panel repeats its first channel."""
    gl.glUniform1i(location(b"tonal"), int(terms is not None))
    if terms is None:
        return

    def triple(values: tuple[float, float, float]) -> tuple[float, float, float]:
        return (values[0],) * 3 if mono else values

    gl.glUniform3f(location(b"tonalGain"), *triple(terms.gain))
    gl.glUniform3f(location(b"tonalOffset"), *triple(terms.offset))
    for index, term in enumerate(terms.gradient):
        gl.glUniform3f(location(f"tonalGradient[{index}]".encode()), *triple(term))
    for index, term in enumerate(terms.vignetting):
        gl.glUniform3f(location(f"vignetting[{index}]".encode()), *triple(term))
    gl.glUniform2f(location(b"opticalCenter"), *terms.center)
    gl.glUniform1f(location(b"vignettingRadius"), terms.radius)
    gl.glUniform1f(location(b"skyFactor"), float(terms.sky.factor if terms.sky else 1))


def software_renderer(renderer: str) -> bool:
    """True for a CPU OpenGL implementation, which the CPU preview outpaces."""
    name = renderer.lower()
    return any(software in name for software in _SOFTWARE_RENDERERS)


class GpuMosaicUnavailable(RuntimeError):
    """The GPU compositor cannot run here; use the CPU preview."""


_LOG = logging.getLogger(__name__)

PAGE_SIZE = 2048  # level pixels per page side
NATIVE_PAGE_SIZE = 1024  # native pages are developed on demand, about 35 ms each at this size
DEFAULT_TEXTURE_BUDGET = 1024**3  # when the driver does not report its video memory
DEFAULT_VRAM_SHARE = 0.9  # share of the dedicated video memory the textures may hold
VRAM_SHARE_RANGE = (0.1, 0.95)
UPLOAD_SECONDS = 0.008  # page upload time per accumulate call after the first page
LOADER_THREADS = 2
MAX_PENDING_PAGES = 8
_LATTICE = 33  # samples per axis that locate the visible part of a panel
_LATTICE_STEP = 8  # raster pixels between the samples kept per panel for that
_GL_SCISSOR_TEST = 0x0C11
_GL_DEDICATED_VIDMEM_NVX = 0x9047  # kB
_GL_TEXTURE_FREE_MEMORY_ATI = 0x87FC  # kB, first of four values


@dataclass(frozen=True, slots=True)
class PreparedPage:
    """Page samples ready for upload: invalid pixels zeroed and an 8-bit validity mask."""

    image: NDArray[np.float32]
    mask: NDArray[np.uint8]
    owned: tuple[int, int, int, int]
    level_size: tuple[int, int]

    @property
    def nbytes(self) -> int:
        return self.image.nbytes + self.mask.nbytes


@dataclass(frozen=True, slots=True)
class NativePage:
    """One page of a panel's native pixels; pages of different panels never compare equal."""

    level: NativePixels
    owned: tuple[int, int, int, int]

    @property
    def nbytes(self) -> int:
        return _page_bytes(self.level, self.owned)


def prepare_page(level: GpuLevel | NativePixels, owned: tuple[int, int, int, int]) -> PreparedPage:
    """Read one page and its halo from a level; safe off the GUI thread."""
    width, height = level.size
    x0, y0, x1, y1 = owned
    region = Region(x0, y0, min(x1 + 1, width) - x0, min(y1 + 1, height) - y0)
    data, mask = level.read(region)
    if data.ndim == 3 and data.shape[-1] != 3:
        raise ValueError("GPU mosaic panels must have one or three channels.")
    image = np.where(mask if data.ndim == 2 else mask[..., None], data, np.float32(0))
    return PreparedPage(image, mask.astype(np.uint8) * 255, owned, (width, height))


@dataclass(slots=True)
class _Page:
    """Owned level pixels ``owned`` (x0, y0, x1, y1) plus one column and row of halo."""

    image: QOpenGLTexture
    validity: QOpenGLTexture
    origin: tuple[int, int]
    owned: tuple[int, int, int, int]
    factor: int
    level_size: tuple[int, int]
    nbytes: int
    used: int = 0

    def destroy(self) -> None:
        for texture in (self.image, self.validity):
            if isValid(texture):
                texture.destroy()


@dataclass(frozen=True, slots=True)
class GpuResources:
    """Video memory the compositor holds, for the viewer's status readout."""

    renderer: str
    budget: int  # texture budget in bytes
    panels: int
    base_bytes: int  # always-resident base levels with their validity textures
    page_bytes: int  # finer-level pages paged in for close views
    pages: int
    geometry_bytes: int  # overview node grids
    detail_bytes: int  # detail node grids of a settled close view

    @property
    def texture_bytes(self) -> int:
        return self.base_bytes + self.page_bytes + self.geometry_bytes + self.detail_bytes


@dataclass(frozen=True, slots=True)
class _Geometry:
    """A node grid on the GPU: node, cell-state and override atlas textures."""

    grid: PanelNodeGrid
    textures: tuple[QOpenGLTexture, QOpenGLTexture, QOpenGLTexture]
    atlas_columns: int
    nbytes: int

    def destroy(self) -> None:
        for texture in self.textures:
            if isValid(texture):
                texture.destroy()


@dataclass(frozen=True, slots=True)
class _Lattice:
    """Source positions of a panel at every `_LATTICE_STEP`-th raster index of its region.

    They do not depend on the view, so a pan or zoom selects samples instead of evaluating
    the node grid of every panel again.
    """

    columns: NDArray[np.int64]  # raster x, the region's first and last column included
    rows: NDArray[np.int64]
    source: NDArray[np.float64]  # (rows, columns, 2)
    usable: NDArray[np.bool_]
    across: NDArray[np.float64]  # source distance to the next column; 0 when unknown
    down: NDArray[np.float64]  # source distance to the next row; 0 when unknown

    @classmethod
    def of(cls, grid: PanelNodeGrid) -> "_Lattice":
        region = grid.region
        columns = _ticks(region.x, region.width)
        rows = _ticks(region.y, region.height)
        grid_y, grid_x = np.meshgrid(rows, columns, indexing="ij")
        x, y, usable = grid.evaluate(grid_x.ravel(), grid_y.ravel())
        source = np.column_stack((x, y)).reshape(*grid_x.shape, 2)
        across, down = (
            np.nan_to_num(np.hypot(*np.moveaxis(np.diff(source, axis=axis), -1, 0)), nan=0.0)
            for axis in (1, 0)
        )
        return cls(columns, rows, source, usable.reshape(grid_x.shape), across, down)


def _ticks(start: int, length: int) -> NDArray[np.int64]:
    """Every `_LATTICE_STEP`-th index of a range and its last one."""
    return np.unique(np.append(np.arange(start, start + length, _LATTICE_STEP), start + length - 1))


def _covering(ticks: NDArray[np.int64], low: int, high: int) -> tuple[NDArray[np.intp], int]:
    """Positions in ``ticks`` that cover ``low`` to ``high``, and the stride between them.

    The stride keeps the samples no farther apart than `_LATTICE` samples over the range.
    """
    first = max(0, int(np.searchsorted(ticks, low, side="right")) - 1)
    last = min(ticks.size - 1, int(np.searchsorted(ticks, high, side="left")))
    stride = max(1, (last - first) // (_LATTICE - 1))
    return np.unique(np.append(np.arange(first, last + 1, stride), last)), stride


@dataclass(slots=True)
class _Resident:
    panel: GpuPanel
    geometry: _Geometry
    base: _Page
    lattice: _Lattice
    pages: dict[tuple[int, int, int], _Page] = field(default_factory=dict)  # factor, col, row
    pending: dict[tuple[int, int, int], Future[PreparedPage]] = field(default_factory=dict)
    detail: _Geometry | None = None  # finer grid inside the compositor's detail window
    sky: QOpenGLTexture | None = None  # the tonal terms' open-sky weight
    sky_bytes: int = 0
    native_failed: bool = False  # a native page could not be read; its stored levels serve

    @property
    def nbytes(self) -> int:
        geometry = self.geometry.nbytes + (self.detail.nbytes if self.detail else 0)
        return self.sky_bytes + geometry + self.base.nbytes + sum(page.nbytes for page in self.pages.values())

    def drop_detail(self) -> None:
        if self.detail is not None:
            self.detail.destroy()
            self.detail = None

    def destroy(self) -> None:
        self.geometry.destroy()
        self.drop_detail()
        if self.sky is not None and isValid(self.sky):
            self.sky.destroy()
        self.base.destroy()
        for page in self.pages.values():
            page.destroy()
        self.pages.clear()
        self.drop_pending(frozenset())

    def drop_pending(self, wanted: Set[tuple[int, int, int]]) -> None:
        """Give up page reads that no view waits for any more, so others can start."""
        for key in [key for key in self.pending if key not in wanted]:
            self.pending.pop(key).cancel()


_BYTES_PER_TEXEL = {
    QOpenGLTexture.TextureFormat.RG32F: 8,
    QOpenGLTexture.TextureFormat.R32I: 4,
    QOpenGLTexture.TextureFormat.R32F: 4,
    QOpenGLTexture.TextureFormat.RGB32F: 12,
    QOpenGLTexture.TextureFormat.R8_UNorm: 1,
}


def _texture_bytes(texture: QOpenGLTexture) -> int:
    return texture.width() * texture.height() * _BYTES_PER_TEXEL[texture.format()]


def _atlas(grid: PanelNodeGrid) -> tuple[NDArray[np.float32], int]:
    slots, spacing = len(grid.overrides), grid.spacing
    columns = max(1, min(slots, _ATLAS_EDGE // spacing))
    rows = max(1, ceil(slots / columns))
    atlas = np.full((rows, spacing, columns, spacing, 2), MISSING, dtype=np.float32)
    if slots:
        padded = np.full((rows * columns, spacing, spacing, 2), MISSING, dtype=np.float32)
        padded[:slots] = grid.overrides
        atlas = padded.reshape(rows, columns, spacing, spacing, 2).transpose(0, 2, 1, 3, 4)
    return np.ascontiguousarray(atlas.reshape(rows * spacing, columns * spacing, 2)), columns


def _scissor(
    xs: NDArray[np.float64], ys: NDArray[np.float64], size: tuple[int, int], margin: float
) -> tuple[int, int, int, int] | None:
    """Framebuffer rectangle (x, y, width, height) around points, clipped to the target."""
    x0 = max(0, floor(float(xs.min()) - margin))
    y0 = max(0, floor(float(ys.min()) - margin))
    x1 = min(size[0], ceil(float(xs.max()) + margin) + 1)
    y1 = min(size[1], ceil(float(ys.max()) + margin) + 1)
    if x1 <= x0 or y1 <= y0:
        return None
    return x0, y0, x1 - x0, y1 - y0


def _intersect(
    a: tuple[int, int, int, int], b: tuple[int, int, int, int]
) -> tuple[int, int, int, int] | None:
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[0] + a[2], b[0] + b[2]), min(a[1] + a[3], b[1] + b[3])
    return None if x1 <= x0 or y1 <= y0 else (x0, y0, x1 - x0, y1 - y0)


@dataclass(frozen=True, slots=True)
class _Visible:
    """Where one panel's visible part lies, from a lattice of raster samples."""

    source: NDArray[np.float64]  # (n, 2) level-0 source x, y of mapped samples
    pixels: NDArray[np.float64]  # (n, 2) framebuffer x, y of the same samples
    step: float  # largest distance between neighboring samples, in source pixels
    screen_step: float  # framebuffer pixels between neighboring samples


@dataclass(slots=True)
class _Frame:
    """State of one accumulate call."""

    number: int
    size: tuple[int, int]
    started: float
    uploads: int = 0
    complete: bool = True
    ready: bool = False  # a page is read but not uploaded yet


type _PageKey = tuple[int, int, int]  # factor, column, row


@dataclass(frozen=True, slots=True)
class _Wanted:
    """The level one panel's visible part should show, and its pages in drawing order."""

    level: GpuLevel | NativePixels
    pages: dict[_PageKey, tuple[tuple[int, int, int, int], tuple[int, int, int, int] | None]]
    """Owned level pixels and framebuffer scissor per page."""

    @property
    def nbytes(self) -> int:
        return sum(_page_bytes(self.level, owned) for owned, _ in self.pages.values())


def _page_bytes(level: GpuLevel | NativePixels, owned: tuple[int, int, int, int]) -> int:
    return (owned[2] - owned[0] + 1) * (owned[3] - owned[1] + 1) * (4 * level.channels + 1)


class GpuMosaicCompositor:
    """Draw resident panels into a float accumulation target.

    Each panel keeps its node grid and base level resident. When one framebuffer pixel
    covers fewer source pixels than the base level factor, the compositor pages in the
    visible pages of the coarsest finer level that still resolves the view, native pixels
    included, within a texture budget, evicting the least recently drawn pages first. When
    the pages of a view do not fit, every panel shows the next coarser level. Until all of
    a panel's pages are resident it draws from its finest complete level, so the view
    refines progressively.

    Create, use and release it with the same OpenGL context current.
    """

    def __init__(
        self,
        context: QOpenGLContext,
        *,
        page_size: int = PAGE_SIZE,
        texture_budget: int | None = None,
        vram_share: float = DEFAULT_VRAM_SHARE,
    ) -> None:
        if context.format().version() < (3, 3):
            raise GpuMosaicUnavailable("The GPU mosaic viewer needs OpenGL 3.3.")
        self._context = context
        self._gl: QOpenGLFunctions = context.functions()
        self.renderer = str(self._gl.glGetString(_GL_RENDERER) or "").strip()
        if software_renderer(self.renderer):
            raise GpuMosaicUnavailable(f"Software OpenGL renderer: {self.renderer}.")
        self.max_texture_size = int(cast(int, self._gl.glGetIntegerv(_GL_MAX_TEXTURE_SIZE)))
        self.page_size = min(page_size, self.max_texture_size - 1)
        self.video_memory = self._video_memory()
        self.texture_budget = (
            texture_budget if texture_budget is not None else self.budget_for(vram_share)
        )
        program = self._program = QOpenGLShaderProgram()
        shader = QOpenGLShader.ShaderTypeBit
        if not (
            program.addShaderFromSourceCode(shader.Vertex, _VERTEX)
            and program.addShaderFromSourceCode(shader.Fragment, _FRAGMENT)
            and program.link()
        ):
            raise GpuMosaicUnavailable(f"GPU mosaic shader build failed. {program.log()}")
        blend = self._blend = QOpenGLShaderProgram()
        if not (
            blend.addShaderFromSourceCode(shader.Vertex, _VERTEX)
            and blend.addShaderFromSourceCode(shader.Fragment, _BLEND)
            and blend.link()
        ):
            raise GpuMosaicUnavailable(f"GPU layer blend shader build failed. {blend.log()}")
        smooth = self._smooth = QOpenGLShaderProgram()
        if not (
            smooth.addShaderFromSourceCode(shader.Vertex, _VERTEX)
            and smooth.addShaderFromSourceCode(shader.Fragment, _SMOOTH)
            and smooth.link()
        ):
            raise GpuMosaicUnavailable(f"GPU blend edge shader build failed. {smooth.log()}")
        self._locations: dict[bytes, int] = {}
        self._vao = QOpenGLVertexArrayObject()
        if not self._vao.create():
            raise GpuMosaicUnavailable("OpenGL could not create the mosaic vertex array.")
        self._panels: list[_Resident] = []
        self._detail: GpuDetail | None = None
        # View frame and output pixels per raster index while the view is dragged.
        self._analytic: tuple[ViewFrame, tuple[float, float]] | None = None
        # The ground layer's turn (sky frame) and gain relative to the scene, while dragged.
        self._ground_adjust: tuple[NDArray[np.float64], float] | None = None
        self._frames = 0
        self._layer_fbos: (
            tuple[tuple[int, int], tuple[QOpenGLFramebufferObject, ...]] | None
        ) = None
        self.complete = True  # the last color accumulate drew every wanted page
        self.waiting = False  # it is incomplete, and only `page_ready` can change that
        # Called on a loader thread when a page is read, so the viewer can draw again.
        self.page_ready: Callable[[], object] | None = None
        self._plan: tuple[object, list[_Wanted | None], list[_Visible | None]] | None = None
        # Level factor per drawn panel of the last picture; a layered one lists the sky first.
        self.drawn_factors: tuple[int, ...] = ()
        self.page_uploads = 0
        self._loader: ThreadPoolExecutor | None = None

    def _video_memory(self) -> int | None:
        """Dedicated video memory in bytes (free texture memory on AMD), or None if unknown."""
        gl = self._gl
        for name in (_GL_DEDICATED_VIDMEM_NVX, _GL_TEXTURE_FREE_MEMORY_ATI):
            try:
                value = gl.glGetIntegerv(name)
            except (RuntimeError, TypeError):
                continue
            kib = value[0] if isinstance(value, list | tuple) else value
            if gl.glGetError() == 0 and isinstance(kib, int) and kib > 0:
                return kib * 1024
        gl.glGetError()
        return None

    def budget_for(self, vram_share: float) -> int:
        """The texture budget for a share of the video memory, or 1 GiB when it is unknown."""
        if self.video_memory is None:
            return DEFAULT_TEXTURE_BUDGET
        low, high = VRAM_SHARE_RANGE
        return int(self.video_memory * min(max(vram_share, low), high))

    def set_vram_share(self, vram_share: float) -> None:
        """Change the budget; pages over a lower budget are released now. Needs the context."""
        self.texture_budget = self.budget_for(vram_share)
        self._frames += 1  # between frames, so every page may be released
        self._make_room(0)

    surface: QOffscreenSurface | None = None  # set by `offscreen_compositor`

    @property
    def context(self) -> QOpenGLContext:
        return self._context

    def make_current(self) -> None:
        """Make an offscreen compositor's context current again after other GL work."""
        if self.surface is None or not self._context.makeCurrent(self.surface):
            raise GpuMosaicUnavailable("The compositor's OpenGL context is not available.")

    @property
    def texture_bytes(self) -> int:
        return sum(resident.nbytes for resident in self._panels)

    def resources(self) -> GpuResources:
        """The textures held now, by kind; the total is what the budget bounds."""
        panels = self._panels
        return GpuResources(
            self.renderer,
            self.texture_budget,
            len(panels),
            sum(resident.base.nbytes for resident in panels),
            sum(page.nbytes for resident in panels for page in resident.pages.values()),
            sum(len(resident.pages) for resident in panels),
            sum(resident.geometry.nbytes for resident in panels),
            sum(resident.detail.nbytes for resident in panels if resident.detail is not None),
        )

    @property
    def page_count(self) -> int:
        return sum(len(resident.pages) for resident in self._panels)

    @property
    def panel_count(self) -> int:
        return len(self._panels)

    def set_panels(self, panels: Sequence[GpuPanel]) -> None:
        self.clear()
        try:
            for panel in panels:
                self._panels.append(self._upload(panel))
        except GpuMosaicUnavailable:
            self.clear()
            raise

    def clear(self) -> None:
        for resident in self._panels:
            resident.destroy()
        self._panels.clear()
        self._plan = None
        self._detail = None

    def release(self) -> None:
        self.page_ready = None
        self.clear()
        self._layer_fbos = None
        if self._loader is not None:
            self._loader.shutdown(wait=False, cancel_futures=True)
            self._loader = None
        # Qt may already have destroyed the objects with their context at shutdown.
        if isValid(self._vao):
            self._vao.destroy()
        if isValid(self._program):
            self._program.removeAllShaders()

    def _texture(
        self,
        data: NDArray[np.generic],
        texture_format: QOpenGLTexture.TextureFormat,
        pixel_format: QOpenGLTexture.PixelFormat,
        pixel_type: QOpenGLTexture.PixelType,
    ) -> QOpenGLTexture:
        height, width = data.shape[:2]
        if max(width, height) > self.max_texture_size:
            raise GpuMosaicUnavailable(
                f"A {width} × {height} texture exceeds the OpenGL limit of {self.max_texture_size}."
            )
        texture = QOpenGLTexture(QOpenGLTexture.Target.Target2D)
        texture.setFormat(texture_format)
        texture.setSize(width, height)
        texture.setMipLevels(1)
        texture.setWrapMode(QOpenGLTexture.WrapMode.ClampToEdge)
        nearest = QOpenGLTexture.Filter.Nearest
        texture.setMinMagFilters(nearest, nearest)
        texture.allocateStorage(pixel_format, pixel_type)
        if not texture.isStorageAllocated():
            texture.destroy()
            raise GpuMosaicUnavailable("OpenGL could not allocate a mosaic texture.")
        contiguous = np.ascontiguousarray(data)
        self._gl.glPixelStorei(_GL_UNPACK_ALIGNMENT, 1)
        texture.setData(pixel_format, pixel_type, cast(int, VoidPtr(contiguous.data)))  # type: ignore[arg-type]
        error = self._gl.glGetError()
        if error:
            texture.destroy()
            raise GpuMosaicUnavailable(f"OpenGL mosaic upload failed (0x{error:04x}).")
        return texture

    def _page(self, prepared: PreparedPage, factor: int) -> _Page:
        kind = QOpenGLTexture.TextureFormat
        pixel = QOpenGLTexture.PixelFormat
        number = QOpenGLTexture.PixelType
        image = prepared.image
        layout = (
            (kind.RGB32F, pixel.RGB, number.Float32)
            if image.ndim == 3
            else (kind.R32F, pixel.Red, number.Float32)
        )
        color = self._texture(image, *layout)
        try:
            alpha = self._texture(prepared.mask, kind.R8_UNorm, pixel.Red, number.UInt8)
        except GpuMosaicUnavailable:
            color.destroy()
            raise
        nbytes = _texture_bytes(color) + _texture_bytes(alpha)
        owned = prepared.owned
        return _Page(
            color, alpha, owned[:2], owned, factor, prepared.level_size, nbytes, self._frames
        )

    def _geometry(self, grid: PanelNodeGrid) -> _Geometry:
        kind = QOpenGLTexture.TextureFormat
        pixel = QOpenGLTexture.PixelFormat
        number = QOpenGLTexture.PixelType
        atlas, columns = _atlas(grid)
        textures: list[QOpenGLTexture] = []
        try:
            for data, layout in (
                (grid.nodes, (kind.RG32F, pixel.RG, number.Float32)),
                (grid.cells, (kind.R32I, pixel.Red_Integer, number.Int32)),
                (atlas, (kind.RG32F, pixel.RG, number.Float32)),
            ):
                textures.append(self._texture(data, *layout))
        except GpuMosaicUnavailable:
            for texture in textures:
                texture.destroy()
            raise
        nodes, cells, overrides = textures
        nbytes = sum(_texture_bytes(texture) for texture in textures)
        return _Geometry(grid, (nodes, cells, overrides), columns, nbytes)

    def _upload(self, panel: GpuPanel) -> _Resident:
        geometry = self._geometry(panel.grid)
        try:
            level = GpuLevel(panel.factor, panel.pixels, panel.valid)
            base = self._page(prepare_page(level, (0, 0, *level.size)), panel.factor)
        except GpuMosaicUnavailable:
            geometry.destroy()
            raise
        tonal = panel.correction.tonal if panel.correction is not None else None
        sky = None
        if tonal is not None and tonal.sky is not None:
            try:
                sky = self._texture(
                    tonal.sky.values,
                    QOpenGLTexture.TextureFormat.R8_UNorm,
                    QOpenGLTexture.PixelFormat.Red,
                    QOpenGLTexture.PixelType.UInt8,
                )
            except GpuMosaicUnavailable:
                geometry.destroy()
                base.destroy()
                raise
        return _Resident(
            panel, geometry, base, _Lattice.of(panel.grid),
            sky=sky, sky_bytes=_texture_bytes(sky) if sky is not None else 0,
        )

    @property
    def ground_adjust(self) -> tuple[NDArray[np.float64], float] | None:
        return self._ground_adjust

    def set_ground_adjust(
        self, matrix: NDArray[np.float64] | None, gain: float = 1.0
    ) -> None:
        """Turn the ground panels (layer 1) by ``matrix`` and scale them by ``gain``, or stop.

        The turn acts on the camera models, so it shows only through the analytic chain
        (`set_analytic_view`); the gain scales the ground corrections in every mode.
        Neither rebuilds a texture.
        """
        if matrix is None:
            self._ground_adjust = None
            return
        turn = np.asarray(matrix, dtype=np.float64)
        if turn.shape != (3, 3) or not np.isfinite(turn).all() or not np.isfinite(gain):
            raise ValueError("The ground adjust needs a finite 3x3 turn and gain.")
        identity = np.array_equal(turn, np.eye(3)) and gain == 1.0
        self._ground_adjust = None if identity else (turn, float(gain))

    @property
    def analytic_view(self) -> ViewFrame | None:
        return self._analytic[0] if self._analytic is not None else None

    def set_analytic_view(
        self, frame: ViewFrame | None, raster_scale: tuple[float, float] = (1.0, 1.0)
    ) -> None:
        """Draw camera-model panels through the analytic chain for ``frame``, or stop.

        While set, only panels with a camera model are drawn, from their base level over
        the whole framebuffer, because their node grids describe another view.
        """
        self._analytic = None if frame is None else (frame, raster_scale)

    @property
    def detail(self) -> GpuDetail | None:
        return self._detail

    def set_detail(self, detail: GpuDetail | None) -> None:
        """Use finer node grids inside the detail window; None keeps the overview grids.

        ``detail.grids`` follows the panels of the last `set_panels` call.
        """
        for resident in self._panels:
            resident.drop_detail()
        self._detail = None
        if detail is None:
            return
        if len(detail.grids) != len(self._panels):
            raise ValueError("The detail grids do not match the resident panels.")
        try:
            for resident, grid in zip(self._panels, detail.grids, strict=True):
                if grid is not None:
                    resident.detail = self._geometry(grid)
        except GpuMosaicUnavailable:
            for resident in self._panels:
                resident.drop_detail()
            raise
        self._detail = detail

    def accumulate(
        self,
        size: tuple[int, int],
        view_origin: tuple[float, float],
        view_step: tuple[float, float] = (1.0, 1.0),
        *,
        mode: Literal["color", "coordinates"] = "color",
        panels: Sequence[int] | None = None,
    ) -> None:
        """Draw into the bound RGBA32F framebuffer of ``size``, which the caller clears.

        ``view_origin`` is the raster index at the center of framebuffer pixel (0, 0) and
        ``view_step`` the raster indices per framebuffer pixel (negative to flip an axis).
        Color mode adds ``weight × value`` in RGB and ``weight`` in alpha, and sets
        `complete` to False while pages remain to be uploaded; draw again to refine.
        Coordinates mode draws one panel's base and writes its source x, y and 1.
        """
        chosen = list(range(len(self._panels))) if panels is None else list(panels)
        if mode == "coordinates" and len(chosen) != 1:
            raise ValueError("Coordinates mode draws exactly one panel.")
        self._frames += 1
        frame = _Frame(self._frames, size, perf_counter())
        gl, program = self._gl, self._program
        if mode == "color":
            gl.glEnable(_GL_BLEND)
            gl.glBlendFunc(_GL_ONE, _GL_ONE)
        gl.glEnable(_GL_SCISSOR_TEST)
        factors = []
        try:
            if not program.bind():
                raise GpuMosaicUnavailable("OpenGL could not bind the mosaic shader.")
            self._vao.bind()
            top = max((self._panels[i].panel.weight for i in chosen), default=1.0) or 1.0
            analytic = self._analytic is not None
            clip = None if analytic else self._detail_clip(size, view_origin, view_step)
            paged = mode == "color" and not analytic
            plan, visibles = (
                self._page_plan(size, view_origin, view_step) if paged else ([], [])
            )
            for item, entry in zip(self._panels, plan, strict=False):
                # Before any page is loaded: making room must not drop a page of this view.
                for key in entry.pages if entry is not None else ():
                    if (planned := item.pages.get(key)) is not None:
                        planned.used = frame.number
            for index in chosen:
                resident = self._panels[index]
                if analytic:
                    if _panel_camera(resident.panel) is None:
                        continue
                    scissor: tuple[int, int, int, int] | None = (0, 0, *size)
                else:
                    # The grid region bounds the panel on the raster, so this cheap test
                    # skips panels outside the view; the sample lattice serves paging only.
                    scissor = self._panel_scissor(resident.panel, size, view_origin, view_step)
                if scissor is None:
                    continue
                draws: list[tuple[_Page, tuple[int, int, int, int] | None]] = [
                    (resident.base, scissor)
                ]
                wanted = plan[index] if paged else None
                if wanted is not None:
                    visible = visibles[index]
                    if visible is None:
                        continue
                    pages = self._pages(resident, wanted, frame)
                    if pages is None:
                        pages = self._resident_level(resident, wanted.level, visible, frame)
                    if pages is not None:
                        draws = pages
                if clip is None or resident.detail is None:
                    self._draw(
                        resident, resident.geometry, draws, view_origin, view_step, mode, top, 0
                    )
                else:
                    detail_origin, detail_step, inside = clip
                    self._draw(
                        resident, resident.geometry, draws, view_origin, view_step, mode, top, -1
                    )
                    close = [
                        (page, _intersect(scissor, inside))
                        for page, scissor in draws
                        if scissor is not None
                    ]
                    self._draw(
                        resident, resident.detail, close, detail_origin, detail_step, mode, top, 1
                    )
                if draws:  # no pages means the detector itself is off screen
                    factors.append(draws[0][0].factor)
            self._vao.release()
            program.release()
        finally:
            gl.glDisable(_GL_BLEND)
            gl.glDisable(_GL_SCISSOR_TEST)
        if mode == "color":
            self.complete = frame.complete
            self.waiting = not frame.complete and not frame.ready
            self.drawn_factors = tuple(factors)
            self._make_room(0)
        error = gl.glGetError()
        if error:
            raise GpuMosaicUnavailable(f"OpenGL mosaic render failed (0x{error:04x}).")

    def _detail_clip(
        self, size: tuple[int, int], origin: tuple[float, float], step: tuple[float, float]
    ) -> tuple[tuple[float, float], tuple[float, float], tuple[int, int, int, int]] | None:
        """Detail view mapping and the framebuffer rectangle of the detail window.

        Sets the clip uniforms both passes share. None when no detail window is visible.
        """
        detail = self._detail
        if detail is None:
            return None
        kx, ky = detail.raster_scale
        detail_origin = ((origin[0] + 0.5) * kx - 0.5, (origin[1] + 0.5) * ky - 0.5)
        detail_step = (step[0] * kx, step[1] * ky)
        window = detail.window
        xs = (np.array([window.x, window.x + window.width]) - detail_origin[0]) / detail_step[0]
        ys = (np.array([window.y, window.y + window.height]) - detail_origin[1]) / detail_step[1]
        inside = _scissor(xs, ys, size, margin=1.0)
        if inside is None:
            return None
        gl, location = self._gl, self._program.uniformLocation
        gl.glUniform2f(location(b"clipOrigin"), *detail_origin)
        gl.glUniform2f(location(b"clipStep"), *detail_step)
        gl.glUniform4f(
            location(b"clipWindow"),
            float(window.x),
            float(window.y),
            float(window.x + window.width),
            float(window.y + window.height),
        )
        return detail_origin, detail_step, inside

    @property
    def native_complete(self) -> bool:
        """Whether close views show native pixels in every panel, without a failed read."""
        return bool(self._panels) and all(
            item.panel.native is not None and not item.native_failed for item in self._panels
        )

    def _levels(self, resident: _Resident) -> tuple[GpuLevel | NativePixels, ...]:
        """The usable levels below the base, finest first."""
        panel = resident.panel
        return panel.finer if resident.native_failed else panel.levels

    def _page_plan(
        self,
        size: tuple[int, int],
        origin: tuple[float, float],
        step: tuple[float, float],
    ) -> tuple[list[_Wanted | None], list[_Visible | None]]:
        """The level and pages of every panel for a view, all within the texture budget.

        The plan covers every panel, whichever ones a call draws, so the two layers of a
        scene share one budget. The same view keeps its plan.
        """
        failed = tuple(item.native_failed for item in self._panels)
        key = (size, origin, step, self.texture_budget, failed, self._detail)
        if self._plan is not None and self._plan[0] == key:
            return self._plan[1], self._plan[2]
        fixed = sum(
            item.nbytes - sum(page.nbytes for page in item.pages.values())
            for item in self._panels
        )
        visibles: list[_Visible | None] = []
        for item in self._panels:
            on_screen = self._panel_scissor(item.panel, size, origin, step) is not None
            wants = self._wanted_level(item, step, 1) is not None
            visibles.append(
                self._visible(item, size, origin, step) if on_screen and wants else None
            )
        finest = 1
        while True:
            plan: list[_Wanted | None] = []
            for item, visible in zip(self._panels, visibles, strict=True):
                level = self._wanted_level(item, step, finest)
                if level is None:
                    plan.append(None)
                elif visible is None:
                    plan.append(_Wanted(level, {}))
                else:
                    plan.append(self._wanted_pages(level, visible, size))
            chosen = [wanted for wanted in plan if wanted is not None]
            total = fixed + sum(wanted.nbytes for wanted in chosen)
            if total <= self.texture_budget or not chosen:
                break
            finest = min(wanted.level.factor for wanted in chosen) + 1
        for item, entry in zip(self._panels, plan, strict=True):
            item.drop_pending(entry.pages.keys() if entry is not None else frozenset())
        self._plan = (key, plan, visibles)
        return plan, visibles

    def missing_native_pages(
        self, size: tuple[int, int], origin: tuple[float, float], step: tuple[float, float]
    ) -> list[NativePage]:
        """Native pages of a view that are not in video memory; changes nothing."""
        missing = []
        for item in self._panels:
            level = item.panel.native
            if level is None or self._panel_scissor(item.panel, size, origin, step) is None:
                continue
            visible = self._visible(item, size, origin, step)
            if visible is not None:
                pages = self._wanted_pages(level, visible, size).pages
                missing += [
                    NativePage(level, owned) for key, (owned, _) in pages.items()
                    if key not in item.pages
                ]
        return missing

    def load_native_pages(
        self,
        size: tuple[int, int],
        origin: tuple[float, float],
        step: tuple[float, float],
        read: Callable[[NativePixels, tuple[int, int, int, int]], PreparedPage],
    ) -> None:
        """Put every native page of a view into video memory now, for one complete render."""
        self._frames += 1
        plan, _ = self._page_plan(size, origin, step)
        wanted = [
            (item, item.panel.native, entry)
            for item, entry in zip(self._panels, plan, strict=True)
            if entry is not None and entry.level is item.panel.native
        ]
        for item, _, entry in wanted:
            for key in entry.pages:
                if key in item.pages:
                    item.pages[key].used = self._frames
        for item, level, entry in wanted:
            assert level is not None
            for key, (owned, _) in entry.pages.items():
                if key in item.pages:
                    continue
                if not self._make_room(_page_bytes(level, owned)):
                    raise GpuMosaicUnavailable("The view does not fit into video memory.")
                page = item.pages[key] = self._page(read(level, owned), level.factor)
                page.used = self._frames
                self.page_uploads += 1

    def _wanted_level(
        self, resident: _Resident, view_step: tuple[float, float], finest: int
    ) -> GpuLevel | NativePixels | None:
        """The coarsest finer level not coarser than one framebuffer pixel, or None for base.

        Levels with a factor below ``finest`` are left out.
        """
        panel = resident.panel
        if panel.source_spacing <= 0:
            return None
        spacing = panel.source_spacing * max(abs(view_step[0]), abs(view_step[1]))
        levels = [level for level in self._levels(resident) if level.factor >= finest]
        if spacing >= panel.factor or not levels:
            return None
        chosen = levels[0]
        for level in levels:
            if level.factor <= spacing:
                chosen = level
        return chosen

    def _visible(
        self,
        resident: _Resident,
        size: tuple[int, int],
        origin: tuple[float, float],
        step: tuple[float, float],
    ) -> _Visible | None:
        """Samples of the panel's visible part; None when it does not reach the detector.

        They come from the stored lattice. Only a close view of a domain edge, where the
        lattice is coarser than `_LATTICE` samples over the view and some of its samples
        have no source position, evaluates the node grid again.
        """
        panel, lattice = resident.panel, resident.lattice
        region = panel.grid.region
        corners_x = (origin[0], origin[0] + size[0] * step[0])
        corners_y = (origin[1], origin[1] + size[1] * step[1])
        left = max(region.x, floor(min(corners_x)))
        right = min(region.x + region.width - 1, ceil(max(corners_x)))
        top = max(region.y, floor(min(corners_y)))
        bottom = min(region.y + region.height - 1, ceil(max(corners_y)))
        if right < left or bottom < top:
            return None
        at_x, stride_x = _covering(lattice.columns, left, right)
        at_y, stride_y = _covering(lattice.rows, top, bottom)
        usable = lattice.usable[np.ix_(at_y, at_x)]
        dense = max(right - left, bottom - top) < _LATTICE_STEP * (_LATTICE - 1)
        if dense and not usable.all():
            columns = np.unique(np.rint(np.linspace(left, right, _LATTICE)).astype(np.int64))
            rows = np.unique(np.rint(np.linspace(top, bottom, _LATTICE)).astype(np.int64))
            grid_y, grid_x = np.meshgrid(rows, columns, indexing="ij")
            x, y, found = panel.grid.evaluate(grid_x.ravel(), grid_y.ravel())
            source = np.column_stack((x, y)).reshape(*grid_x.shape, 2)
            usable = found.reshape(grid_x.shape)
            distance = 0.0
            for axis in (0, 1):
                if grid_x.shape[axis] > 1:
                    delta = np.diff(source, axis=axis).reshape(-1, 2)
                    finite = np.isfinite(delta).all(axis=1)
                    if finite.any():
                        distance = max(distance, float(np.hypot(*delta[finite].T).max()))
        else:
            columns, rows = lattice.columns[at_x], lattice.rows[at_y]
            source = lattice.source[np.ix_(at_y, at_x)]
            # A stride of n steps moves at most n times the largest single step under it.
            x0, x1, y0, y1 = at_x[0], at_x[-1], at_y[0], at_y[-1]
            distance = max(
                stride_x * float(lattice.across[y0 : y1 + 1, x0:x1].max(initial=0.0)),
                stride_y * float(lattice.down[y0:y1, x0 : x1 + 1].max(initial=0.0)),
            )
        if not usable.any():
            return None
        pixels = np.empty_like(source)
        pixels[..., 0] = (columns - origin[0]) / step[0]
        pixels[..., 1] = ((rows - origin[1]) / step[1])[:, None]
        spacing_x = float(np.diff(columns).max(initial=1))
        spacing_y = float(np.diff(rows).max(initial=1))
        screen_step = max(spacing_x / abs(step[0]), spacing_y / abs(step[1]))
        return _Visible(source[usable], pixels[usable], distance, screen_step)

    def _panel_scissor(
        self,
        panel: GpuPanel,
        size: tuple[int, int],
        origin: tuple[float, float],
        step: tuple[float, float],
    ) -> tuple[int, int, int, int] | None:
        region = panel.grid.region
        xs = (np.array([region.x - 0.5, region.x + region.width - 0.5]) - origin[0]) / step[0]
        ys = (np.array([region.y - 0.5, region.y + region.height - 0.5]) - origin[1]) / step[1]
        return _scissor(xs, ys, size, margin=1.0)

    def _wanted_pages(
        self, level: GpuLevel | NativePixels, visible: _Visible, frame_size: tuple[int, int]
    ) -> _Wanted:
        """The pages of ``level`` under the visible part of a panel, with their scissors."""
        factor = level.factor
        size = self.page_size
        if not isinstance(level, GpuLevel):
            size = min(size, NATIVE_PAGE_SIZE)
        width, height = level.size
        level_xy = (visible.source - 0.5 * (factor - 1)) / factor
        margin = visible.step / factor + 2
        page_x = np.floor(level_xy[:, 0] / size).astype(np.int64)
        page_y = np.floor(level_xy[:, 1] / size).astype(np.int64)
        columns = range(
            max(0, floor((level_xy[:, 0].min() - margin) / size)),
            min(floor((level_xy[:, 0].max() + margin) / size), (width - 1) // size) + 1,
        )
        rows = range(
            max(0, floor((level_xy[:, 1].min() - margin) / size)),
            min(floor((level_xy[:, 1].max() + margin) / size), (height - 1) // size) + 1,
        )
        pages = {}
        for row in rows:
            for column in columns:
                near = (np.abs(page_x - column) <= 1) & (np.abs(page_y - row) <= 1)
                scissor = None
                if near.any():
                    scissor = _scissor(
                        visible.pixels[near, 0],
                        visible.pixels[near, 1],
                        frame_size,
                        margin=visible.screen_step + 1,
                    )
                owned = (
                    column * size,
                    row * size,
                    min((column + 1) * size, width),
                    min((row + 1) * size, height),
                )
                pages[factor, column, row] = (owned, scissor)
        return _Wanted(level, pages)

    def _pages(
        self, resident: _Resident, wanted: _Wanted, frame: _Frame, *, load: bool = True
    ) -> list[tuple[_Page, tuple[int, int, int, int] | None]] | None:
        """The planned pages with their scissors, or None until all are resident."""
        result: list[tuple[_Page, tuple[int, int, int, int] | None]] = []
        ready = True
        for key, (owned, scissor) in wanted.pages.items():
            page = resident.pages.get(key)
            if page is None and load:
                page = self._load_page(resident, key, wanted.level, owned, frame)
                if page is not None:
                    resident.pages[key] = page
            if page is None:
                ready = False
                continue
            page.used = frame.number
            result.append((page, scissor))
        return result if ready else None

    def _resident_level(
        self,
        resident: _Resident,
        wanted: GpuLevel | NativePixels,
        visible: _Visible,
        frame: _Frame,
    ) -> list[tuple[_Page, tuple[int, int, int, int] | None]] | None:
        """The finest level coarser than ``wanted`` whose pages are all resident already."""
        for level in self._levels(resident):
            if level.factor > wanted.factor and any(
                key[0] == level.factor for key in resident.pages
            ):
                coarser = self._wanted_pages(level, visible, frame.size)
                pages = self._pages(resident, coarser, frame, load=False)
                if pages is not None:
                    return pages
        return None

    def _load_page(
        self,
        resident: _Resident,
        key: _PageKey,
        level: GpuLevel | NativePixels,
        owned: tuple[int, int, int, int],
        frame: _Frame,
    ) -> _Page | None:
        """Upload a page prepared off the GUI thread, or start preparing it.

        A loader thread reads and masks pages; this thread only uploads them, within
        `UPLOAD_SECONDS` per call after the first. Waiting pages leave the frame incomplete.
        A native page that cannot be read turns that level off for
        its panel: the file may be gone, and the stored levels still show it.
        """
        estimate = _page_bytes(level, owned)
        future = resident.pending.get(key)
        if future is None:
            if resident.native_failed and level is resident.panel.native:
                return None
            if not self._make_room(estimate):
                # The plan fits, so only stand-in levels drawn in this frame are in the way.
                frame.complete, frame.ready = False, True
                return None
            if sum(len(item.pending) for item in self._panels) < MAX_PENDING_PAGES:
                if self._loader is None:
                    self._loader = ThreadPoolExecutor(
                        max_workers=LOADER_THREADS, thread_name_prefix="gpu-mosaic-pages"
                    )
                future = resident.pending[key] = self._loader.submit(prepare_page, level, owned)
                future.add_done_callback(self._note_page)
            frame.complete = False
            return None
        if not future.done():
            frame.complete = False
            return None
        if frame.uploads and perf_counter() - frame.started > UPLOAD_SECONDS:
            frame.complete, frame.ready = False, True
            return None
        del resident.pending[key]
        try:
            prepared = future.result()
        except Exception as error:  # a file reader may raise anything for a damaged file
            if level is not resident.panel.native:
                raise GpuMosaicUnavailable(
                    f"A finer preview level could not be read. {error}"
                ) from error
            _LOG.warning("A panel's native pixels could not be read. %s", error)
            resident.native_failed = True
            frame.complete, frame.ready = False, True
            return None
        if not self._make_room(estimate):
            frame.complete, frame.ready = False, True
            return None
        page = self._page(prepared, level.factor)
        frame.uploads += 1
        self.page_uploads += 1
        return page

    def _note_page(self, future: Future[PreparedPage]) -> None:
        ready = self.page_ready
        if ready is not None and not future.cancelled():
            ready()

    def _make_room(self, nbytes: int) -> bool:
        """Evict the least recently drawn pages not used this frame until ``nbytes`` fit."""
        while self.texture_bytes + nbytes > self.texture_budget:
            candidates = [
                (page.used, resident, key)
                for resident in self._panels
                for key, page in resident.pages.items()
                if page.used < self._frames
            ]
            if not candidates:
                return False
            _, resident, key = min(candidates, key=lambda item: item[0])
            resident.pages.pop(key).destroy()
        return True

    def render(
        self,
        size: tuple[int, int],
        view_origin: tuple[float, float],
        view_step: tuple[float, float] = (1.0, 1.0),
        *,
        mode: Literal["color", "coordinates"] = "color",
        panels: Sequence[int] | None = None,
        refine: bool = False,
        view: LayerView = "composite",
        alpha_sigma: float = ALPHA_SIGMA_PX,
    ) -> NDArray[np.float32]:
        """Render a view offscreen and read it back as YX4 float32 (row 0 = framebuffer row 0).

        ``refine`` repeats the draw until every wanted page is resident. A scene with ground
        panels (layer 1) renders its sky and ground panels into two targets and blends them
        in a final pass, returning value in RGB and 1 in A where covered; ``view`` picks the
        composite, either layer alone, the 50/50 check or the alpha raster, and
        ``alpha_sigma`` is the blend edge in framebuffer pixels. Other scenes ignore both.
        """
        if mode == "color" and self.layered:
            return self._render_layers(
                size, view_origin, view_step, panels, refine, view, alpha_sigma
            )
        width, height = size
        fbo = accumulation_target(size)
        gl = self._gl
        if not fbo.bind():
            raise GpuMosaicUnavailable("OpenGL could not bind the mosaic accumulation target.")
        try:
            gl.glViewport(0, 0, width, height)
            while True:
                gl.glClearColor(0.0, 0.0, 0.0, 0.0)
                gl.glClear(_GL_COLOR_BUFFER_BIT)
                self.accumulate(size, view_origin, view_step, mode=mode, panels=panels)
                if not refine or self.complete or mode != "color":
                    break
            pixels = np.empty((height, width, 4), dtype=np.float32)
            gl.glPixelStorei(_GL_PACK_ALIGNMENT, 1)
            gl.glReadPixels(
                0,
                0,
                width,
                height,
                _GL_RGBA,
                _GL_FLOAT,
                cast(int, VoidPtr(pixels.data)),  # type: ignore[arg-type]
            )
            error = gl.glGetError()
            if error:
                raise GpuMosaicUnavailable(f"OpenGL mosaic readback failed (0x{error:04x}).")
            return pixels
        finally:
            fbo.release()
            del fbo

    def context_is_lost(self) -> bool:
        """True after a driver reset, when a readback may hold zeros without any error.

        Qt asks the driver in every ``makeCurrent`` of a context with reset notification.
        """
        return self.surface is not None and not self._context.makeCurrent(self.surface)

    @property
    def layered(self) -> bool:
        """Whether the panels hold a ground layer (a Sky + Ground scene)."""
        return any(item.panel.layer for item in self._panels)

    def _layer_targets(self, size: tuple[int, int]) -> tuple[QOpenGLFramebufferObject, ...]:
        """The sky, ground and row coverage targets, kept while the size stays the same."""
        cached = self._layer_fbos
        if cached is None or cached[0] != size:
            self._layer_fbos = None
            cached = self._layer_fbos = (
                size, tuple(accumulation_target(size) for _ in range(3))
            )
        return cached[1]

    def blend_layers(
        self,
        size: tuple[int, int],
        view_origin: tuple[float, float],
        view_step: tuple[float, float],
        target: QOpenGLFramebufferObject,
        *,
        panels: Sequence[int] | None = None,
        refine: bool = False,
        view: LayerView = "composite",
        alpha_sigma: float = ALPHA_SIGMA_PX,
    ) -> None:
        """Draw the sky and ground layers, then blend one layer ``view`` into ``target``.

        ``target`` is a cleared RGBA32F framebuffer of ``size``; it receives value in RGB
        and 1 in A where covered, which the viewer's resolve pass reads like a weight sum.
        ``alpha_sigma`` is the blend edge in framebuffer pixels.
        """
        width, height = size
        gl = self._gl
        waiting = True
        wanted = set(range(len(self._panels))) if panels is None else set(panels)
        *layers, row_coverage = self._layer_targets(size)
        complete = True
        factors: tuple[int, ...] = ()
        for layer, fbo in enumerate(layers):
            chosen = [
                i for i, item in enumerate(self._panels)
                if item.panel.layer == layer and i in wanted
            ]
            if not fbo.bind():
                raise GpuMosaicUnavailable("OpenGL could not bind a layer target.")
            gl.glViewport(0, 0, width, height)
            while True:
                gl.glClearColor(0.0, 0.0, 0.0, 0.0)
                gl.glClear(_GL_COLOR_BUFFER_BIT)
                if chosen:
                    self.accumulate(size, view_origin, view_step, panels=chosen)
                if not refine or self.complete or not chosen:
                    break
            if chosen and not self.complete:
                complete, waiting = False, waiting and self.waiting
            factors += self.drawn_factors if chosen else ()
            fbo.release()
        self.complete, self.waiting = complete, not complete and waiting
        self.drawn_factors = factors
        sigma = max(float(alpha_sigma), 1e-3)
        radius = int(_ALPHA_TRUNCATE * sigma + 0.5)
        smoothed = view in ("composite", "alpha")
        if smoothed:
            self._smooth_rows(size, layers[1], row_coverage, sigma, radius)
        if not target.bind():
            raise GpuMosaicUnavailable("OpenGL could not bind the layer blend target.")
        gl.glViewport(0, 0, width, height)
        program = self._blend
        if not program.bind():
            raise GpuMosaicUnavailable("OpenGL could not bind the layer blend shader.")
        self._vao.bind()
        inputs = [("skyLayer", layers[0]), ("groundLayer", layers[1])]
        inputs.append(("rowCoverage", row_coverage if smoothed else layers[1]))
        for unit, (name, fbo) in enumerate(inputs):
            gl.glActiveTexture(_GL_TEXTURE0 + unit)
            gl.glBindTexture(_GL_TEXTURE_2D, fbo.texture())
            gl.glUniform1i(program.uniformLocation(name.encode()), unit)
        choices = {"composite": 0, "sky": 1, "ground": 2, "horizon-check": 3, "alpha": 4}
        gl.glUniform1i(program.uniformLocation(b"view"), choices[view])
        gl.glUniform1f(program.uniformLocation(b"sigma"), sigma)
        gl.glUniform1i(program.uniformLocation(b"radius"), radius)
        gl.glDrawArrays(_GL_TRIANGLES, 0, 3)
        self._vao.release()
        program.release()
        for unit in (2, 1, 0):
            gl.glActiveTexture(_GL_TEXTURE0 + unit)
            gl.glBindTexture(_GL_TEXTURE_2D, 0)

    def _smooth_rows(
        self,
        size: tuple[int, int],
        ground: QOpenGLFramebufferObject,
        target: QOpenGLFramebufferObject,
        sigma: float,
        radius: int,
    ) -> None:
        """Write the ground coverage, smoothed along the rows, into ``target``."""
        gl, program = self._gl, self._smooth
        if not target.bind():
            raise GpuMosaicUnavailable("OpenGL could not bind the blend edge target.")
        gl.glViewport(0, 0, *size)
        if not program.bind():
            raise GpuMosaicUnavailable("OpenGL could not bind the blend edge shader.")
        self._vao.bind()
        gl.glActiveTexture(_GL_TEXTURE0)
        gl.glBindTexture(_GL_TEXTURE_2D, ground.texture())
        gl.glUniform1i(program.uniformLocation(b"groundLayer"), 0)
        gl.glUniform1f(program.uniformLocation(b"sigma"), sigma)
        gl.glUniform1i(program.uniformLocation(b"radius"), radius)
        gl.glDrawArrays(_GL_TRIANGLES, 0, 3)
        self._vao.release()
        program.release()
        gl.glBindTexture(_GL_TEXTURE_2D, 0)
        target.release()

    def _render_layers(
        self,
        size: tuple[int, int],
        view_origin: tuple[float, float],
        view_step: tuple[float, float],
        panels: Sequence[int] | None,
        refine: bool,
        view: LayerView,
        alpha_sigma: float,
    ) -> NDArray[np.float32]:
        width, height = size
        gl = self._gl
        out = accumulation_target(size)
        try:
            if not out.bind():
                raise GpuMosaicUnavailable("OpenGL could not bind the layer blend target.")
            gl.glViewport(0, 0, width, height)
            gl.glClearColor(0.0, 0.0, 0.0, 0.0)
            gl.glClear(_GL_COLOR_BUFFER_BIT)
            self.blend_layers(
                size, view_origin, view_step, out,
                panels=panels, refine=refine, view=view, alpha_sigma=alpha_sigma,
            )
            pixels = np.empty((height, width, 4), dtype=np.float32)
            gl.glPixelStorei(_GL_PACK_ALIGNMENT, 1)
            gl.glReadPixels(
                0, 0, width, height, _GL_RGBA, _GL_FLOAT,
                cast(int, VoidPtr(pixels.data)),  # type: ignore[arg-type]
            )
            error = gl.glGetError()
            if error:
                raise GpuMosaicUnavailable(f"OpenGL layer blend failed (0x{error:04x}).")
            return pixels
        finally:
            out.release()

    def _draw(
        self,
        resident: _Resident,
        geometry: _Geometry,
        pages: Sequence[tuple[_Page, tuple[int, int, int, int] | None]],
        view_origin: tuple[float, float],
        view_step: tuple[float, float],
        mode: str,
        top_weight: float,
        clip_mode: int,
    ) -> None:
        """Draw one panel's pages of one level inside their scissors.

        The panel's values are set once; a page changes only its textures and its place, as
        a close view draws dozens of pages and each value set costs time on the GUI thread.
        """
        shown = [(page, scissor) for page, scissor in pages if scissor is not None]
        if not shown:
            return
        gl, program, panel = self._gl, self._program, resident.panel
        grid, location = geometry.grid, self._location
        first = shown[0][0]
        textures: tuple[QOpenGLTexture, ...] = (*geometry.textures, first.image, first.validity)
        names: tuple[bytes, ...] = (b"nodes", b"cells", b"overrides", b"image", b"validity")
        if resident.sky is not None:
            textures, names = (*textures, resident.sky), (*names, b"skyWeight")
        for unit, (name, texture) in enumerate(zip(names, textures, strict=True)):
            texture.bind(unit)
            gl.glUniform1i(location(name), unit)
        correction = panel.correction or PanelCorrection()
        adjust = self._ground_adjust if panel.layer == 1 else None
        if adjust is not None:
            correction = correction.scaled(adjust[1])
        gl.glUniform1i(location(b"spacing"), grid.spacing)
        gl.glUniform2i(location(b"phase"), *grid.phase)
        gl.glUniform2i(location(b"firstCell"), *grid.first_cell)
        gl.glUniform1i(location(b"atlasColumns"), geometry.atlas_columns)
        gl.glUniform1i(location(b"clipMode"), clip_mode)
        gl.glUniform2f(location(b"viewOrigin"), *view_origin)
        gl.glUniform2f(location(b"viewStep"), *view_step)
        gl.glUniform1f(location(b"factor"), float(first.factor))
        gl.glUniform2i(location(b"levelSize"), *first.level_size)
        gl.glUniform2f(location(b"sourceSize"), *(float(v) for v in panel.source_size))
        gl.glUniform1f(location(b"weight"), panel.weight / top_weight)
        gl.glUniform1f(location(b"feather"), panel.feather)
        gl.glUniform1f(location(b"gain"), correction.gain)
        gl.glUniform3f(location(b"background"), *correction.background)
        _set_tonal_uniforms(gl, location, correction.tonal, mono=panel.pixels.ndim == 2)
        gl.glUniform1i(location(b"hasSky"), int(resident.sky is not None))
        gl.glUniform1i(location(b"mono"), int(panel.pixels.ndim == 2))
        gl.glUniform1i(location(b"mode"), int(mode == "coordinates"))
        camera = _panel_camera(panel)
        if self._analytic is not None and camera is not None:
            frame, raster_scale = self._analytic
            assert panel.warp is not None
            gl.glUniform1i(location(b"analytic"), 1)
            gl.glUniform2f(location(b"rasterScale"), *raster_scale)
            gl.glUniform2f(location(b"outputShift"), *panel.warp.shift)
            model = camera.camera
            if adjust is not None:
                turned = Rotation.from_matrix(adjust[0] @ model.matrix).as_rotvec()
                model = replace(model, rotation_vector=(
                    float(turned[0]), float(turned[1]), float(turned[2])
                ))
            set_analytic_uniforms(gl, program, frame, model)
        else:
            gl.glUniform1i(location(b"analytic"), 0)
        origin, owned = location(b"pageOrigin"), location(b"owned")
        for page, scissor in shown:
            page.image.bind(3)
            page.validity.bind(4)
            gl.glUniform2i(origin, *page.origin)
            gl.glUniform4i(owned, *page.owned)
            gl.glScissor(*scissor)
            gl.glDrawArrays(_GL_TRIANGLES, 0, 3)
        textures = (*textures[:3], shown[-1][0].image, shown[-1][0].validity, *textures[5:])
        for unit, texture in enumerate(textures):
            texture.release(unit)

    def _location(self, name: bytes) -> int:
        """The place of a mosaic shader value; asking the driver every time is slow."""
        place = self._locations.get(name)
        if place is None:
            place = self._locations[name] = self._program.uniformLocation(name)
        return place


def _panel_camera(panel: GpuPanel) -> CameraGeometry | None:
    geometry = panel.warp.geometry if panel.warp is not None else None
    return geometry if isinstance(geometry, CameraGeometry) else None


def accumulation_target(size: tuple[int, int]) -> QOpenGLFramebufferObject:
    """Create an RGBA32F framebuffer for `GpuMosaicCompositor.accumulate`."""
    fbo_format = QOpenGLFramebufferObjectFormat()
    fbo_format.setInternalTextureFormat(_GL_RGBA32F)
    fbo = QOpenGLFramebufferObject(QSize(*size), fbo_format)
    if not fbo.isValid():
        raise GpuMosaicUnavailable("OpenGL could not create the mosaic accumulation target.")
    return fbo


def offscreen_surface() -> QOffscreenSurface:
    """A surface for `offscreen_compositor`; Qt wants it created on the GUI thread."""
    surface_format = QSurfaceFormat()
    surface_format.setRenderableType(QSurfaceFormat.RenderableType.OpenGL)
    surface_format.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
    surface_format.setVersion(3, 3)
    surface_format.setOption(QSurfaceFormat.FormatOption.ResetNotification)
    surface = QOffscreenSurface()
    surface.setFormat(surface_format)
    surface.create()
    return surface


@contextmanager
def offscreen_compositor(
    surface: QOffscreenSurface | None = None,
) -> Iterator[GpuMosaicCompositor]:
    """Open a compositor on a private offscreen OpenGL 3.3 core context.

    Needs a running QGuiApplication on a platform with OpenGL. A given ``surface`` stays
    the caller's, so another thread than the GUI's can open the context on it.
    """
    owned = surface is None
    if surface is None:
        surface = offscreen_surface()
    context = QOpenGLContext()
    context.setFormat(surface.requestedFormat())
    if not surface.isValid() or not context.create() or not context.makeCurrent(surface):
        if owned:
            surface.destroy()
        raise GpuMosaicUnavailable("No OpenGL 3.3 core context is available.")
    compositor = None
    try:
        compositor = GpuMosaicCompositor(context)
        compositor.surface = surface
        yield compositor
    finally:
        if compositor is not None:
            compositor.release()
        context.doneCurrent()
        if owned:
            surface.destroy()
