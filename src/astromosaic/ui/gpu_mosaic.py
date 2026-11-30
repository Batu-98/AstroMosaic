"""Composite mosaic panels on the GPU from node grids and pyramid levels (R4a core).

The compositor maps each output pixel through the panel's verified warp node grid,
samples the panel's pyramid level with four `texelFetch` reads and full-support
coverage (as `resampling.sample_visual`), applies the panel correction and adds
``weight × value`` and ``weight`` into an RGBA32F target. Export stays on the CPU.
It needs a current OpenGL 3.3 core context; failures raise `GpuMosaicUnavailable`
so callers can use the CPU preview.
"""

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from math import ceil
from typing import Literal, cast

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
from shiboken6 import VoidPtr, isValid

from astromosaic.geometry.node_grid import MISSING, MISSING_LIMIT, PanelNodeGrid
from astromosaic.photometry import PanelCorrection
from astromosaic.pipeline.gpu_scene import GpuPanel

__all__ = ["GpuMosaicCompositor", "GpuMosaicUnavailable", "GpuPanel", "offscreen_compositor"]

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
_GL_MAX_TEXTURE_SIZE = 0x0D33
_SOFTWARE_RENDERERS = ("llvmpipe", "softpipe", "software", "gdi generic", "swiftshader")
_ATLAS_EDGE = 4096  # override atlas width in texels

_VERTEX = """#version 330 core
void main() {
    vec2 uv = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    gl_Position = vec4(2.0 * uv - 1.0, 0.0, 1.0);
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
uniform vec2 sourceSize;
uniform float weight;
uniform float gain;
uniform vec3 background;
uniform int mono;
uniform int mode;
out vec4 result;

const float MISSING_LIMIT = {MISSING_LIMIT:.1e};

vec4 catmullRom(float t) {{
    float t2 = t * t;
    float t3 = t2 * t;
    return 0.5 * vec4(-t3 + 2.0 * t2 - t, 3.0 * t3 - 5.0 * t2 + 2.0,
                      -3.0 * t3 + 4.0 * t2 + t, t3 - t2);
}}

bool sourcePixel(vec2 raster, out vec2 source) {{
    vec2 global = raster + vec2(phase);
    ivec2 cell = ivec2(floor(global / float(spacing)));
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
    ivec2 offset = ivec2(floor(global)) - cell * spacing;
    int slot = state - 1;
    ivec2 atlas = ivec2(slot % atlasColumns, slot / atlasColumns) * spacing + offset;
    source = texelFetch(overrides, atlas, 0).rg;
    return source.x > MISSING_LIMIT;
}}

float normalized(float value, float length) {{
    return 2.0 * clamp(value, 0.0, length - 1.0) / max(length - 1.0, 1.0) - 1.0;
}}

void main() {{
    vec2 raster = viewOrigin + (gl_FragCoord.xy - 0.5) * viewStep;
    vec2 source;
    if (!sourcePixel(raster, source)) {{
        discard;
    }}
    if (mode == 1) {{
        result = vec4(source, 1.0, 0.0);
        return;
    }}
    // A reduced pixel i averages source pixels [i f, (i + 1) f); its center is i f + (f - 1) / 2.
    vec2 level = (source - 0.5 * (factor - 1.0)) / factor;
    ivec2 size = textureSize(validity, 0);
    if (any(lessThan(level, vec2(-0.5))) || any(greaterThanEqual(level, vec2(size) - 0.5))) {{
        discard;
    }}
    vec2 position = clamp(level, vec2(0.0), vec2(size - 1));
    ivec2 base = ivec2(floor(position));
    vec2 fraction = position - vec2(base);
    float support = 0.0;
    vec3 value = vec3(0.0);
    for (int dy = 0; dy < 2; ++dy) {{
        for (int dx = 0; dx < 2; ++dx) {{
            ivec2 tap = base + ivec2(dx, dy);
            float w = (dx == 0 ? 1.0 - fraction.x : fraction.x)
                    * (dy == 0 ? 1.0 - fraction.y : fraction.y);
            if (w > 0.0 && all(lessThan(tap, size)) && texelFetch(validity, tap, 0).r > 0.5) {{
                vec4 texel = texelFetch(image, tap, 0);
                support += w;
                value += w * (mono != 0 ? texel.rrr : texel.rgb);
            }}
        }}
    }}
    if (support < 1.0 - 1e-5) {{
        discard;
    }}
    value = value / support * gain + background.x
          + background.y * normalized(source.x, sourceSize.x)
          + background.z * normalized(source.y, sourceSize.y);
    result = vec4(weight * value, weight);
}}
"""


class GpuMosaicUnavailable(RuntimeError):
    """The GPU compositor cannot run here; use the CPU preview."""


