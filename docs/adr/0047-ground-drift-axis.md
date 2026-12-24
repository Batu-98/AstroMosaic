# ADR-0047 Solve the ground close to one drift axis

- **Date** 2026-12-24
- **Status** Implemented on branch `ground-ghosting`; waits for the owner's approval. [Q-078](../../questions_open_topics.md#q-078---ghosted-trees-on-panaroma1)

## Context

Between two exposures the sky turns about the celestial pole, so the ground drifts against the stars. The ground stage linked panels by free rotations. On `panaroma1` (a full circle of eight panels with rows above it) three neighbour pairs shared too few features, so the ground fell into two groups and panel 6 had no place. Adding the missing links was not enough: chained around the circle, the links miss closure by about 1 degree, and the bundle adjuster then tilted panels by up to 5 degrees. Nearly every step is off in the same direction. The likely cause is parallax of near trees; this is not proven.

## Decision

- Measure the common drift axis from the accepted ground links and the sky poses. Without a clear axis (fewer than three links, less than 0.5 degrees of drift, or links that disagree) the ground stage works as before.
- Search a rejected pair again along the one remaining angle. Accept it when clearly more matches agree with that angle than with any other.
- Solve a linked group as its sky poses turned by small rotations near the axis. The sky poses close the circle, so all seams share the error.
- Place the ground layer by the panel closest to all others, not by the one nearest the middle of the panorama. The horizon gap is measured from that panel.

Capture times are not used, as the owner decided in Q-055. They served only to check the result.

## Alternatives

- Free rotations with the extra links: panels tilt by up to 5 degrees.
- Leaving the circle open at one seam: a step of about 1 degree there.

## Consequences

- Neighbours can stay 10-20 px apart at full resolution where near trees show parallax. The reported held-out residual of `panaroma1` rises from 9 to 21 px (P95), because the seams now share the closing error.
- The automatic ground position can change in projects whose middle panel is not the closest one. A saved ground offset is relative to it.
- Panels without a sky pose keep the former adjustment. The project file format is unchanged.
