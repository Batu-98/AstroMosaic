"""Create, prepare and export saved projects through the headless CLI."""

from __future__ import annotations

import json
import logging
import signal
import sys
import warnings
from argparse import ArgumentParser, ArgumentTypeError, BooleanOptionalAction, Namespace
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager, nullcontext
from dataclasses import asdict, replace
from pathlib import Path
from tempfile import mkdtemp
from threading import current_thread, main_thread
from types import FrameType
from typing import TYPE_CHECKING, TextIO

from astromosaic.cli.render_options import (
    add_render_options,
    panel_assignments,
    panel_files,
    project_render_options,
    with_render_reporting,
)
from astromosaic.cli.solve_options import add_solve_options, solve_options

if TYPE_CHECKING:
    from astromosaic.alignment.ground_offset import GroundOffset
    from astromosaic.astrometry.solve import SolveOptions
    from astromosaic.astrometry.solve_budget import SolveBudget
    from astromosaic.core.job import JobContext
    from astromosaic.core.masks import ForegroundTag, SourceMask
    from astromosaic.photometry.photo import PhotoTone
    from astromosaic.pipeline.halpha import HalphaReport
    from astromosaic.pipeline.mosaic import MosaicResult
    from astromosaic.storage.project import MosaicProject

_REPORT_VERSION = 1


def _halpha_value(name: str, kind: Callable[[str], float]) -> Callable[[str], float]:
    """The argument type of one H-alpha setting, with the range that the settings check."""

    def parse(text: str) -> float:
        from astromosaic.photometry.halpha_settings import HalphaSettings

        try:
            value = kind(text)
        except ValueError:
            value = float("nan")  # which no setting accepts
        try:
            HalphaSettings(**{name: value})  # type: ignore[arg-type]
        except ValueError as error:
            raise ArgumentTypeError(str(error)) from error
        return value

    return parse


