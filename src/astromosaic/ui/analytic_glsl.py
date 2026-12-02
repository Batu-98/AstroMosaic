"""GLSL functions of the analytic camera-model warp (R4b).

They mirror `astromosaic.geometry.analytic_warp` line for line: ``analyticSource`` maps an
output pixel to a source pixel of one panel through the view frame and the panel camera.
"""

from __future__ import annotations

from PySide6.QtGui import QOpenGLFunctions
from PySide6.QtOpenGL import QOpenGLShaderProgram

from astromosaic.geometry.analytic_warp import LENS_CODES, PROJECTION_CODES, ViewFrame
from astromosaic.geometry.camera import PanelCamera
from astromosaic.geometry.panini import PaniniPlane

_FLOAT_MAX = 3.0e38

ANALYTIC_GLSL = """
const float PI = 3.14159265358979;
uniform int projection;
uniform vec2 gridCenter;
uniform float stepRad;
uniform float paniniDistance;
uniform float paniniLimit;
uniform vec3 panelRow0;
uniform vec3 panelRow1;
uniform vec3 panelRow2;
uniform int lensType;
uniform float focal;
uniform vec2 principal;
uniform vec3 distortion;
uniform float fieldLimit;
uniform float monotonicLimit;

bool viewDirection(vec2 pixel, out vec3 direction) {
    float u = (pixel.x - gridCenter.x) * stepRad;
    float v = (pixel.y - gridCenter.y) * stepRad;
    direction = vec3(0.0);
    if (projection == 0) {
        direction = vec3(u, v, 1.0);
        return true;
    }
    if (projection <= 2) {
        float rho = length(vec2(u, v));
        float theta;
        if (projection == 1) {
            if (rho > 2.0) return false;
            theta = 2.0 * asin(min(rho * 0.5, 1.0));
        } else {
            theta = 2.0 * atan(rho * 0.5);
        }
        float ratio = rho > 0.0 ? sin(theta) / rho : 1.0;
        direction = vec3(u * ratio, v * ratio, cos(theta));
        return true;
    }
    float lon = u;
    float lat = v;
    if (projection == 4) {
        if (abs(v) > 1.0) return false;
        lat = asin(clamp(v, -1.0, 1.0));
    } else if (projection == 5) {
        lat = 2.0 * atan(exp(v)) - 0.5 * PI;
    } else if (projection == 6) {
        float d = paniniDistance;
        float k = (u / (d + 1.0)) * (u / (d + 1.0));
        float discriminant = k * k * d * d - (k + 1.0) * (k * d * d - 1.0);
        if (discriminant < 0.0) return false;
        float cosLon = (-k * d + sqrt(discriminant)) / (k + 1.0);
        float scale = (d + 1.0) / (d + cosLon);
        lon = atan(u, scale * cosLon);
        lat = atan(v / scale);
        if (!(abs(lon) < paniniLimit)) return false;
    }
    if (!(abs(lon) < PI) || !(abs(lat) <= 0.5 * PI)) return false;
    float cosLat = cos(lat);
    direction = vec3(cosLat * sin(lon), sin(lat), cosLat * cos(lon));
    return true;
}

bool lensPixel(vec3 ray, out vec2 source) {
    source = vec2(0.0);
    float planar = length(ray.xy);
    float theta = atan(planar, ray.z);
    if (!(theta < fieldLimit)) return false;
    float radius;
    if (lensType == 0) radius = tan(theta);
    else if (lensType == 1) radius = theta;
    else if (lensType == 2) radius = 2.0 * sin(0.5 * theta);
    else radius = 2.0 * tan(0.5 * theta);
    if (!(radius < monotonicLimit)) return false;
    float s = radius * radius;
    float distorted = radius * (1.0 + s * (distortion.x + s * (distortion.y + s * distortion.z)));
    float scale = planar > 0.0 ? distorted / planar : 0.0;
    source = principal + focal * ray.xy * scale;
    return true;
}

bool analyticSource(vec2 pixel, out vec2 source) {
    vec3 direction;
    source = vec2(0.0);
    if (!viewDirection(pixel, direction)) return false;
    vec3 ray = vec3(dot(panelRow0, direction), dot(panelRow1, direction),
                    dot(panelRow2, direction));
    return lensPixel(ray, source);
}
"""


def set_analytic_uniforms(
    gl: QOpenGLFunctions, program: QOpenGLShaderProgram, frame: ViewFrame, camera: PanelCamera
) -> None:
    """Load the view frame and one panel's camera into the analytic GLSL uniforms."""
    location = program.uniformLocation
    lens = camera.intrinsics
    matrix = frame.panel_matrix(camera)
    gl.glUniform1i(location(b"projection"), PROJECTION_CODES[frame.projection])
    gl.glUniform2f(location(b"gridCenter"), *frame.center)
    gl.glUniform1f(location(b"stepRad"), frame.step)
    gl.glUniform1f(location(b"paniniDistance"), frame.panini_distance)
    gl.glUniform1f(location(b"paniniLimit"), PaniniPlane(frame.panini_distance).max_longitude)
    for index, name in enumerate((b"panelRow0", b"panelRow1", b"panelRow2")):
        gl.glUniform3f(location(name), *(float(value) for value in matrix[index]))
    gl.glUniform1i(location(b"lensType"), LENS_CODES[lens.projection])
    gl.glUniform1f(location(b"focal"), lens.focal_px)
    gl.glUniform2f(location(b"principal"), *lens.principal_point)
    gl.glUniform3f(location(b"distortion"), lens.k1, lens.k2, lens.k3)
    gl.glUniform1f(location(b"fieldLimit"), lens.field_limit)
    gl.glUniform1f(location(b"monotonicLimit"), min(lens._monotonic_limit, _FLOAT_MAX))
