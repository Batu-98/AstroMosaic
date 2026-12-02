"""GLSL form of the analytic camera-model warp (R4b).

The functions mirror `astromosaic.geometry.analytic_warp` line for line. This module renders
source coordinates into an RGBA32F target for the parity check against the float64 model;
the compositor will call the same GLSL functions while the center, roll or projection is
dragged.
"""

from __future__ import annotations

from typing import cast

import numpy as np
from numpy.typing import NDArray
from PySide6.QtGui import QOpenGLContext
from PySide6.QtOpenGL import QOpenGLShader, QOpenGLShaderProgram, QOpenGLVertexArrayObject
from shiboken6 import VoidPtr

from astromosaic.geometry.analytic_warp import ViewFrame
from astromosaic.geometry.camera import PanelCamera
from astromosaic.ui.analytic_glsl import ANALYTIC_GLSL, set_analytic_uniforms
from astromosaic.ui.gpu_mosaic import GpuMosaicUnavailable, accumulation_target

_GL_RGBA = 0x1908
_GL_FLOAT = 0x1406
_GL_TRIANGLES = 0x0004
_GL_COLOR_BUFFER_BIT = 0x4000
_GL_PACK_ALIGNMENT = 0x0D05

_VERTEX = """#version 330 core
void main() {
    vec2 uv = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    gl_Position = vec4(2.0 * uv - 1.0, 0.0, 1.0);
}
"""

_COORDINATES = (
    "#version 330 core\n"
    + ANALYTIC_GLSL
    + """
uniform vec2 viewOrigin;
uniform vec2 viewStep;
out vec4 color;
void main() {
    vec2 pixel = viewOrigin + (gl_FragCoord.xy - 0.5) * viewStep;
    vec2 source;
    color = analyticSource(pixel, source) ? vec4(source, 1.0, 0.0) : vec4(0.0);
}
"""
)


class AnalyticCoordinates:
    """Render analytic source coordinates on the current OpenGL 3.3 context."""

    def __init__(self, context: QOpenGLContext) -> None:
        self._gl = context.functions()
        program = self._program = QOpenGLShaderProgram()
        shader = QOpenGLShader.ShaderTypeBit
        if not (
            program.addShaderFromSourceCode(shader.Vertex, _VERTEX)
            and program.addShaderFromSourceCode(shader.Fragment, _COORDINATES)
            and program.link()
        ):
            raise GpuMosaicUnavailable(f"Analytic warp shader build failed. {program.log()}")
        self._vao = QOpenGLVertexArrayObject()
        if not self._vao.create():
            raise GpuMosaicUnavailable("OpenGL could not create the analytic vertex array.")

    def render(
        self,
        frame: ViewFrame,
        camera: PanelCamera,
        size: tuple[int, int],
        view_origin: tuple[float, float],
        view_step: tuple[float, float],
    ) -> tuple[NDArray[np.float32], NDArray[np.float32], NDArray[np.bool_]]:
        """Source x, y and validity for output pixels ``view_origin + index * view_step``."""
        width, height = size
        fbo = accumulation_target(size)
        gl = self._gl
        if not fbo.bind():
            raise GpuMosaicUnavailable("OpenGL could not bind the analytic coordinate target.")
        try:
            gl.glViewport(0, 0, width, height)
            gl.glClearColor(0.0, 0.0, 0.0, 0.0)
            gl.glClear(_GL_COLOR_BUFFER_BIT)
            self._program.bind()
            self._vao.bind()
            location = self._program.uniformLocation
            gl.glUniform2f(location(b"viewOrigin"), *view_origin)
            gl.glUniform2f(location(b"viewStep"), *view_step)
            set_analytic_uniforms(gl, self._program, frame, camera)
            gl.glDrawArrays(_GL_TRIANGLES, 0, 3)
            self._vao.release()
            self._program.release()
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
                raise GpuMosaicUnavailable(f"OpenGL coordinate readback failed (0x{error:04x}).")
        finally:
            fbo.release()
            del fbo
        return pixels[..., 0], pixels[..., 1], pixels[..., 2] > 0.5

    def release(self) -> None:
        self._vao.destroy()
        self._program.removeAllShaders()