def add_project_commands(parser: ArgumentParser) -> None:
    commands = parser.add_subparsers(dest="project_command", required=True)
    create = commands.add_parser("create", help="Save a new project from panel paths.")
    create.add_argument("panels", nargs="+", type=Path, help="Linear FITS, TIFF or XISF panels, or camera RAW files.")
    create.add_argument(
        "-o", "--output", required=True, type=Path, help="A new .astromosaic project path."
    )
    add_render_options(create, grid_required=False)
    create.add_argument(
        "--panel-band",
        action="append",
        default=[],
        metavar="PANEL=FILTER",
        help="Save an explicit filter label for the given one-based panel number.",
    )
    create.add_argument(
        "--label-mask",
        action="append",
        default=[],
        metavar="PANEL=PATH",
        help="Import a mono editor-grid mask with labels 0 unclassified, 1 sky, 2 foreground.",
    )
    create.add_argument(
        "--mode",
        choices=("simple", "sky-ground"),
        default="simple",
        help="Working mode (default: simple).",
    )
    create.add_argument(
        "--foreground-only",
        type=int,
        action="append",
        default=[],
        metavar="PANEL",
        help="Exclude this labeled panel from sky processing.",
    )
    relink = commands.add_parser("relink", help="Relink moved sources and save a project copy.")
    relink.add_argument(
        "--panel",
        action="append",
        required=True,
        metavar="PANEL=PATH",
        help="Relink the given one-based panel to a file with the saved fingerprint.",
    )
    solve = commands.add_parser("solve", help="Plate solve in a saved project and save a copy.")
    solve.add_argument(
        "--panel", type=int, action="append", default=[], help="Limit to this one-based sky panel."
    )
    solve.add_argument("--progress", action="store_true", help="Report completed panel counts.")
    add_solve_options(solve)
    for command in (relink, solve):
        command.add_argument("path", type=Path, help="Saved .astromosaic project.")
        command.add_argument(
            "-o", "--output", required=True, type=Path, help="A new .astromosaic project path."
        )
    bands = commands.add_parser("bands", help="List the bands and sky panels in a saved project.")
    bands.add_argument("path", type=Path, help="Saved .astromosaic project.")
    validate = commands.add_parser("validate", help="Check a saved project's sky layer.")
    validate.add_argument("path", type=Path, help="Saved .astromosaic project.")
    validate.add_argument(
        "-o", "--output", type=Path, help="Check a proposed FITS, TIFF, or XISF output path."
    )
    export = commands.add_parser("export", help="Render a saved project layer.")
    export.add_argument("path", type=Path, help="Saved .astromosaic project.")
    export.add_argument(
        "-o", "--output", required=True, type=Path, help="A new FITS, TIFF, or XISF path."
    )
    export.add_argument(
        "--layer",
        choices=("sky", "composition", "ground"),
        default="sky",
        help="Saved layer to render (default: sky). A Sky + Ground project renders "
        "composition and ground from its ground solution.",
    )
    export.add_argument(
        "--alpha-output",
        type=Path,
        metavar="ALPHA.tif",
        help="Also write the ground blend weight (Sky + Ground composition only).",
    )
    export.add_argument("--progress", action="store_true", help="Report tile progress to stderr.")
    derived = commands.add_parser(
        "export-wcs", help="Write TAN-SIP WCS files derived from the saved sky alignment."
    )
    derived.add_argument("path", type=Path, help="Saved .astromosaic project.")
    derived.add_argument("-o", "--output", required=True, type=Path, help="A new folder.")
    photo = commands.add_parser(
        "export-photo", help="Render a full-resolution sRGB photo (TIFF, PNG, JPEG, or FITS)."
    )
    photo.add_argument("path", type=Path, help="Saved .astromosaic project.")
    photo.add_argument(
        "-o",
        "--output",
        required=True,
        type=Path,
        help="A new TIFF, PNG, JPEG, or FITS path; the suffix selects the format.",
    )
    photo.add_argument(
        "--bit-depth",
        type=int,
        choices=(8, 16, 32),
        default=None,
        help="Sample bit depth; 32 is floating point (defaults: TIFF/PNG 16, JPEG 8, FITS 32).",
    )
    photo.add_argument(
        "--quality",
        type=int,
        metavar="1-100",
        default=None,
        help="JPEG quality from 1 to 100 (default: 95; JPEG only).",
    )
    photo.add_argument(
        "--no-alpha",
        action="store_true",
        help="Omit the alpha channel on TIFF or PNG; uncovered canvas becomes black.",
    )
    photo.add_argument(
        "--size",
        type=int,
        metavar="PERCENT",
        default=100,
        help="Side length in percent of the grid, from 5 to 100 (default: 100).",
    )
    photo.add_argument(
        "--smooth",
        action="store_true",
        help=(
            "Average the source pixels under each output pixel where the grid shrinks the "
            "panels. Stars keep their brightness; the export takes longer."
        ),
    )
    photo.add_argument("--grid", choices=("auto", "saved"), help="Override the project grid mode.")
    photo.add_argument(
        "--layer",
        choices=("sky", "composition", "ground"),
        default="sky",
        help="Layer to export (composition and ground need a Sky + Ground project).",
    )
    add_tone_options(photo)
    photo.add_argument(
        "--alpha-output",
        type=Path,
        metavar="ALPHA.tif",
        help="Also write the ground blend weight (Sky + Ground composition only).",
    )
    photo.add_argument("--progress", action="store_true", help="Report tile progress to stderr.")
    settings = commands.add_parser("set-photo", help="Save photo settings in a project copy.")
    settings.add_argument("path", type=Path, help="Saved .astromosaic project.")
    settings.add_argument("-o", "--output", required=True, type=Path, help="A new project path.")
    for command in (settings, photo):
        _add_photo_options(command)
    for command in (validate, export, photo):
        command.add_argument("--band", metavar="FILTER", help="Select one saved sky band.")
    for command in (export, photo):
        command.add_argument("--rc-astro", type=Path, help="Path to the RC Astro CLI executable.")
        command.add_argument("--device", metavar="D", help="Compute device id for enhancement.")
    set_enhancement = commands.add_parser(
        "set-enhancement",
        help="Configure RC Astro enhancement settings in a project copy.",
    )
    set_enhancement.add_argument("path", type=Path, help="Saved .astromosaic project.")
    set_enhancement.add_argument(
        "-o", "--output", required=True, type=Path, help="A new .astromosaic project path."
    )
    set_enhancement.add_argument(
        "--off", action="store_true", help="Turn enhancement off while keeping saved settings."
    )
    set_enhancement.add_argument(
        "--bxt",
        action=BooleanOptionalAction,
        default=None,
        help="Enable or disable BlurXTerminator.",
    )
    set_enhancement.add_argument(
        "--bxt-correct-only",
        action=BooleanOptionalAction,
        default=None,
        help="Run BlurXTerminator in PSF-correction-only mode.",
    )
    set_enhancement.add_argument(
        "--sharpen-stars", type=float, metavar="X", help="Star sharpening strength (0 to 1)."
    )
    set_enhancement.add_argument(
        "--adjust-star-halos", type=float, metavar="X", help="Star halo adjustment (0 to 1)."
    )
    set_enhancement.add_argument(
        "--sharpen-nonstellar",
        type=float,
        metavar="X",
        help="Nonstellar sharpening strength (0 to 1).",
    )
    set_enhancement.add_argument(
        "--auto-nonstellar-radius",
        action=BooleanOptionalAction,
        default=None,
        help="Estimate nonstellar PSF radius automatically.",
    )
    set_enhancement.add_argument(
        "--bxt-sky-only",
        action=BooleanOptionalAction,
        default=None,
        help="Limit BlurXTerminator to sky pixels when a ground mask exists.",
    )
    set_enhancement.add_argument(
        "--nxt",
        action=BooleanOptionalAction,
        default=None,
        help="Enable or disable NoiseXTerminator.",
    )
    set_enhancement.add_argument(
        "--denoise", type=float, metavar="X", help="NoiseXTerminator denoise strength (0 to 1)."
    )
    set_enhancement.add_argument(
        "--denoise-color",
        type=float,
        metavar="X",
        help="Separate NoiseXTerminator color denoise strength (0 to 1).",
    )
    set_enhancement.add_argument(
        "--iterations", type=int, metavar="N", help="NoiseXTerminator iterations (1 to 5)."
    )
    set_enhancement.add_argument(
        "--exclude-panel",
        type=int,
        action="append",
        default=[],
        metavar="N",
        help="Exclude one-based panel N from enhancement (repeatable).",
    )
    set_enhancement.add_argument(
        "--include-panel",
        type=int,
        action="append",
        default=[],
        metavar="N",
        help="Include one-based panel N in enhancement (repeatable).",
    )
    enhance = commands.add_parser(
        "enhance",
        help="Build RC Astro enhanced copies for panels and save a project copy.",
    )
    enhance.add_argument("path", type=Path, help="Saved .astromosaic project.")
    enhance.add_argument(
        "-o", "--output", required=True, type=Path, help="A new .astromosaic project path."
    )
    enhance.add_argument("--rc-astro", type=Path, help="Path to the RC Astro CLI executable.")
    enhance.add_argument("--device", metavar="D", help="Compute device id (from tools rc-astro).")
    enhance.add_argument("--progress", action="store_true", help="Report enhancement progress.")
    set_optics = commands.add_parser(
        "set-optics", help="Save focal length and pixel size for panels in a project copy."
    )
    set_optics.add_argument("path", type=Path, help="Saved .astromosaic project.")
    set_optics.add_argument(
        "-o", "--output", required=True, type=Path, help="A new .astromosaic project path."
    )
    optics_target = set_optics.add_mutually_exclusive_group(required=True)
    optics_target.add_argument("--camera", metavar="MODEL", help="Match camera_model.")
    optics_target.add_argument(
        "--panel", type=int, action="append", default=None, help="One-based panel number."
    )
    set_optics.add_argument(
        "--focal", required=True, type=float, metavar="MM", help="Focal length in millimetres."
    )
    set_optics.add_argument(
        "--pixel-size", type=float, metavar="UM", help="Pixel pitch in micrometres."
    )
    set_mode = commands.add_parser("set-mode", help="Save the working mode in a project copy.")
    set_role = commands.add_parser("set-role", help="Save panel roles in a project copy.")
    set_role.add_argument(
        "--panel",
        action="append",
        required=True,
        metavar="PANEL=ROLE",
        help="Give a one-based panel the role sky, sky-ground, ground or auto (detected).",
    )
    auto_masks = commands.add_parser(
        "auto-masks", help="Estimate sky masks for panels with ground and save a copy."
    )
    auto_masks.add_argument("--progress", action="store_true", help="Report panel counts.")
    set_ground = commands.add_parser(
        "set-ground-offset",
        help="Save the ground layer's offset from its automatic placement in a project copy.",
    )
    for name, unit in (
        ("yaw", "degrees, + right"),
        ("pitch", "degrees, + up"),
        ("roll", "degrees, + counterclockwise"),
    ):
        set_ground.add_argument(
            f"--{name}", type=float, metavar="DEG", help=f"Ground {name} ({unit})."
        )
    set_ground.add_argument("--ev", type=float, metavar="EV", help="Ground exposure change in EV.")
    set_ground.add_argument(
        "--reset", action="store_true", help="Return the ground to its automatic placement."
    )
    set_placement = commands.add_parser(
        "set-view",
        help="Save the sky view's yaw, pitch, roll and shift in a project copy.",
    )
    for name, unit in (
        ("yaw", "degrees from the panorama's level pose, + right"),
        ("pitch", "degrees from the panorama's level pose, + up"),
        ("roll", "degrees from the panorama's level pose, like Rotation"),
    ):
        set_placement.add_argument(
            f"--{name}", type=float, metavar="DEG", help=f"View {name} ({unit})."
        )
    set_placement.add_argument(
        "--shift-x",
        type=float,
        metavar="PX",
        help="Horizontal shift (+ right): move the picture in the frame, output px.",
    )
    set_placement.add_argument(
        "--shift-y",
        type=float,
        metavar="PX",
        help="Vertical shift (+ down): move the picture in the frame, output px.",
    )
    set_placement.add_argument(
        "--reset", action="store_true", help="Return the view to Auto Frame."
    )
    set_points = commands.add_parser(
        "set-control-points",
        help="Save manual control points for a panel pair in a project copy (R6b).",
    )
    set_points.add_argument(
        "--layer", choices=("sky", "ground"), default="sky", help="Layer of the points."
    )
    set_points.add_argument(
        "--panels",
        nargs=2,
        type=int,
        required=True,
        metavar=("LEFT", "RIGHT"),
        help="One-based numbers of the two panels.",
    )
    point_source = set_points.add_mutually_exclusive_group(required=True)
    point_source.add_argument(
        "--point",
        nargs=4,
        type=float,
        action="append",
        metavar=("LX", "LY", "RX", "RY"),
        help=(
            "Zero-based source pixels of one point in LEFT and RIGHT; repeat per point. "
            "Replaces the pair's saved points unless --add is given."
        ),
    )
    set_points.add_argument(
        "--add", action="store_true", help="Keep the pair's saved points and add these."
    )
    point_source.add_argument(
        "--clear", action="store_true", help="Remove the pair's points for the layer."
    )
    set_lens = commands.add_parser(
        "set-lens-group", help="Name the lens group of panels in a project copy (R6b)."
    )
    set_lens.add_argument(
        "--panel", type=int, action="append", required=True, help="One-based panel number."
    )
    lens_name = set_lens.add_mutually_exclusive_group(required=True)
    lens_name.add_argument("--group", metavar="NAME", help="Lens group name.")
    lens_name.add_argument(
        "--auto", action="store_true", help="Return the panels to automatic grouping."
    )
    set_halpha = commands.add_parser(
        "set-halpha", help="Mark H-alpha panels and set their blend in a project copy (R11.2a)."
    )
    set_halpha.add_argument(
        "--panel", type=int, action="append", default=[], metavar="N",
        help="One-based number of a panel that holds H-alpha. Repeat for each panel.",
    )
    set_halpha.add_argument(
        "--remove", type=int, action="append", default=[], metavar="N",
        help="One-based number of a panel that is a color panel again. Repeat for each panel.",
    )
    set_halpha.add_argument(
        "--strength", type=_halpha_value("strength", int), metavar="PERCENT",
        help="Share of the H-alpha light added to red (0-100).",
    )
    set_halpha.add_argument(
        "--threshold", type=_halpha_value("threshold", float), metavar="TIMES",
        help="Light below this many times the noise is left out (0-5, in steps of 0.5).",
    )
    set_halpha.add_argument(
        "--star-light", type=_halpha_value("star_light", int), metavar="PERCENT",
        help="Remove less (below 0) or more (above 0) starlight than measured (-100 to 100).",
    )
    control = commands.add_parser(
        "control-points", help="List the control points and lens groups of a saved project."
    )
    control.add_argument("path", type=Path, help="Saved .astromosaic project.")
    for command in (
        set_mode,
        set_role,
        auto_masks,
        set_ground,
        set_placement,
        set_points,
        set_lens,
        set_halpha,
    ):
        command.add_argument("path", type=Path, help="Saved .astromosaic project.")
        command.add_argument("-o", "--output", required=True, type=Path, help="A new project path.")
    set_mode.add_argument("mode", choices=("simple", "sky-ground"), help="Working mode.")
    for command in (
        create,
        relink,
        solve,
        bands,
        validate,
        export,
        photo,
        settings,
        derived,
        set_mode,
        set_optics,
        set_role,
        auto_masks,
        set_ground,
        set_placement,
        set_points,
        set_lens,
        set_halpha,
        control,
        set_enhancement,
        enhance,
    ):
        command.add_argument("--json", action="store_true", help="Emit a versioned JSON result.")


