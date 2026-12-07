# ADR-0040 Retire the Phase 3E 2D foreground path

- **Date** 2026-12-07
- **Status** Accepted. Implements the retirement in [Section 10 of the Sky + Ground design](../superpowers/specs/2026-12-04-sky-ground-workflow-design.md#10-storage-cli-and-retirement-of-the-2d-path) for stage [S5](../core_base_update.md#sg--sky-and-ground-layers-s1s5). Supersedes [ADR-0015](0015-independent-layer-rendering.md) and [ADR-0023](0023-terrain-control-point-registration.md); [ADR-0007](0007-sky-and-foreground-mosaics.md) stays as the product requirement.

## Context

Phase 3E and 7E rendered the foreground as a separate 2D layer: foreground masks aligned by translation or terrain control points (similarity), a shared-horizon placement (`CompositionSpec`) and a 2D composition beside the sky. The Sky + Ground workflow (S1–S4) stitches the ground on the sphere with the sky's lens, places it with a rotation `G` and a user offset, and composes both layers in the CPU renderer and the GPU viewer. A 2D alignment cannot be converted to rotations, and two composition paths doubled the desktop menus, the CLI and the tests.

## Decision

- **Removed from the desktop:** the *Layers* menu items Align Foreground (Match Translations, Review Control Points…), Foreground Alignment Details…, Propose Placement and Composition Settings…, and the *Foreground* layer. Simple projects list only the Sky layer; Sky + Ground projects list Sky, Composition and Ground. *Check Foreground* and *Auto Sky Mask…* stay: they feed the Sky + Ground masks.
- **Removed from the CLI:** `project align-foreground`, `propose-placement`, `set-placement` and `fit-foreground`, and `--layer foreground`. `composition` and `ground` layers need a Sky + Ground project.
- **Removed from storage and the pipeline:** `SavedForeground`, `MosaicProject.foreground` and `.composition`, `CompositionSpec` and `LayerPlacement` (`geometry/image.py`), and `pipeline/foreground.py`, `layers.py`, `control_points.py`, `ground_features.py` and `ground_patches.py`, with their tests and the Phase 4B benchmark tool. The Phase 9 history acceptance tool lost its terrain-editor step.
- **Migration:** a manifest with a `foreground` or `composition` object still loads. Their content is ignored, a Simple project switches to Sky + Ground mode, the masks stay, and `MosaicProject.load_notes` carries one notice: the 2D alignment and placement were dropped and the ground should be aligned again with Align. The CLI prints it to stderr and adds `notes` to its JSON report; the desktop shows it on open and marks the project modified, so saving writes the migrated manifest. Saved manifests no longer contain those objects. Manifest versions 7 and 8 are still read; the writer no longer selects them, and manifests without the removed objects save byte for byte as before.

## Consequences

- Phase 3E, 4B and 7E results recorded in `progression.md` and the phase documents can no longer be replayed from the current code; they remain reproducible from their tagged commits.
- A ground-only project that relied on the 2D path must be aligned again in Sky + Ground mode.
- R6's planned sky and ground control-point editor starts fresh on the sphere model rather than from the 2D terrain editor.
