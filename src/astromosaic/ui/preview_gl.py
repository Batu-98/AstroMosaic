"""OpenGL display of a sky preview.

A frame that carries a GPU scene is composited on the GPU at the view's resolution
(R4a viewer). Other frames, and any GPU compositor failure, use the projected CPU frame.
"""

import logging
from collections import deque
from collections.abc import Callable
from time import perf_counter
from typing import cast

import numpy as np
from numpy.typing import NDArray
from PySide6.QtCore import QRectF, Signal, Slot
from PySide6.QtGui import QSurfaceFormat, QVector4D
from PySide6.QtOpenGL import (
    QOpenGLFramebufferObject,
    QOpenGLShader,
    QOpenGLShaderProgram,
    QOpenGLTexture,
    QOpenGLVertexArrayObject,
)
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from shiboken6 import VoidPtr

from astromosaic.display import DisplayFrame
from astromosaic.geometry.analytic_warp import ViewFrame
from astromosaic.geometry.camera_sky import CameraGeometry
from astromosaic.photometry.photo import (
    LUMINANCE,
    NEUTRAL_COLOR,
    SHADOW_FADE,
    PhotoColor,
    channel_midtones,
)
from astromosaic.pipeline.composition import LayerView
from astromosaic.pipeline.gpu_scene import GpuDetail, GpuScene
from astromosaic.ui.gpu_mosaic import (
    DEFAULT_VRAM_SHARE,
    GpuMosaicCompositor,
    GpuMosaicUnavailable,
    GpuResources,
    accumulation_target,
)

BACKGROUND_RGB = (15, 20, 27)
_GL_COLOR_BUFFER_BIT = 0x4000
_GL_TRIANGLES = 0x0004
_GL_BLEND = 0x0BE2
_GL_FRAMEBUFFER = 0x8D40
_GL_TEXTURE0 = 0x84C0
_GL_TEXTURE_2D = 0x0DE1
_FRAME_HISTORY = 240
_VERTEX = """#version 150
out vec2 viewUV;
void main() {
    vec2 uv = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    viewUV = vec2(uv.x, 1.0 - uv.y);
    gl_Position = vec4(2.0 * uv - 1.0, 0.0, 1.0);
}
"""
_FRAGMENT = """#version 150
uniform sampler2D mosaic;
uniform vec4 imageRect;
uniform vec3 midtones;  // per channel, with the photo color
uniform int encodeSRGB;
in vec2 viewUV;
out vec4 color;
void main() {
    vec2 uv = (viewUV - imageRect.xy) / imageRect.zw;
    vec4 pixel = texture(mosaic, uv);
    if (any(lessThan(uv, vec2(0.0))) || any(greaterThanEqual(uv, vec2(1.0)))) {
        discard;
    }
    if (textureLod(mosaic, uv, 0.0).a == 0.0) {
        discard;
    }
    if (pixel.a == 0.0) {
        discard;
    }
    // Coverage-premultiplied mip levels average only the valid samples.
    vec3 x = clamp(pixel.rgb / pixel.a, 0.0, 1.0);
    vec3 stretched = ((midtones - 1.0) * x) / (((2.0 * midtones - 1.0) * x) - midtones);
    if (encodeSRGB != 0) {
        stretched = mix(
            12.92 * stretched,
            1.055 * pow(stretched, vec3(1.0 / 2.4)) - 0.055,
            greaterThan(stretched, vec3(0.0031308))
        );
    }
    color = vec4(stretched, 1.0);
}
"""
_RESOLVE_VERTEX = _VERTEX.replace("#version 150", "#version 330 core")
# Same tone as the CPU frame: gains, neutral shadows, linked levels, stretch and sRGB.
_RESOLVE = f"""#version 330 core
const vec3 LUMINANCE = vec3{LUMINANCE};
const vec2 SHADOW_FADE = vec2{SHADOW_FADE};
""" + """
uniform float shadowLevel;  // 0 keeps the color of the shadows
uniform sampler2D accumulation;
uniform vec2 levels;
uniform vec3 gains;  // Auto color, which the levels include
uniform vec3 midtones;  // per channel, with the photo color
uniform int preserve;
uniform int encodeSRGB;
out vec4 color;
void main() {
    vec4 sum = texelFetch(accumulation, ivec2(gl_FragCoord.xy), 0);
    if (sum.a <= 0.0) {
        discard;
    }
    vec3 x = gains * sum.rgb / sum.a;
    if (shadowLevel > 0.0) {
        float light = dot(x, vec3(1.0 / 3.0));
        x = mix(vec3(dot(x, LUMINANCE)), x,
                smoothstep(SHADOW_FADE.x * shadowLevel, SHADOW_FADE.y * shadowLevel, light));
    }
    if (preserve != 0) {
        x = clamp(x, 0.0, 1.0);
    } else {
        if (levels.x == levels.y) {
            x = vec3(0.5);
        } else {
            x = clamp((x - levels.x) / (levels.y - levels.x), 0.0, 1.0);
        }
    }
    // Midtones of 0.5 keep the value, as Preserve Tone without a color does.
    x = ((midtones - 1.0) * x) / (((2.0 * midtones - 1.0) * x) - midtones);
    if (encodeSRGB != 0) {
        x = clamp(x, 0.0, 1.0);
        x = mix(12.92 * x, 1.055 * pow(x, vec3(1.0 / 2.4)) - 0.055,
                greaterThan(x, vec3(0.0031308)));
    }
    color = vec4(x, 1.0);
}
"""