def add_tone_options(parser: ArgumentParser) -> None:
    """Add ``--tone``, ``--midtones`` and ``--neutral-shadows`` options to a photo-exporting command."""
    parser.add_argument(
        "--tone", choices=("preview", "preserve"), help="Photo tone (default: preserve)."
    )
    parser.add_argument(
        "--midtones", type=int, metavar="PERCENT", help="Select preview midtones (5–95)."
    )
    parser.add_argument(
        "--neutral-shadows", action=BooleanOptionalAction, default=None,
        help="Fade the color of areas far darker than the sky to gray (default: on, as in the window).",
    )


def resolve_tone(arguments: Namespace) -> tuple[str, PhotoTone | None]:
    """Validate and resolve ``--tone`` and ``--midtones`` into ``(choice, PhotoTone | None)``."""
    from astromosaic.photometry.photo import DEFAULT_MIDTONES, PhotoTone

    tone_choice = arguments.tone or ("preview" if arguments.midtones is not None else "preserve")
    neutral = arguments.neutral_shadows is not False
    tone = None
    if tone_choice == "preview":
        midtones = DEFAULT_MIDTONES if arguments.midtones is None else arguments.midtones
        tone = PhotoTone(midtones / 100, neutral_shadows=neutral)
    elif arguments.midtones is not None:
        raise ValueError("--midtones requires --tone preview.")
    elif neutral:
        tone = PhotoTone(None, neutral_shadows=True)
    return tone_choice, tone


def _add_photo_options(parser: ArgumentParser) -> None:
    parser.add_argument(
        "--photo-profile", metavar="PROFILE",
        help="Project profile: auto, assume-srgb, srgb, linear-srgb, display-p3, adobe-rgb, or ICC path.",
    )
    parser.add_argument(
        "--panel-profile", action="append", default=[], metavar="PANEL=PROFILE",
        help="Assign a photo profile to a one-based panel number. Use inherit to clear an override.",
    )
    parser.add_argument(
        "--panel-ev", action="append", default=[], metavar="PANEL=EV",
        help="Set manual exposure EV on a one-based panel number.",
    )
    parser.add_argument(
        "--exposure", choices=("off", "manual", "metadata"), help="Photo exposure normalization.",
    )
    parser.add_argument(
        "--brightness", choices=("off", "sky-offset", "standard"), help="Photo brightness matching.",
    )
    parser.add_argument(
        "--vignetting", action=BooleanOptionalAction, default=None,
        help="Fit lens vignetting in the Standard tonal solve of aligned projects.",
    )
    parser.add_argument(
        "--gradient", action=BooleanOptionalAction, default=None,
        help="Fit sky gradients in the Standard tonal solve of aligned projects.",
    )
    parser.add_argument(
        "--raw-white-balance", metavar="CHOICE",
        help=(
            "White balance of camera RAW panels: daylight, or as-shot:N for the "
            "camera's own values of panel N."
        ),
    )
    parser.add_argument(
        "--auto-color", action=BooleanOptionalAction, default=None,
        help="Measure the color of the panorama on the stars of the catalog.",
    )
    for name, ends in (("temperature", "blue to amber"), ("tint", "green to magenta")):
        parser.add_argument(
            f"--{name}", type=int, metavar="VALUE",
            help=f"Photo {name} from -100 to 100 ({ends}), 0 for no change.",
        )


def _photo_options(
    project: MosaicProject, arguments: Namespace, context: JobContext
) -> MosaicProject:
    from typing import cast

    from astromosaic.core.raw import RawWhiteBalance
    from astromosaic.io import RAW_SUFFIXES
    from astromosaic.photometry.photo import PhotoColor
    from astromosaic.photometry.photo_settings import PROFILE_LABELS, PhotoProfile, ProfileMode

    def profile(value: str) -> PhotoProfile:
        context.check_cancelled()
        if value in PROFILE_LABELS and value != "icc":
            return PhotoProfile(cast(ProfileMode, value))
        if Path(value).suffix.lower() not in (".icc", ".icm"):
            raise ValueError(f"Expected a photo profile name or ICC file, got {value!r}.")
        return PhotoProfile.capture(Path(value))

    count = len(project.panels)
    profiles = panel_assignments(arguments.panel_profile, count, "PROFILE")
    exposures = panel_assignments(arguments.panel_ev, count, "EV")
    panels = list(project.panels)
    for index in profiles.keys() | exposures.keys():
        panel = panels[index]
        assignment = profiles.get(index)
        try:
            panel_profile = (
                panel.photo_profile
                if assignment is None
                else None
                if assignment == "inherit"
                else profile(assignment)
            )
            panels[index] = replace(
                panel,
                photo_profile=panel_profile,
                photo_ev=float(exposures[index]) if index in exposures else panel.photo_ev,
            )
        except (OSError, ValueError) as error:
            raise ValueError(f"{panel.source.path.name}: {error}") from error

    def white_balance(value: str) -> RawWhiteBalance | None:
        if value == "daylight":
            return None
        prefix, colon, text = value.partition(":")
        if prefix != "as-shot" or not colon or not text.isascii() or not text.isdigit():
            raise ValueError(
                f"Expected daylight or as-shot:N for --raw-white-balance, got {value!r}."
            )
        number = int(text)
        if not 1 <= number <= count:
            raise ValueError(
                f"Panel {number} is out of range for --raw-white-balance (1 to {count})."
            )
        path = panels[number - 1].source.path
        if path.suffix.casefold() not in RAW_SUFFIXES:
            raise ValueError(f"Panel {number} ({path.name}) is not a camera RAW file.")
        from astromosaic.io.raw import as_shot_white_balance

        context.check_cancelled()
        return as_shot_white_balance(path)

    saved = project.photo_settings
    return replace(
        project,
        panels=tuple(panels),
        photo_settings=replace(
            saved,
            profile=profile(arguments.photo_profile)
            if arguments.photo_profile is not None
            else saved.profile,
            exposure=arguments.exposure if arguments.exposure is not None else saved.exposure,
            brightness=arguments.brightness
            if arguments.brightness is not None
            else saved.brightness,
            vignetting=arguments.vignetting
            if arguments.vignetting is not None
            else saved.vignetting,
            gradient=arguments.gradient if arguments.gradient is not None else saved.gradient,
            raw_white_balance=white_balance(arguments.raw_white_balance)
            if arguments.raw_white_balance is not None
            else saved.raw_white_balance,
            auto_color=arguments.auto_color
            if arguments.auto_color is not None
            else saved.auto_color,
        ),
        photo_color=PhotoColor(
            project.photo_color.temperature
            if arguments.temperature is None
            else arguments.temperature,
            project.photo_color.tint if arguments.tint is None else arguments.tint,
        ),
    )


def _label_mask(path: Path, panel: Path, budget: int, context: JobContext) -> SourceMask:
    import numpy as np

    from astromosaic.core import Region
    from astromosaic.core.masks import (
        FOREGROUND,
        MASK_EDGE,
        SKY,
        UNCLASSIFIED,
        SourceMask,
        bounded_grid,
    )
    from astromosaic.io import open_panel

    with open_panel(panel, max_tile_bytes=budget) as source:
        source_size = (source.descriptor.width, source.descriptor.height)
    width, height = bounded_grid(source_size, MASK_EDGE)
    with open_panel(path, max_tile_bytes=budget) as mask:
        descriptor = mask.descriptor
        if descriptor.channel_layout != "mono" or (descriptor.width, descriptor.height) != (
            width,
            height,
        ):
            raise ValueError(f"Expected a mono label mask with {width} x {height} editor cells.")
        context.check_cancelled()
        tile = mask.read_tile(Region(0, 0, width, height))
        if not tile.valid.all() or not np.isin(tile.pixels, (UNCLASSIFIED, SKY, FOREGROUND)).all():
            raise ValueError("Label masks require valid samples with values 0, 1 or 2.")
        return SourceMask(source_size, tile.pixels.astype(np.uint8).tobytes())


