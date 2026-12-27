# ADR-0056 H-alpha as a layer of its own, added to red after blending

- **Date** 2026-12-27
- **Status** Implemented and merged into the local `main` on 2026-12-27 with the [plan](../superpowers/plans/2026-12-27-halpha-blend.md); the owner's check in a beta is open.

## Context

The owner wants the light of H-alpha frames in the red channel of a color mosaic, with an adjustable strength. The frames come from the same lens as the color frames, through a filter for H-alpha or for H-alpha and O III. Today they cannot share a project with color panels: a render refuses two filters, and unlabeled files would be mixed into the color picture. The [trial](../superpowers/specs/2026-12-25-panorama-reference-design.md#62-h-alpha-trial-2026-12-27) gives the formula and its limits.

## Decision

- **A mark on the panel.** The user marks a panel as H-alpha. The program may suggest it and never decides. A marked panel takes part in Align and stays out of the color render, the brightness match, *Auto color*, the framing and the ground layer. `sky_indices()` keeps its meaning, *panels that take part in Align*; the color render uses the new `color_indices()`.
- **One fit per whole frame.** Green share, color red share and plane are fitted on a grid of its own around each H-alpha frame, never on the view, a crop or a tile. On crops of the same frames the green share was 1.30 and 0.05, instead of 0.93 and 0.61. Previews and exports read the same reduced copy of the frames for it. Only these few numbers are stored, in the step store of [ADR-0048](0048-saved-steps-and-preview-worker.md).
- **The layer is rendered in tiles, like a second mosaic.** Each frame's part of the formula is linear in its own pixels. The existing renderer therefore blends three channels per frame: the red without green and plane, the share of color red to take off, and the edge fade. The color red comes from the finished color tile. Star step and smoothing follow on the merged layer, with a margin around the tile. Nothing of the size of the output is kept in memory.
- **The layer travels beside the pixels.** A rendered tile and a display frame carry it as extra values. The blend itself is one function, used after the color gains and *Neutral shadows* and before the levels, in the export and in the window. The levels are measured without H-alpha.
- **View-only controls.** *Strength*, *Noise threshold* and *Show H-alpha only* start no preview job. As with the photo color of [ADR-0054](0054-panorama-color.md), an export reads them from the current project. *Star light* and the mark rebuild the layer.
- **Nothing changes without it.** Without a marked panel, or at 0%, the layer is not rendered, and files are identical to those of today.
- **CPU first.** Projects with an active H-alpha layer send no scene to the GPU viewer and do not use the GPU export. A shader with the same result is later work.
- **FITS.** The linear cube stays free of H-alpha. The layer is written as the extension `HALPHA`.
- **Turned frames.** Align works on a landscape frame in a portrait group as if the sensor had been turned back. The solution stores the number of quarter turns, and `camera()` gives the camera of the original pixels, so no other code sees the turn.
- **Unequal frames.** One gain and one threshold serve the whole layer. The brightest light of the reference frame and the noise of the noisiest frame set them, so a single exposure beside a stack does not turn its noise red.
- **Same rules in preview and export.** A frame that a photo export cannot read, for example one without a photo profile, is left out with the reason in both. Without a photo as color picture there is no layer.
- **Project.** Manifest version 26, written when a panel is marked or turned, or when the H-alpha settings differ from the defaults.

## Alternatives

- *A merged layer at a fixed coarse scale.* Simple and light, and later easy for the GPU. It would lose H-alpha detail with longer lenses.
- *H-alpha as another band blended by the user in a photo editor.* This is the present way, and the reason for the request.
- *H-alpha before the brightness match.* It would change the match, *Auto color* and the levels, and every change of the strength would render again.
- *A camera RAW path with camera channels.* The normal path separated the nebulae as well, so it is not needed.
- *A mask on the stars.* It cut holes into the nebulae.

## Consequences

- Toward the edges of the H-alpha frames stars can lie up to 4 px beside those of a color frame ([Q-092](../../questions_open_topics.md#q-092---h-alpha-frames-drift-from-the-color-frames-toward-their-edges)).
- H-alpha needs an alignment that holds the marked panels and the color panels in one frame. A marked panel outside it is named with the reason.
- Panning and zooming in the window use the CPU picture for these projects, which is slower than the GPU scene.
- Own green also holds O III and other nebula light with a duoband filter. M8 and M17 lost up to a quarter of their H-alpha red on a test field of the trial. The layer is made for pictures, not for measurements.
- Mono H-alpha frames are refused with a message until a real one is available for the test.
- An older version cannot open a project of version 26.