@dataclass(slots=True)
class _Resident:
    panel: GpuPanel
    textures: tuple[QOpenGLTexture, ...]  # nodes, cells, overrides, image, validity
    atlas_columns: int

    @property
    def bytes(self) -> int:
        return sum(_texture_bytes(texture) for texture in self.textures)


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


class GpuMosaicCompositor:
    """Draw resident panels into a float accumulation target.

    Create, use and release it with the same OpenGL context current.
    """

    def __init__(self, context: QOpenGLContext) -> None:
        if context.format().version() < (3, 3):
            raise GpuMosaicUnavailable("The GPU mosaic viewer needs OpenGL 3.3.")
        self._context = context
        self._gl: QOpenGLFunctions = context.functions()
        renderer = str(self._gl.glGetString(_GL_RENDERER) or "").lower()
        if any(name in renderer for name in _SOFTWARE_RENDERERS):
            raise GpuMosaicUnavailable(f"Software OpenGL renderer: {renderer}.")
        self.max_texture_size = int(cast(int, self._gl.glGetIntegerv(_GL_MAX_TEXTURE_SIZE)))
        program = self._program = QOpenGLShaderProgram()
        shader = QOpenGLShader.ShaderTypeBit
        if not (
            program.addShaderFromSourceCode(shader.Vertex, _VERTEX)
            and program.addShaderFromSourceCode(shader.Fragment, _FRAGMENT)
            and program.link()
        ):
            raise GpuMosaicUnavailable(f"GPU mosaic shader build failed. {program.log()}")
        self._vao = QOpenGLVertexArrayObject()
        if not self._vao.create():
            raise GpuMosaicUnavailable("OpenGL could not create the mosaic vertex array.")
        self._panels: list[_Resident] = []

    @property
    def texture_bytes(self) -> int:
        return sum(resident.bytes for resident in self._panels)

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
            for texture in resident.textures:
                if isValid(texture):
                    texture.destroy()
        self._panels.clear()

    def release(self) -> None:
        self.clear()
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

    def _upload(self, panel: GpuPanel) -> _Resident:
        kind = QOpenGLTexture.TextureFormat
        pixel = QOpenGLTexture.PixelFormat
        number = QOpenGLTexture.PixelType
        grid = panel.grid
        atlas, columns = _atlas(grid)
        image = np.where(
            panel.valid if panel.pixels.ndim == 2 else panel.valid[..., None], panel.pixels, 0
        ).astype(np.float32)
        rgb = image.ndim == 3
        if rgb and image.shape[-1] != 3:
            raise ValueError("GPU mosaic panels must have one or three channels.")
        textures: list[QOpenGLTexture] = []
        try:
            for data, layout in (
                (grid.nodes, (kind.RG32F, pixel.RG, number.Float32)),
                (grid.cells, (kind.R32I, pixel.Red_Integer, number.Int32)),
                (atlas, (kind.RG32F, pixel.RG, number.Float32)),
                (
                    image,
                    (kind.RGB32F, pixel.RGB, number.Float32)
                    if rgb
                    else (kind.R32F, pixel.Red, number.Float32),
                ),
                (panel.valid.astype(np.uint8) * 255, (kind.R8_UNorm, pixel.Red, number.UInt8)),
            ):
                textures.append(self._texture(data, *layout))
        except GpuMosaicUnavailable:
            for texture in textures:
                texture.destroy()
            raise
        return _Resident(panel, tuple(textures), columns)

    @property
    def panel_count(self) -> int:
        return len(self._panels)

    def accumulate(
        self,
        view_origin: tuple[float, float],
        view_step: tuple[float, float] = (1.0, 1.0),
        *,
        mode: Literal["color", "coordinates"] = "color",
        panels: Sequence[int] | None = None,
    ) -> None:
        """Draw into the bound RGBA32F framebuffer and viewport, which the caller clears.

        ``view_origin`` is the raster index at the center of framebuffer pixel (0, 0) and
        ``view_step`` the raster indices per framebuffer pixel (negative to flip an axis).
        Color mode adds ``weight × value`` in RGB and ``weight`` in alpha. Coordinates mode
        draws one panel and writes its source x, y and 1 where it maps.
        """
        chosen = list(range(len(self._panels))) if panels is None else list(panels)
        if mode == "coordinates" and len(chosen) != 1:
            raise ValueError("Coordinates mode draws exactly one panel.")
        gl, program = self._gl, self._program
        if mode == "color":
            gl.glEnable(_GL_BLEND)
            gl.glBlendFunc(_GL_ONE, _GL_ONE)
        try:
            if not program.bind():
                raise GpuMosaicUnavailable("OpenGL could not bind the mosaic shader.")
            self._vao.bind()
            top = max((self._panels[i].panel.weight for i in chosen), default=1.0) or 1.0
            for index in chosen:
                self._draw(self._panels[index], view_origin, view_step, mode, top)
            self._vao.release()
            program.release()
        finally:
            gl.glDisable(_GL_BLEND)
        error = gl.glGetError()
        if error:
            raise GpuMosaicUnavailable(f"OpenGL mosaic render failed (0x{error:04x}).")

    def render(
        self,
        size: tuple[int, int],
        view_origin: tuple[float, float],
        view_step: tuple[float, float] = (1.0, 1.0),
        *,
        mode: Literal["color", "coordinates"] = "color",
        panels: Sequence[int] | None = None,
    ) -> NDArray[np.float32]:
        """Render a view offscreen and read it back as YX4 float32 (row 0 = framebuffer row 0)."""
        width, height = size
        fbo = accumulation_target(size)
        gl = self._gl
        if not fbo.bind():
            raise GpuMosaicUnavailable("OpenGL could not bind the mosaic accumulation target.")
        try:
            gl.glViewport(0, 0, width, height)
            gl.glClearColor(0.0, 0.0, 0.0, 0.0)
            gl.glClear(_GL_COLOR_BUFFER_BIT)
            self.accumulate(view_origin, view_step, mode=mode, panels=panels)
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

    def _draw(
        self,
        resident: _Resident,
        view_origin: tuple[float, float],
        view_step: tuple[float, float],
        mode: str,
        top_weight: float,
    ) -> None:
        gl, program, panel = self._gl, self._program, resident.panel
        grid = panel.grid
        names = (b"nodes", b"cells", b"overrides", b"image", b"validity")
        for unit, (name, texture) in enumerate(zip(names, resident.textures, strict=True)):
            texture.bind(unit)
            gl.glUniform1i(program.uniformLocation(name), unit)
        correction = panel.correction or PanelCorrection()
        location = program.uniformLocation
        gl.glUniform1i(location(b"spacing"), grid.spacing)
        gl.glUniform2i(location(b"phase"), *grid.phase)
        gl.glUniform2i(location(b"firstCell"), *grid.first_cell)
        gl.glUniform1i(location(b"atlasColumns"), resident.atlas_columns)
        gl.glUniform2f(location(b"viewOrigin"), *view_origin)
        gl.glUniform2f(location(b"viewStep"), *view_step)
        gl.glUniform1f(location(b"factor"), float(panel.factor))
        gl.glUniform2f(location(b"sourceSize"), *(float(v) for v in panel.source_size))
        gl.glUniform1f(location(b"weight"), panel.weight / top_weight)
        gl.glUniform1f(location(b"gain"), correction.gain)
        gl.glUniform3f(location(b"background"), *correction.background)
        gl.glUniform1i(location(b"mono"), int(panel.pixels.ndim == 2))
        gl.glUniform1i(location(b"mode"), int(mode == "coordinates"))
        gl.glDrawArrays(_GL_TRIANGLES, 0, 3)
        for unit, texture in enumerate(resident.textures):
            texture.release(unit)