def _create(arguments: Namespace, context: JobContext) -> int:
    from astromosaic.astrometry.solve import load_solution
    from astromosaic.core.masks import FOREGROUND
    from astromosaic.photometry.photo_settings import NEW_PROJECT_PHOTO
    from astromosaic.storage.project import (
        FileReference,
        MosaicProject,
        ProjectPanel,
        open_project_sky_panel,
        save_project,
    )

    spec, refinement, auto_frame = project_render_options(arguments)
    paths: list[Path] = arguments.panels
    weights = [1.0] * len(paths) if arguments.weights is None else arguments.weights
    if len(weights) != len(paths):
        raise ValueError("Supply one positive finite weight per input panel.")
    masks = panel_files(arguments.sky_mask, len(paths))
    labels = panel_files(arguments.label_mask, len(paths))
    solutions = panel_files(arguments.wcs, len(paths))
    bands = panel_assignments(arguments.panel_band, len(paths), "FILTER")
    ground_only = {number - 1 for number in arguments.foreground_only}
    if ground_only.difference(labels):
        raise ValueError("Each --foreground-only panel needs a --label-mask.")
    if masks.keys() & labels.keys():
        raise ValueError("Choose one mask input per panel.")
    panels = []
    for index, (path, weight) in enumerate(zip(paths, weights, strict=True)):
        context.check_cancelled()
        reference = FileReference.capture(path)
        label = (
            _label_mask(labels[index], path, spec.working_bytes, context)
            if index in labels
            else None
        )
        if index in ground_only and (label is None or FOREGROUND not in label.labels):
            raise ValueError("A foreground-only panel needs foreground cells in its label mask.")
        default_override: ForegroundTag | None = (
            None if arguments.mode == "sky-ground" else "sky-only"
        )
        panel = ProjectPanel(
            source=reference,
            weight=weight,
            sky_mask=FileReference.capture(masks[index]) if index in masks else None,
            wcs_sidecar=FileReference.capture(solutions[index]) if index in solutions else None,
            foreground_override=default_override if label is None else "mixed",
            source_mask=label,
            include_sky=index not in ground_only,
            band_override=bands[index].strip() if index in bands else None,
        )
        with open_project_sky_panel(panel, spec.working_bytes, context) as source:
            if panel.wcs_sidecar is not None:
                load_solution(panel.wcs_sidecar.path, source)
        panels.append(panel)
    project = MosaicProject(
        tuple(panels),
        spec,
        arguments.filter,
        arguments.assume_surface_brightness,
        refinement,
        auto_frame_preview=auto_frame,
        workflow=arguments.mode,
        photo_settings=NEW_PROJECT_PHOTO,
    )
    save_project(arguments.output, project, context=context)
    return len(panels)


def solve_project_selection(
    project: MosaicProject,
    indices: Sequence[int],
    options: SolveOptions,
    directory: Path,
    context: JobContext,
    *,
    job_budget: SolveBudget | None = None,
    on_progress: Callable[[int, int], None] | None = None,
    outcomes: list[dict[str, object]] | None = None,
) -> tuple[MosaicProject, list[dict[str, object]], int]:
    """Solve ``indices`` into ``directory`` and return updated project, outcomes and failure count."""
    from astromosaic.storage.project import solve_project_panels

    if outcomes is None:
        outcomes = []
    panels = list(project.panels)
    failed = 0
    completed = 0
    if on_progress is not None:
        on_progress(0, len(indices))
    for outcome in solve_project_panels(
        project, indices, options, directory, context, job_budget=job_budget
    ):
        index = outcome.index
        outcomes.append(
            {
                "panel": index + 1,
                "status": outcome.status,
                "stage": outcome.stage,
                "message": outcome.error,
                "budget": outcome.budget,
                "quality": outcome.quality,
                "attempts": [
                    {
                        key: value
                        for key, value in asdict(attempt).items()
                        if key != "catalog_regions"
                    }
                    for attempt in outcome.attempts
                ],
            }
        )
        if outcome.sidecar is None:
            failed += 1
        else:
            panels[index] = replace(panels[index], wcs_sidecar=outcome.sidecar)
        completed += 1
        if on_progress is not None:
            on_progress(completed, len(indices))
    return replace(project, panels=tuple(panels)), outcomes, failed


def _solve_copy(
    project: MosaicProject, arguments: Namespace, result: dict[str, object], context: JobContext
) -> str:
    from astromosaic.astrometry.solve_budget import SolveBudget
    from astromosaic.storage.project import panels_needing_wcs, save_project

    options = solve_options(arguments)
    batch = (
        SolveBudget.begin(options.job_seconds, scope="job")
        if options.job_seconds is not None
        else None
    )
    job = context if batch is None else batch.context(context)
    sky = project.sky_indices()
    selected = tuple(number - 1 for number in arguments.panel) if arguments.panel else sky
    if not selected:
        raise ValueError("The project has no sky panels to solve.")
    if len(set(selected)) != len(selected) or any(index not in sky for index in selected):
        raise ValueError("Each --panel must identify a distinct sky panel in the project.")
    if options.revalidate or options.strict_edges:
        indices = selected
    else:
        indices = panels_needing_wcs(project, job, indices=selected)
    pending = set(indices)
    reused = [index + 1 for index in selected if index not in pending]
    outcomes: list[dict[str, object]] = []
    result.update(panels=len(selected), reused=reused, outcomes=outcomes)

    def report_progress(completed: int, total: int) -> None:
        if arguments.progress and arguments.json:
            _write_event("progress", stage="solve", completed_panels=completed, total_panels=total)
        elif arguments.progress:
            print(f"Plate solve: {completed}/{total} panels", file=sys.stderr, flush=True)

    job.check_cancelled()
    destination: Path = arguments.output
    # Each run owns its sidecar directory so interrupted work and concurrent copies stay separate.
    directory = (
        Path(mkdtemp(prefix="astromosaic-wcs-", dir=destination.absolute().parent))
        if indices
        else None
    )
    published = False
    failed = 0
    updated = project
    try:
        if directory is not None:
            updated, _, failed = solve_project_selection(
                project,
                indices,
                options,
                directory,
                job,
                job_budget=batch,
                on_progress=report_progress,
                outcomes=outcomes,
            )
        if failed:
            job.check_cancelled()
            raise ValueError(f"Plate solve failed for {failed} panel(s). See the panel outcomes.")
        for index in selected:
            job.check_cancelled()
            for role, reference in updated.panels[index].references():
                if reference.status() != "Ready":
                    raise ValueError(f"{role} changed during the solve: {reference.path.name}")
        save_project(destination, updated, context=job)
        published = True
    finally:
        if directory is not None and not published:
            for path in directory.glob("panel-*.wcs.json"):
                path.unlink()
            directory.rmdir()
    return f"Saved project copy with {len(outcomes)} new and {len(reused)} reused WCS solution(s)."


def _load_project(path: Path, result: dict[str, object]) -> MosaicProject:
    from astromosaic.storage.project import load_project

    project = load_project(path)
    if project.load_notes:
        result["notes"] = list(project.load_notes)
        for note in project.load_notes:
            _print_message(note, sys.stderr)
    return project


def _set_optics_copy(
    project: MosaicProject, arguments: Namespace, result: dict[str, object], job: JobContext
) -> str:
    from astromosaic.astrometry.hints import PanelOptics
    from astromosaic.storage.project import inspect_project_panel, save_project

    if arguments.panel is not None:
        count = len(project.panels)
        for number in arguments.panel:
            if not 1 <= number <= count:
                raise ValueError("The panel number is outside the project.")
        indices = tuple(dict.fromkeys(number - 1 for number in arguments.panel))
    else:
        target = arguments.camera.strip().casefold()
        matched: list[int] = []
        cameras: list[str] = []
        for index, panel in enumerate(project.panels):
            job.check_cancelled()
            info = inspect_project_panel(panel, job)
            if info.camera_model:
                cameras.append(info.camera_model)
                if info.camera_model.strip().casefold() == target:
                    matched.append(index)
        if not matched:
            found = ", ".join(sorted(set(cameras)))
            if found:
                raise ValueError(f"No panel matched camera {arguments.camera!r}; found: {found}.")
            raise ValueError(
                f"No panel matched camera {arguments.camera!r}; no camera models were found."
            )
        indices = tuple(matched)

    focal = float(arguments.focal)
    pitch = None if arguments.pixel_size is None else float(arguments.pixel_size)
    panels = list(project.panels)
    for index in indices:
        panel = panels[index]
        pitch_x = panel.optics.pixel_size_x_um if pitch is None else pitch
        pitch_y = panel.optics.pixel_size_y_um if pitch is None else pitch
        panels[index] = replace(panel, optics=PanelOptics(focal, pitch_x, pitch_y))
    updated = replace(project, panels=tuple(panels))
    save_project(arguments.output, updated, context=job)
    result["panels"] = [index + 1 for index in indices]
    result["focal_length_mm"] = focal
    if pitch is not None:
        result["pixel_size_um"] = pitch
    return f"Updated optics for {len(indices)} panel(s). Saved project copy."