def view_mapping(
    image: QRectF, raster: tuple[int, int], device: tuple[int, int], ratio: float
) -> tuple[tuple[float, float], tuple[float, float]]:
    """Raster index at framebuffer pixel (0, 0) and per pixel, for a bottom-up framebuffer.

    ``image`` is the output grid's rectangle in logical widget pixels; raster index ``r``
    covers output pixels ``[r, r + 1) * output / raster``.
    """
    sx = raster[0] / image.width()
    sy = raster[1] / image.height()
    origin = (
        (0.5 / ratio - image.x()) * sx - 0.5,
        ((device[1] - 0.5) / ratio - image.y()) * sy - 0.5,
    )
    return origin, (sx / ratio, -sy / ratio)


class OpenGLPreview(QOpenGLWidget):
    failed = Signal(str)
    scene_lost = Signal(str)  # the layered scene failed; the CPU frame is shown instead
    resources_changed = Signal()  # the GPU scene's resident textures changed
    native_lost = Signal()  # a panel's native pixels could not be read for a close view
    _page_ready = Signal()  # from a loader thread: a page of the scene is read

    def __init__(
        self, image_rect: Callable[[], QRectF], paint_overlay: Callable[[], None] | None = None
    ) -> None:
        super().__init__()
        format = QSurfaceFormat()
        format.setRenderableType(QSurfaceFormat.RenderableType.OpenGL)
        format.setVersion(3, 3)
        format.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
        self.setFormat(format)
        self._image_rect = image_rect
        self._paint_overlay = paint_overlay
        self._program: QOpenGLShaderProgram | None = None
        self._texture: QOpenGLTexture | None = None
        self._vao: QOpenGLVertexArrayObject | None = None
        self._frame: DisplayFrame | None = None
        self._uploaded: tuple[DisplayFrame | None, bool] = (None, False)
        self._midtones = (0.5, 0.5, 0.5)
        self._preserve_tone = False
        self._failed = False
        self._compositor: GpuMosaicCompositor | None = None
        self._resolve: QOpenGLShaderProgram | None = None
        self._accumulation: QOpenGLFramebufferObject | None = None
        self._scene: GpuScene | None = None
        # The view frame of a sky drag and the scene it applies to.
        self._analytic: tuple[GpuScene, ViewFrame] | None = None
        self._detail: GpuDetail | None = None  # wanted detail grids of the current scene
        self._layer_view: LayerView = "composite"  # the view a layered scene draws
        # The ground layer's turn and gain relative to the shown scene (S4b ground drag).
        self._ground_adjust: tuple[GpuScene, NDArray[np.float64], float] | None = None
        self._scene_failed = False
        self.scene_reason = ""
        self.scene_upload_seconds = 0.0
        self.frame_seconds: deque[float] = deque(maxlen=_FRAME_HISTORY)
        self.measure_frames = False  # finish each frame so the timings include GPU work
        self._resources: GpuResources | None = None
        self._vram_share = DEFAULT_VRAM_SHARE
        # What the accumulation target holds, once complete; the same view needs no new blend.
        self._blended: tuple[tuple[object, ...], tuple[object, ...]] | None = None
        self.native_drawn = False  # the last frame showed native pixels
        self._page_ready.connect(self.update)

    @property
    def scene_active(self) -> bool:
        """True while frames come from the GPU scene rather than the CPU frame."""
        frame = self._frame
        return (
            frame is not None
            and frame.gpu_scene is not None
            and frame.gpu_scene is self._scene
            and not self._scene_failed
        )

    @property
    def native_ready(self) -> bool:
        """Whether close views of the shown frame come from native pixels in every panel."""
        frame = self._frame
        scene = frame.gpu_scene if frame is not None else None
        if scene is None or self._scene_failed:
            return False
        if scene is self._scene and self._compositor is not None:
            return self._compositor.native_complete
        return all(panel.native is not None for panel in scene.panels)

    @property
    def scene_detail(self) -> GpuDetail | None:
        """The detail grids set for the displayed scene, drawn from the next paint."""
        detail = self._detail
        frame = self._frame
        if detail is None or frame is None or detail.scene is not frame.gpu_scene:
            return None
        return detail

    def analytic_ready(self) -> bool:
        """Whether the shown scene can follow a sky drag: every panel has a camera model."""
        frame = self._frame
        scene = frame.gpu_scene if frame is not None else None
        return (
            self.scene_active
            and scene is not None
            and all(
                panel.warp is not None and isinstance(panel.warp.geometry, CameraGeometry)
                for panel in scene.panels
            )
        )

    def set_analytic_view(self, view: ViewFrame | None) -> None:
        """Draw the shown scene through the analytic warp for ``view``, or stop.

        The view lasts until another scene is shown, so a finished drag stays in place
        while the preview rebuilds its node grids.
        """
        frame = self._frame
        scene = frame.gpu_scene if frame is not None else None
        self._analytic = None if view is None or scene is None else (scene, view)
        self.update()

    def set_ground_adjust(self, matrix: NDArray[np.float64] | None, gain: float = 1.0) -> None:
        """Turn the shown scene's ground panels by ``matrix`` (sky frame) and scale them by
        ``gain``, or stop. The turn shows through the analytic view; no texture is rebuilt.
        The adjust lasts until another scene is shown."""
        frame = self._frame
        scene = frame.gpu_scene if frame is not None else None
        self._ground_adjust = (
            None if matrix is None or scene is None
            else (scene, np.asarray(matrix, dtype=np.float64), float(gain))
        )
        self.update()

    def set_vram_share(self, vram_share: float) -> None:
        """Set the share of video memory the mosaic textures may hold."""
        self._vram_share = vram_share
        compositor = self._compositor
        if compositor is not None and self.context() is not None:
            self.makeCurrent()
            try:
                compositor.set_vram_share(vram_share)
            finally:
                self.doneCurrent()
            self._note_resources(compositor)
            self.update()

    def set_layer_view(self, view: LayerView) -> None:
        """Draw ``view`` of a layered scene from the next paint, without a new upload."""
        if view != self._layer_view:
            self._layer_view = view
            self.update()

    def set_scene_detail(self, detail: GpuDetail | None) -> None:
        """Use finer node grids of the displayed scene inside their window."""
        self._detail = detail
        self.update()

    @property
    def texture_bytes(self) -> int:
        return self._compositor.texture_bytes if self._compositor is not None else 0

    @property
    def gpu_resources(self) -> GpuResources | None:
        """Video memory of the displayed GPU scene after the last paint, or None."""
        return self._resources if self.scene_active else None

    def _note_resources(self, compositor: GpuMosaicCompositor) -> None:
        resources = compositor.resources()
        if resources != self._resources:
            self._resources = resources
            self.resources_changed.emit()

    def initializeGL(self) -> None:
        self._failed = False
        self.context().aboutToBeDestroyed.connect(self.release_resources)
        program = self._program = QOpenGLShaderProgram()
        shader = QOpenGLShader.ShaderTypeBit
        if not (
            program.addShaderFromSourceCode(shader.Vertex, _VERTEX)
            and program.addShaderFromSourceCode(shader.Fragment, _FRAGMENT)
            and program.link()
        ):
            self._fail(f"Preview shader build failed. {program.log()}")
            return
        self._vao = QOpenGLVertexArrayObject()
        if not self._vao.create():
            self._fail("OpenGL could not create the preview vertex array.")

    def set_display(
        self, frame: DisplayFrame | None, midtones: float, *, preserve_tone: bool = False,
        color: PhotoColor = NEUTRAL_COLOR,
    ) -> None:
        self._frame = frame
        level = 0.5 if preserve_tone else midtones
        self._midtones = (
            (level, level, level) if color.is_neutral else channel_midtones(level, color)
        )
        self._preserve_tone = preserve_tone
        if (
            frame is None
            and self.isValid()
            and (self._texture is not None or self._compositor is not None)
        ):
            self.makeCurrent()
            try:
                self._drop_texture()
                self._drop_scene()
            finally:
                self.doneCurrent()
        self.update()

    def _drop_texture(self) -> None:
        if self._texture is not None:
            self._texture.destroy()
            self._texture = None
        self._uploaded = (None, False)

    def _upload(self, frame: DisplayFrame | None) -> None:
        self._drop_texture()
        if frame is None:
            return
        texture = self._texture = QOpenGLTexture(QOpenGLTexture.Target.Target2D)
        texture.setFormat(QOpenGLTexture.TextureFormat.RGBA32F)
        texture.setSize(*frame.size)
        texture.setWrapMode(QOpenGLTexture.WrapMode.ClampToEdge)
        texture.setMipLevels(texture.maximumMipLevels())
        filtering = QOpenGLTexture.Filter
        texture.setMinMagFilters(filtering.NearestMipMapNearest, filtering.Nearest)
        rgba = QOpenGLTexture.PixelFormat.RGBA
        float32 = QOpenGLTexture.PixelType.Float32
        texture.allocateStorage(rgba, float32)
        if not texture.isStorageAllocated():
            raise RuntimeError("OpenGL could not allocate the preview texture.")
        # Qt consumes the read-only float buffer while this frame holds it alive.
        pixels = (
            frame.preserved_rgba
            if self._preserve_tone and frame.preserved_rgba is not None
            else frame.rgba
        )
        pointer = VoidPtr(pixels.data)  # type: ignore[arg-type]
        texture.setData(rgba, float32, cast(int, pointer))
        error = self.context().functions().glGetError()
        if error:
            raise RuntimeError(f"OpenGL preview upload failed (0x{error:04x}).")
        self._uploaded = (frame, self._preserve_tone)

    def paintGL(self) -> None:
        functions = self.context().functions()
        r, g, b = BACKGROUND_RGB
        functions.glClearColor(r / 255, g / 255, b / 255, 1.0)
        functions.glClear(_GL_COLOR_BUFFER_BIT)
        # QPainter overlays and the compositor leave blending enabled; the image draws opaque.
        functions.glDisable(_GL_BLEND)
        program, vao = self._program, self._vao
        if self._failed or program is None or vao is None:
            return
        started = perf_counter()
        scene = self._frame.gpu_scene if self._frame is not None else None
        rect = self._image_rect()
        if scene is not None and not rect.isEmpty() and self._paint_scene(scene, rect):
            if self.measure_frames:
                functions.glFinish()
                self.frame_seconds.append(perf_counter() - started)
            if self._compositor is not None:
                self._note_resources(self._compositor)
            if self._paint_overlay is not None:
                self._paint_overlay()
            return
        if (self._frame, self._preserve_tone) != self._uploaded:
            try:
                self._upload(self._frame)
            except (RuntimeError, TypeError) as error:
                self._fail(str(error))
                return
        texture = self._texture
        rect = self._image_rect()
        if texture is None or rect.isEmpty():
            return
        if not program.bind():
            self._fail("OpenGL could not bind the preview shader.")
            return
        width, height = self.width(), self.height()
        functions.glUniform1i(program.uniformLocation(b"mosaic"), 0)
        functions.glUniform3f(program.uniformLocation(b"midtones"), *self._midtones)
        functions.glUniform1i(
            program.uniformLocation(b"encodeSRGB"),
            int(self._frame is not None and self._frame.photo_levels is not None),
        )
        program.setUniformValue(
            program.uniformLocation(b"imageRect"),
            QVector4D(
                rect.x() / width, rect.y() / height, rect.width() / width, rect.height() / height
            ),
        )
        texture.bind(0)
        vao.bind()
        functions.glDrawArrays(_GL_TRIANGLES, 0, 3)
        vao.release()
        texture.release(0)
        program.release()
        if self._paint_overlay is not None:
            self._paint_overlay()

    def _scene_ready(self, scene: GpuScene) -> GpuMosaicCompositor | None:
        if self._scene_failed:
            return None
        try:
            if self._compositor is None:
                self._compositor = GpuMosaicCompositor(self.context(), vram_share=self._vram_share)
                self._compositor.page_ready = self._page_ready.emit
                resolve = self._resolve = QOpenGLShaderProgram()
                shader = QOpenGLShader.ShaderTypeBit
                if not (
                    resolve.addShaderFromSourceCode(shader.Vertex, _RESOLVE_VERTEX)
                    and resolve.addShaderFromSourceCode(shader.Fragment, _RESOLVE)
                    and resolve.link()
                ):
                    raise GpuMosaicUnavailable(f"The resolve shader failed. {resolve.log()}")
            if scene is not self._scene:
                started = perf_counter()
                self._scene = None
                self._blended = None
                self._compositor.set_panels(scene.panels)
                self._scene = scene
                self.scene_upload_seconds = perf_counter() - started
        except GpuMosaicUnavailable as error:
            self._disable_scene(str(error))
            return None
        return self._compositor

    def _disable_scene(self, reason: str) -> None:
        """Keep the CPU frame display after a GPU compositor failure."""
        self._scene_failed = True
        self.scene_reason = reason
        logging.getLogger(__name__).info(
            "GPU mosaic viewer unavailable; using the CPU preview. %s", reason
        )
        self._drop_scene()
        self.scene_lost.emit(reason)

    def _drop_scene(self) -> None:
        if self._compositor is not None:
            self._compositor.release()
            self._compositor = None
        self._resolve = None
        self._accumulation = None
        self._blended = None
        self.native_drawn = False
        self._scene = None
        self._resources = None

    def _paint_scene(self, scene: GpuScene, rect: QRectF) -> bool:
        compositor = self._scene_ready(scene)
        resolve, vao, frame = self._resolve, self._vao, self._frame
        if compositor is None or resolve is None or vao is None or frame is None:
            return False
        functions = self.context().functions()
        ratio = self.devicePixelRatioF()
        device = (max(1, round(self.width() * ratio)), max(1, round(self.height() * ratio)))
        try:
            target = self._accumulation
            if target is None or (target.width(), target.height()) != device:
                self._accumulation = None
                self._blended = None
                target = self._accumulation = accumulation_target(device)
            analytic = self._analytic
            if analytic is not None and analytic[0] is not scene:
                analytic = self._analytic = None
            if analytic is None:
                compositor.set_analytic_view(None)
            else:
                scale = (
                    scene.output_size[0] / scene.raster_size[0],
                    scene.output_size[1] / scene.raster_size[1],
                )
                compositor.set_analytic_view(analytic[1], scale)
            adjust = self._ground_adjust
            if adjust is not None and adjust[0] is not scene:
                adjust = self._ground_adjust = None
            if adjust is None:
                compositor.set_ground_adjust(None)
            else:
                compositor.set_ground_adjust(adjust[1], adjust[2])
            detail = self.scene_detail if analytic is None else None
            if compositor.detail is not detail:
                compositor.set_detail(detail)
            origin, step = view_mapping(rect, scene.raster_size, device, ratio)
            setup = (detail, analytic, adjust)
            view = (self._layer_view, origin, step, compositor.texture_budget)
            done = self._blended
            if (
                done is None
                or done[1] != view
                or any(old is not new for old, new in zip(done[0], setup, strict=True))
            ):
                self._blend_scene(compositor, scene, target, device, origin, step)
                if compositor.complete:
                    self._blended = setup, view
        except GpuMosaicUnavailable as error:
            functions.glBindFramebuffer(_GL_FRAMEBUFFER, self.defaultFramebufferObject())
            self._disable_scene(str(error))
            return False
        functions.glBindFramebuffer(_GL_FRAMEBUFFER, self.defaultFramebufferObject())
        functions.glViewport(0, 0, *device)
        if not resolve.bind():
            self._disable_scene("OpenGL could not bind the resolve shader.")
            return False
        levels = frame.tone_levels or (0.0, 1.0)
        functions.glActiveTexture(_GL_TEXTURE0)
        functions.glBindTexture(_GL_TEXTURE_2D, target.texture())
        functions.glUniform1i(resolve.uniformLocation(b"accumulation"), 0)
        functions.glUniform2f(resolve.uniformLocation(b"levels"), *levels)
        functions.glUniform3f(resolve.uniformLocation(b"midtones"), *self._midtones)
        functions.glUniform3f(
            resolve.uniformLocation(b"gains"), *(frame.gains or (1.0, 1.0, 1.0))
        )
        shadows = frame.shadow_level if frame.neutral_shadows else None
        functions.glUniform1f(resolve.uniformLocation(b"shadowLevel"), shadows or 0.0)
        functions.glUniform1i(resolve.uniformLocation(b"preserve"), int(self._preserve_tone))
        functions.glUniform1i(
            resolve.uniformLocation(b"encodeSRGB"), int(frame.photo_levels is not None)
        )
        vao.bind()
        functions.glDrawArrays(_GL_TRIANGLES, 0, 3)
        vao.release()
        functions.glBindTexture(_GL_TEXTURE_2D, 0)
        resolve.release()
        return True

    def _blend_scene(
        self,
        compositor: GpuMosaicCompositor,
        scene: GpuScene,
        target: QOpenGLFramebufferObject,
        device: tuple[int, int],
        origin: tuple[float, float],
        step: tuple[float, float],
    ) -> None:
        """Draw the panels into ``target``; the tone step then needs only this picture."""
        self._blended = None
        native = compositor.native_complete
        if not target.bind():
            raise GpuMosaicUnavailable("OpenGL could not bind the accumulation target.")
        functions = self.context().functions()
        functions.glViewport(0, 0, *device)
        functions.glClearColor(0.0, 0.0, 0.0, 0.0)
        functions.glClear(_GL_COLOR_BUFFER_BIT)
        if compositor.layered:
            # The blend edge is ``alpha_sigma`` output pixels, drawn in framebuffer pixels.
            output_per_pixel = abs(step[0]) * scene.raster_scale[0]
            compositor.blend_layers(
                device, origin, step, target,
                view=self._layer_view,
                alpha_sigma=scene.alpha_sigma / max(output_per_pixel, 1e-9),
            )
        else:
            compositor.accumulate(device, origin, step)
        if not compositor.complete and not compositor.waiting:
            self.update()  # a page can be uploaded now; a page being read reports itself
        drawn = 1 in compositor.drawn_factors
        if drawn != self.native_drawn:
            self.native_drawn = drawn
            self.resources_changed.emit()
        if native and not compositor.native_complete:
            self.native_lost.emit()

    def _fail(self, reason: str) -> None:
        self._failed = True
        self.failed.emit(reason)

    @Slot()
    def release_resources(self) -> None:
        if self._program is None:
            return
        self.makeCurrent()
        try:
            if self._vao is not None:
                self._vao.destroy()
                self._vao = None
            self._drop_texture()
            self._drop_scene()
            self._program = None
        finally:
            self.doneCurrent()