def accumulation_target(size: tuple[int, int]) -> QOpenGLFramebufferObject:
    """Create an RGBA32F framebuffer for `GpuMosaicCompositor.accumulate`."""
    fbo_format = QOpenGLFramebufferObjectFormat()
    fbo_format.setInternalTextureFormat(_GL_RGBA32F)
    fbo = QOpenGLFramebufferObject(QSize(*size), fbo_format)
    if not fbo.isValid():
        raise GpuMosaicUnavailable("OpenGL could not create the mosaic accumulation target.")
    return fbo


@contextmanager
def offscreen_compositor() -> Iterator[GpuMosaicCompositor]:
    """Open a compositor on a private offscreen OpenGL 3.3 core context.

    Needs a running QGuiApplication on a platform with OpenGL.
    """
    surface_format = QSurfaceFormat()
    surface_format.setRenderableType(QSurfaceFormat.RenderableType.OpenGL)
    surface_format.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
    surface_format.setVersion(3, 3)
    surface = QOffscreenSurface()
    surface.setFormat(surface_format)
    surface.create()
    context = QOpenGLContext()
    context.setFormat(surface_format)
    if not surface.isValid() or not context.create() or not context.makeCurrent(surface):
        surface.destroy()
        raise GpuMosaicUnavailable("No OpenGL 3.3 core context is available.")
    compositor = None
    try:
        compositor = GpuMosaicCompositor(context)
        yield compositor
    finally:
        if compositor is not None:
            compositor.release()
        context.doneCurrent()
        surface.destroy()