def _set_enhancement_copy(
    project: MosaicProject, arguments: Namespace, result: dict[str, object], job: JobContext
) -> str:
    from astromosaic.pipeline.enhancement import (
        BxtSettings,
        EnhancementSettings,
        NxtSettings,
        ProjectEnhancement,
        settings_from_json,
    )
    from astromosaic.storage.project import save_project

    panels = list(project.panels)
    excluded_set = set(arguments.exclude_panel)
    included_set = set(arguments.include_panel)
    for number in (*arguments.exclude_panel, *arguments.include_panel):
        if not 1 <= number <= len(panels):
            raise ValueError(f"Panel {number} is outside the project.")
    if excluded_set & included_set:
        raise ValueError("Cannot both include and exclude the same panel.")
    for number in excluded_set:
        panels[number - 1] = replace(panels[number - 1], enhance=False)
    for number in included_set:
        panels[number - 1] = replace(panels[number - 1], enhance=True)

    current = project.enhancement
    bxt_values_given = any(
        value is not None
        for value in (
            arguments.bxt_correct_only,
            arguments.sharpen_stars,
            arguments.adjust_star_halos,
            arguments.sharpen_nonstellar,
            arguments.auto_nonstellar_radius,
            arguments.bxt_sky_only,
        )
    )
    if arguments.bxt is False:
        new_bxt: BxtSettings | None = None
    elif arguments.bxt is True or bxt_values_given:
        base_bxt = current.settings.bxt if current.settings.bxt is not None else BxtSettings()
        new_bxt = BxtSettings(
            correct_only=(
                base_bxt.correct_only
                if arguments.bxt_correct_only is None
                else arguments.bxt_correct_only
            ),
            sharpen_stars=(
                base_bxt.sharpen_stars
                if arguments.sharpen_stars is None
                else float(arguments.sharpen_stars)
            ),
            adjust_star_halos=(
                base_bxt.adjust_star_halos
                if arguments.adjust_star_halos is None
                else float(arguments.adjust_star_halos)
            ),
            sharpen_nonstellar=(
                base_bxt.sharpen_nonstellar
                if arguments.sharpen_nonstellar is None
                else float(arguments.sharpen_nonstellar)
            ),
            auto_nonstellar_radius=(
                base_bxt.auto_nonstellar_radius
                if arguments.auto_nonstellar_radius is None
                else arguments.auto_nonstellar_radius
            ),
            sky_only=(
                base_bxt.sky_only if arguments.bxt_sky_only is None else arguments.bxt_sky_only
            ),
        )
    else:
        new_bxt = current.settings.bxt

    nxt_values_given = any(
        value is not None
        for value in (arguments.denoise, arguments.denoise_color, arguments.iterations)
    )
    if arguments.nxt is False:
        new_nxt: NxtSettings | None = None
    elif arguments.nxt is True or nxt_values_given:
        base_nxt = current.settings.nxt if current.settings.nxt is not None else NxtSettings()
        new_nxt = NxtSettings(
            denoise=base_nxt.denoise if arguments.denoise is None else float(arguments.denoise),
            denoise_color=(
                base_nxt.denoise_color
                if arguments.denoise_color is None
                else float(arguments.denoise_color)
            ),
            iterations=(
                base_nxt.iterations if arguments.iterations is None else int(arguments.iterations)
            ),
        )
    else:
        new_nxt = current.settings.nxt

    if new_bxt is None and new_nxt is None:
        raise ValueError("Enable at least one product.")

    raw_settings = EnhancementSettings(bxt=new_bxt, nxt=new_nxt)
    parsed_settings = json.loads(raw_settings.canonical())
    validated = settings_from_json(parsed_settings)
    enabled = not arguments.off
    updated = replace(
        project,
        panels=tuple(panels),
        enhancement=ProjectEnhancement(
            enabled=enabled,
            settings=validated,
            # Recorded versions stay: a product-set change is not a tool change.
            tools=current.tools,
        ),
    )
    save_project(arguments.output, updated, context=job)
    excluded = [index + 1 for index, panel in enumerate(updated.panels) if not panel.enhance]
    result["enabled"] = enabled
    result["settings"] = parsed_settings
    result["excluded"] = excluded
    state = "on" if enabled else "off"
    return f"Saved enhancement settings ({state}) to {arguments.output}."


def _enhance_copy(
    project: MosaicProject, arguments: Namespace, result: dict[str, object], job: JobContext
) -> str:
    from astromosaic.external.rc_astro import RcAstroUnavailable, find_executable, probe
    from astromosaic.pipeline.project_enhancement import enhance_project
    from astromosaic.storage.project import save_project

    if not project.enhancement.enabled:
        raise ValueError("Turn enhancement on with 'project set-enhancement' first.")
    found = find_executable(arguments.rc_astro)
    if found is None:
        raise RcAstroUnavailable(
            "RC Astro CLI was not found. Install the RC Astro CLI or pass --rc-astro PATH."
        )
    setup = probe(found)
    enhance_job = job
    if arguments.progress:
        previous_stage = job.on_stage
        previous_progress = job.on_progress
        last_percent = -1

        def enhance_stage(stage: str) -> None:
            if previous_stage is not None:
                previous_stage(stage)
            if arguments.json:
                _write_event("stage", stage=stage)
            else:
                print(stage, file=sys.stderr, flush=True)

        def enhance_progress(done: int, total: int) -> None:
            nonlocal last_percent
            if previous_progress is not None:
                previous_progress(done, total)
            percent = 100 * done // total if total else 100
            if percent == last_percent:
                return
            last_percent = percent
            if arguments.json:
                _write_event("progress", stage="enhance", completed=done, total=total)
            else:
                print(f"Enhancing: {done}/{total} ({percent}%)", file=sys.stderr, flush=True)

        enhance_job = replace(job, on_stage=enhance_stage, on_progress=enhance_progress)

    updated, report = enhance_project(project, setup, enhance_job, device=arguments.device)
    job.check_cancelled()
    save_project(arguments.output, updated, context=job)
    result["built"] = [index + 1 for index in report.built]
    result["reused"] = [index + 1 for index in report.reused]
    result["seconds"] = {str(index + 1): dict(timings) for index, timings in report.seconds.items()}
    result["cli_version"] = setup.cli_version
    return (
        f"Enhanced {len(report.built)} panel(s) ({len(report.reused)} reused). Saved project copy."
    )


def _prepare_copy(arguments: Namespace, result: dict[str, object], job: JobContext) -> str:
    from astromosaic.storage.project import save_project

    destination: Path = arguments.output
    result["output"] = str(destination)
    if destination.suffix.lower() != ".astromosaic":
        raise ValueError("The project filename must end in .astromosaic.")
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(f"The output file already exists: {destination}")
    if not destination.parent.is_dir():
        raise FileNotFoundError(f"The output directory does not exist: {destination.parent}")
    job.check_cancelled()
    project = _load_project(arguments.path, result)
    action = arguments.project_command
    if action == "solve":
        return _solve_copy(project, arguments, result, job)
    if action == "set-optics":
        return _set_optics_copy(project, arguments, result, job)
    if action == "set-enhancement":
        return _set_enhancement_copy(project, arguments, result, job)
    if action == "enhance":
        return _enhance_copy(project, arguments, result, job)
    paths = panel_files(arguments.panel, len(project.panels))
    for index, path in paths.items():
        job.check_cancelled()
        project = project.relink_panel(index, path)
    result["relinked"] = [index + 1 for index in paths]
    message = f"Relinked {len(paths)} panel(s)."
    save_project(destination, project, context=job)
    return f"{message} Saved project copy."


_ROLE_NAMES = {"sky": "Sky", "sky-ground": "Sky + Ground", "ground": "Ground"}


def _control_fields(project: MosaicProject) -> dict[str, object]:
    return {
        "control_pairs": [
            {
                "layer": pair.layer,
                "panels": [pair.left + 1, pair.right + 1],
                "points": [list(point) for point in pair.points],
            }
            for pair in project.control_pairs
        ],
        "lens_groups": {
            str(index + 1): panel.lens_group
            for index, panel in enumerate(project.panels)
            if panel.lens_group is not None
        },
    }


def _list_control(project: MosaicProject, result: dict[str, object]) -> str:
    result.update(_control_fields(project))
    lines = [
        f"{pair.layer} {pair.left + 1}-{pair.right + 1}: {len(pair.points)} point(s)"
        for pair in project.control_pairs
    ]
    lines += [
        f"panel {index + 1}: lens group {panel.lens_group}"
        for index, panel in enumerate(project.panels)
        if panel.lens_group is not None
    ]
    return "\n".join(lines) or "No control points or lens groups."


def _control_points(
    project: MosaicProject, arguments: Namespace, result: dict[str, object]
) -> tuple[MosaicProject, str]:
    from astromosaic.alignment.control_points import (
        make_pair,
        pair_points,
        with_pair,
        without_pairs,
    )

    left, right = (number - 1 for number in arguments.panels)
    count = len(project.panels)
    if not (0 <= left < count and 0 <= right < count) or left == right:
        raise ValueError("--panels must name two distinct panels of the project.")
    if arguments.clear:
        pairs = without_pairs(project.control_pairs, layer=arguments.layer, panels=(left, right))
        message = (
            f"Removed the {arguments.layer} control points of panels {left + 1} and {right + 1}."
        )
    else:
        points = [tuple(p) for p in arguments.point]
        if arguments.add:
            saved = pair_points(project.control_pairs, arguments.layer, left, right)
            points = [tuple(map(float, row)) for row in saved] + points
        pair = make_pair(arguments.layer, left, right, points)
        pairs = with_pair(project.control_pairs, pair)
        message = (
            f"Saved {len(pair.points)} {arguments.layer} control point(s) for panels "
            f"{left + 1} and {right + 1}. Run Align to use them."
        )
    project = replace(project, control_pairs=pairs)
    result.update(_control_fields(project))
    return project, message


def _lens_groups(
    project: MosaicProject, arguments: Namespace, result: dict[str, object]
) -> tuple[MosaicProject, str]:
    count = len(project.panels)
    if any(not 1 <= number <= count for number in arguments.panel):
        raise ValueError("The panel number is outside the project.")
    name = None if arguments.auto else arguments.group
    panels = list(project.panels)
    for number in dict.fromkeys(arguments.panel):
        panels[number - 1] = replace(panels[number - 1], lens_group=name)
    project = replace(project, panels=tuple(panels))
    result.update(_control_fields(project))
    target = "automatic grouping" if name is None else f"lens group {name}"
    return project, f"Set {len(set(arguments.panel))} panel(s) to {target}. Run Align to use it."


def _halpha_copy(
    project: MosaicProject, arguments: Namespace, result: dict[str, object]
) -> tuple[MosaicProject, str]:
    marked, unmarked = set(arguments.panel), set(arguments.remove)
    if any(not 1 <= number <= len(project.panels) for number in marked | unmarked):
        raise ValueError("The panel number is outside the project.")
    if both := sorted(marked & unmarked):
        raise ValueError(f"Panel {both[0]} is both marked and unmarked.")
    changes = {
        name: value
        for name in ("strength", "threshold", "star_light")
        if (value := getattr(arguments, name)) is not None
    }
    if not (marked or unmarked or changes):
        raise ValueError("Name a panel or a setting to change.")
    panels = tuple(
        panel.with_halpha(number in marked) if number in marked | unmarked else panel
        for number, panel in enumerate(project.panels, start=1)
    )
    project = replace(project, panels=panels, halpha=replace(project.halpha, **changes))
    numbers = [index + 1 for index in project.halpha_indices()]
    result["halpha"] = {"panels": numbers, **asdict(project.halpha)}
    names = ", ".join(map(str, numbers)) or "none"
    return project, f"H-alpha panels: {names}. Strength {project.halpha.strength}%."


def _halpha_fields(report: HalphaReport, strength: int) -> dict[str, object]:
    return {
        "panels": list(report.panels),
        "left_out": [{"panel": number, "reason": reason} for number, reason in report.left_out],
        "strength": strength,
    }


def _halpha_lines(report: HalphaReport | None, strength: int) -> list[str]:
    if report is None:
        return []
    lines = []
    if report.panels:
        names = ", ".join(map(str, report.panels))
        lines.append(f"H-alpha: panel {names} at strength {strength}%.")
    lines += [
        f"Left out of H-alpha: panel {number} ({reason.rstrip('.')})."
        for number, reason in report.left_out
    ]
    return lines


def _sky_ground_copy(arguments: Namespace, result: dict[str, object], job: JobContext) -> str:
    """Save the working mode, panel roles or automatic sky masks in a project copy."""
    from typing import cast

    from astromosaic.core.masks import PanelRole
    from astromosaic.pipeline.sky_ground import (
        apply_mask_estimates,
        estimate_panel_masks,
        is_manual_sky,
    )
    from astromosaic.storage.project import save_project

    destination: Path = arguments.output
    result["output"] = str(destination)
    if destination.suffix.lower() != ".astromosaic":
        raise ValueError("The project filename must end in .astromosaic.")
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(f"The output file already exists: {destination}")
    job.check_cancelled()
    project = _load_project(arguments.path, result)
    action = arguments.project_command
    lines: list[str] = []
    if action == "set-ground-offset":
        project = replace(project, ground_offset=_ground_offset(project, arguments))
        offset = project.ground_offset
        result["ground_offset"] = _offset_fields(offset)
        message = (
            "Reset the ground to its automatic placement."
            if offset.is_zero
            else f"Set the ground offset to yaw {offset.yaw:g}°, pitch {offset.pitch:g}°, "
            f"roll {offset.roll:g}° and {offset.ev:+g} EV."
        )
    elif action == "set-view":
        project, fields, message = _placement(project, arguments, job)
        result["placement"] = fields
    elif action == "set-control-points":
        project, message = _control_points(project, arguments, result)
    elif action == "set-lens-group":
        project, message = _lens_groups(project, arguments, result)
    elif action == "set-halpha":
        project, message = _halpha_copy(project, arguments, result)
    elif action == "set-mode":
        project = replace(project, workflow=arguments.mode)
        message = f"Set the working mode to {arguments.mode}."
    elif action == "set-role":
        roles = panel_assignments(arguments.panel, len(project.panels), "ROLE")
        if any(role not in (*_ROLE_NAMES, "auto") for role in roles.values()):
            raise ValueError("Each panel role must be sky, sky-ground, ground or auto.")
        panels = list(project.panels)
        for index, role in roles.items():
            panels[index] = (
                panels[index].with_automatic_role()
                if role == "auto"
                else panels[index].with_role(cast(PanelRole, role))
            )
        project = replace(project, panels=tuple(panels))
        message = f"Set the role of {len(roles)} panel(s)."
    else:
        # Panels the user marked Sky keep no mask; every other panel is estimated.
        indices = [index for index, panel in enumerate(project.panels) if not is_manual_sky(panel)]
        estimate_job = with_render_reporting(
            job,
            arguments.progress,
            lambda done, total: _foreground_progress(done, total, arguments.json),
        )
        estimates, problems = estimate_panel_masks(project, indices, estimate_job)
        if indices and not estimates:
            raise ValueError("No panel could be read. " + " ".join(problems))
        project = apply_mask_estimates(project, estimates)
        manual = [
            number for number, panel in enumerate(project.panels, start=1) if is_manual_sky(panel)
        ]
        result["problems"] = list(problems)
        result["manual_sky"] = manual
        lines = list(problems)
        message = f"Estimated sky masks for {len(estimates)} panel(s)."
        if manual:
            numbers = ", ".join(map(str, manual))
            message += (
                f" Panel(s) {numbers} are set to Sky by hand and were skipped;"
                " give them the role auto to detect their ground."
            )
    result["panels"] = [
        {"panel": number, "role": panel.role, "mask": panel.mask_status}
        for number, panel in enumerate(project.panels, start=1)
    ]
    lines += [
        f"Panel {number}: {_ROLE_NAMES[panel.role]} · mask {panel.mask_status or 'none'}"
        for number, panel in enumerate(project.panels, start=1)
    ]
    save_project(destination, project, context=job)
    return "\n".join([*lines, f"{message} Saved project copy."])


def _ground_offset(project: MosaicProject, arguments: Namespace) -> GroundOffset:
    from astromosaic.alignment.ground_offset import GroundOffset
    from astromosaic.storage.project import GROUND_STALE

    values = {name: getattr(arguments, name) for name in ("yaw", "pitch", "roll", "ev")}
    if arguments.reset and any(value is not None for value in values.values()):
        raise ValueError("--reset cannot be combined with offset values.")
    if not arguments.reset and all(value is None for value in values.values()):
        raise ValueError("Give --yaw, --pitch, --roll, --ev or --reset.")
    if project.workflow != "sky-ground":
        raise ValueError(
            "The ground offset needs a Sky + Ground project; run set-mode sky-ground first."
        )
    if project.current_ground_solution() is None:
        raise ValueError(GROUND_STALE)
    if arguments.reset:
        return GroundOffset()
    saved = project.ground_offset
    changes = {name: value for name, value in values.items() if value is not None}
    return replace(saved, **changes).normalized()


def _offset_fields(offset: GroundOffset) -> dict[str, float]:
    return {"yaw": offset.yaw, "pitch": offset.pitch, "roll": offset.roll, "ev": offset.ev}


def _placement(
    project: MosaicProject, arguments: Namespace, job: JobContext
) -> tuple[MosaicProject, dict[str, object], str]:
    from math import isfinite

    from astromosaic.storage.placement import place_view, reset_view, sky_framing

    values = {
        name: getattr(arguments, name) for name in ("yaw", "pitch", "roll", "shift_x", "shift_y")
    }
    if arguments.reset and any(value is not None for value in values.values()):
        raise ValueError("--reset cannot be combined with placement values.")
    if not arguments.reset and all(value is None for value in values.values()):
        raise ValueError("Give --yaw, --pitch, --roll, --shift-x, --shift-y or --reset.")
    if any(value is not None and not isfinite(value) for value in values.values()):
        raise ValueError("Placement values must be finite.")
    if arguments.reset:
        project = reset_view(project)
        message = "Reset the view to Auto Frame."
    else:
        project = place_view(project, job, **values)
    framing = sky_framing(project, job)
    angles, shift, region = framing.angles, framing.grid.shift, framing.grid.output_region()
    # Rounding noise of the pose is not worth reading.
    yaw, pitch, roll = (
        round(value, 9) + 0.0 for value in (angles.yaw, angles.pitch, angles.roll)
    )
    fields: dict[str, object] = {
        "yaw": yaw,
        "pitch": pitch,
        "roll": roll,
        "shift_x": shift[0],
        "shift_y": shift[1],
        "auto_frame": project.auto_frame_preview,
        "width": region.width,
        "height": region.height,
    }
    if not arguments.reset:
        message = (
            f"Set the view to yaw {yaw:g}°, pitch {pitch:g}°, "
            f"roll {roll:g}° and shift {shift[0]:g}, {shift[1]:g} px."
        )
    return project, fields, message


def _write_event(event: str, **fields: object) -> None:
    payload = {"schema_version": _REPORT_VERSION, "event": event, **fields}
    print(json.dumps(payload, sort_keys=True), file=sys.stderr, flush=True)


def _print_message(message: str, stream: TextIO) -> None:
    if stream.encoding is not None:
        message = message.encode(stream.encoding, errors="backslashreplace").decode(stream.encoding)
    print(message, file=stream)


def _diagnostic(level: str, message: str) -> None:
    _write_event("diagnostic", level=level, message=message)


def _json_warning(
    message: Warning | str,
    category: type[Warning],
    filename: str,
    lineno: int,
    file: TextIO | None = None,
    line: str | None = None,
) -> None:
    _diagnostic("warning", f"{category.__name__}: {message}")


class _DiagnosticHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        _diagnostic(record.levelname.lower(), record.getMessage().strip())


@contextmanager
def _json_diagnostics() -> Iterator[None]:
    from astropy import log

    # Astropy's default handler writes WCS informational messages to stdout.
    handlers, propagate = log.handlers, log.propagate
    log.handlers, log.propagate = [_DiagnosticHandler()], False
    try:
        with warnings.catch_warnings():
            warnings.showwarning = _json_warning
            yield
    finally:
        log.handlers, log.propagate = handlers, propagate


def _render_progress_event(done: int, total: int) -> None:
    _write_event("progress", stage="render", completed_pixels=done, total_pixels=total)


def _mosaic_fields(mosaic: MosaicResult, project: MosaicProject) -> dict[str, object]:
    fields = asdict(mosaic)
    del fields["profile"]  # timings vary between runs and are not part of the JSON schema
    if fields["star_color"] is None:
        del fields["star_color"]  # only with Auto color
    if fields["samples"] == 1:
        del fields["samples"]  # only with averaged pixels
    if fields["cpu_reason"] is None:
        del fields["cpu_reason"]  # only when an offered renderer was not used
    del fields["halpha"]
    if mosaic.halpha is not None:  # only with H-alpha panels in the photo
        fields["halpha"] = _halpha_fields(mosaic.halpha, project.halpha.strength)
    return fields


def _foreground_progress(done: int, total: int, json_output: bool) -> None:
    if json_output:
        _write_event("progress", stage="foreground-fit", completed=done, total=total)
    else:
        print(f"Foreground fit: {done}/{total}", file=sys.stderr, flush=True)


@contextmanager
def _interruptible_context() -> Iterator[JobContext]:
    from astromosaic.core.job import DEFAULT_JOB_CONTEXT, JobContext

    if current_thread() is not main_thread():
        yield DEFAULT_JOB_CONTEXT
        return

    interrupted = False

    def request_cancellation(_signum: int, _frame: FrameType | None) -> None:
        nonlocal interrupted
        interrupted = True

    # Let the job finish its cleanup even when the console sends repeated signals.
    signals = [signal.SIGINT]
    if sys.platform == "win32":
        signals.append(signal.SIGBREAK)
    handlers = {}
    try:
        for signum in signals:
            handlers[signum] = signal.signal(signum, request_cancellation)
        yield JobContext(is_cancelled=lambda: interrupted)
    finally:
        for signum, handler in handlers.items():
            signal.signal(signum, handler)


def _export(arguments: Namespace, result: dict[str, object], context: JobContext) -> str:
    from astromosaic.io.output_format import ALPHA_FORMATS, PhotoOptions, photo_format
    from astromosaic.pipeline.refinement import RefinementRejected
    from astromosaic.storage.project import (
        render_project_composition_photo,
        render_project_layer,
        render_project_photo,
    )

    photo = arguments.project_command == "export-photo"
    layer = arguments.layer
    result.update(layer=layer, output=str(arguments.output))
    photo_options = PhotoOptions()
    encoding = None
    if photo:
        format_name = photo_format(arguments.output)
        if arguments.no_alpha and format_name not in ALPHA_FORMATS:
            raise ValueError("Only TIFF and PNG photos have an alpha channel.")
        photo_options = PhotoOptions(
            arguments.bit_depth,
            False if arguments.no_alpha else None,
            arguments.quality,
            arguments.size,
            arguments.smooth,
        )
        encoding = photo_options.resolve(format_name)
    band = arguments.band.strip() if arguments.band is not None else None
    if band is not None:
        result["band"] = band
    reporter = _render_progress_event if arguments.json else None
    job = with_render_reporting(context, arguments.progress, reporter)
    job.check_cancelled()
    project = _load_project(arguments.path, result)
    job.check_cancelled()
    from astromosaic.pipeline.project_enhancement import enhancement_summary, ensure_enhancements

    if photo:
        # The photo profile decides which panels are linear, so it must be final before the
        # enhanced copies are planned and built.
        project = _photo_options(project, arguments, job)
    # The unwrapped context: render pixel progress would misreport panel counts.
    project, enhance_report = ensure_enhancements(
        project,
        context,
        executable=arguments.rc_astro,
        device=arguments.device,
    )
    if enhance_report is not None:
        result["enhanced_built"] = [index + 1 for index in enhance_report.built]
    result["enhancement"] = enhancement_summary(project)
    if layer != "sky" and project.workflow == "sky-ground":
        result["ground_offset"] = _offset_fields(project.ground_offset)
    if photo:
        if arguments.progress:
            previous_stage = job.on_stage

            def photo_stage(stage: str) -> None:
                if previous_stage is not None:
                    previous_stage(stage)
                if arguments.json:
                    _write_event("stage", stage=stage)
                elif stage == "photo-stars":
                    print("Checking stellar flux...", file=sys.stderr, flush=True)
                else:
                    print("Measuring photo overlaps...", file=sys.stderr, flush=True)

            job = replace(job, on_stage=photo_stage)
        if arguments.grid is not None:
            project = replace(project, auto_frame_preview=arguments.grid == "auto")
        tone_choice, tone = resolve_tone(arguments)
        assert encoding is not None
        result.update(
            intent="photo",
            tone=tone_choice,
            **({"neutral_shadows": True} if tone is not None and tone.neutral_shadows else {}),
            **(
                {"color": asdict(project.photo_color)} if not project.photo_color.is_neutral else {}
            ),
            grid="auto" if project.auto_frame_preview else "saved",
            format=encoding.format_name,
            bit_depth=encoding.bit_depth,
            alpha=encoding.alpha,
            **({"quality": encoding.quality} if encoding.quality is not None else {}),
            **({"size_percent": arguments.size} if arguments.size != 100 else {}),
            **({"smooth": True} if arguments.smooth else {}),
        )
        if layer == "sky":
            if arguments.alpha_output is not None:
                raise ValueError(
                    "An alpha output needs the composition layer of a Sky + Ground project."
                )
            mosaic = render_project_photo(
                project, arguments.output, job, tone=tone, band=band, options=photo_options
            )
        elif band is not None:
            raise ValueError("A band selection requires the sky layer.")
        else:
            mosaic = render_project_composition_photo(
                project,
                arguments.output,
                job,
                tone=tone,
                layer=layer,
                alpha_destination=arguments.alpha_output,
                options=photo_options,
            )
        result.update(_mosaic_fields(mosaic, project))
        summary = f"Exported {layer} photo with {mosaic.width} x {mosaic.height} pixels."
        photo_lines = mosaic.photo.lines() if mosaic.photo is not None else []
        tonal_lines = mosaic.tonal.lines() if mosaic.tonal is not None else []
        if mosaic.star_color is not None:
            tonal_lines.append(mosaic.star_color.line())
        tonal_lines += _halpha_lines(mosaic.halpha, project.halpha.strength)
        return "\n".join([summary, *_layer_lines(mosaic), *photo_lines, *tonal_lines])
    try:
        mosaic = render_project_layer(
            project,
            arguments.layer,
            arguments.output,
            job,
            band=band,
            alpha_destination=arguments.alpha_output,
        )
    except RefinementRejected as error:
        result["refinement"] = asdict(error.report)
        raise
    result.update(_mosaic_fields(mosaic, project))
    del result["photo"]
    label = f"sky band {band!r}" if band is not None else f"{arguments.layer} layer"
    summary = f"Exported {label} with {mosaic.width} x {mosaic.height} pixels."
    tonal_lines = mosaic.tonal.lines() if mosaic.tonal is not None else []
    return "\n".join([summary, *_layer_lines(mosaic), *tonal_lines])


def _layer_lines(mosaic: MosaicResult) -> list[str]:
    layers = mosaic.layers
    if layers is None:
        return []
    lines = [f"Ground layer: {layers.ground_panels} panels."]
    if layers.left_out:
        names = ", ".join(str(index + 1) for index in layers.left_out)
        lines.append(f"Left out (another sky frame): panel {names}.")
    if layers.fallback_groups:
        names = ", ".join(str(group + 1) for group in layers.fallback_groups)
        lines.append(
            f"Ground group {names} has no Sky + Ground panel: placed at the sky view centre "
            "and levelled to the sky; check its position."
        )
    if layers.gap_fit_fallback:
        lines.append(
            f"Horizon gap fill copied the nearest sky row on {layers.gap_fit_fallback} panel(s) "
            "(too few star-free samples)."
        )
    if layers.filled_px:
        lines.append(
            f"Horizon gap filled: {layers.filled_px} pixels, up to {layers.max_gap_px} rows wide."
        )
    return lines


def _export_wcs(arguments: Namespace, result: dict[str, object], job: JobContext) -> str:
    """Fit and write a TAN-SIP for every panel of the anchored alignment frames."""
    from astromosaic.alignment.derived_wcs import derived_solution_wcs, write_derived_sidecar
    from astromosaic.core.resources import default_working_bytes
    from astromosaic.storage.project import open_project_sky_panel

    job.check_cancelled()
    project = _load_project(arguments.path, result)
    solution = project.current_alignment()
    if solution is None:
        raise ValueError(
            "The project has no current sky alignment. Run 'astromosaic align --save' first."
        )
    derived = derived_solution_wcs(solution, job)
    if not any(item.accepted for item in derived.values()):
        reasons = sorted({item.reason or "" for item in derived.values()})
        raise ValueError("No panel has a derived WCS. " + " ".join(reasons))
    folder: Path = arguments.output
    folder.mkdir(parents=True, exist_ok=False)
    budget = default_working_bytes()
    panels: list[dict[str, object]] = []
    for index, item in derived.items():
        panel = project.panels[index]
        entry: dict[str, object] = {"panel": index + 1, "source": panel.source.path.name}
        entry.update(item.report())
        if item.accepted:
            name = f"{index + 1:02d}-{panel.source.path.stem}"
            with open_project_sky_panel(panel, budget, job) as source:
                sidecar, plain = write_derived_sidecar(folder, name, source, item, job)
            entry.update(sidecar=sidecar.name, wcs=plain.name)
        panels.append(entry)
    written = sum(1 for item in derived.values() if item.accepted)
    result.update(output=str(folder), written=written, panels=panels)
    return f"Wrote derived WCS for {written} of {len(derived)} panel(s) to {folder}."


def run_project(arguments: Namespace, *, context: JobContext | None = None) -> int:
    from astromosaic.core.job import MosaicCancelled

    action = arguments.project_command
    path = arguments.output if action == "create" else arguments.path
    result: dict[str, object] = {
        "schema_version": _REPORT_VERSION,
        "command": f"project {action}",
        "status": "ok",
        "project": str(path),
    }
    exit_code = 0
    with (
        _json_diagnostics() if arguments.json else nullcontext(),
        _interruptible_context() if context is None else nullcontext(context) as job,
    ):
        try:
            if action == "create":
                job.check_cancelled()
                count = _create(arguments, job)
                result["panels"] = count
                message = f"Created project with {count} panel(s)."
            elif action == "bands":
                from astromosaic.storage.project import project_sky_bands

                job.check_cancelled()
                bands = project_sky_bands(_load_project(path, result), job)
                job.check_cancelled()
                result["bands"] = [
                    {"band": label, "panels": [index + 1 for index in indices]}
                    for label, indices in bands.items()
                ]
                message = "\n".join(
                    f"{label} ({len(indices)} panels)" for label, indices in bands.items()
                )
            elif action == "validate":
                from astromosaic.storage.project import halpha_check, validate_project_sky

                job.check_cancelled()
                project = _load_project(path, result)
                band = arguments.band.strip() if arguments.band is not None else None
                if band is not None:
                    result["band"] = band
                sky = validate_project_sky(project, job, arguments.output, band=band)
                job.check_cancelled()
                result.update(
                    layer="sky",
                    panels=sky.panels,
                    width=sky.width,
                    height=sky.height,
                    channels=sky.channels,
                )
                message = (
                    f"Validated {sky.panels} sky panel(s) for {sky.width} x {sky.height} pixels."
                )
                marked = halpha_check(project, job) if band is None else None
                if marked is not None:
                    result["halpha"] = _halpha_fields(marked, project.halpha.strength)
                    lines = _halpha_lines(marked, project.halpha.strength)
                    message = "\n".join([message, *lines])
            elif action == "export-wcs":
                message = _export_wcs(arguments, result, job)
            elif action == "set-photo":
                from astromosaic.storage.project import save_project

                job.check_cancelled()
                project = _photo_options(_load_project(path, result), arguments, job)
                save_project(arguments.output, project, context=job)
                result.update(output=str(arguments.output), panels=len(project.panels))
                message = f"Saved photo settings to {arguments.output}."
            elif action in {
                "set-mode",
                "set-role",
                "auto-masks",
                "set-ground-offset",
                "set-view",
                "set-control-points",
                "set-lens-group",
                "set-halpha",
            }:
                message = _sky_ground_copy(arguments, result, job)
            elif action == "control-points":
                job.check_cancelled()
                message = _list_control(_load_project(path, result), result)
            elif action in {"relink", "solve", "set-optics", "set-enhancement", "enhance"}:
                message = _prepare_copy(arguments, result, job)
            else:
                message = _export(arguments, result, job)
        except (KeyboardInterrupt, MosaicCancelled):
            result["status"] = "cancelled"
            message = "Job interrupted."
            exit_code = 130
        except (OSError, RuntimeError, ValueError, OverflowError) as error:
            result["status"] = "error"
            message = str(error)
            exit_code = 1

    if exit_code:
        result["message"] = message
        if arguments.json:
            _diagnostic("error", message)
        else:
            _print_message(f"astromosaic: {message}", sys.stderr)
    if arguments.json:
        print(json.dumps(result, sort_keys=True))
    elif exit_code == 0:
        _print_message(message, sys.stdout)
    return exit_code
