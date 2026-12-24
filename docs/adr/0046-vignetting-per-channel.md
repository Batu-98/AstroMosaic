# ADR-0046 One vignetting curve per channel and relative differences in the tonal solve

- **Date** 2026-12-24
- **Status** Accepted by the owner. [Q-075](../../questions_open_topics.md#q-075---r5b-multiband-against-the-remaining-panel-pattern), [measurement](../../progression.md#2026-12-24---cause-of-the-corner-residual-found-q-075).

## Context

The joint tonal solve compared two corrected panels by their plain difference and fitted one vignetting curve per lens group for all channels. On noisy samples a weaker correction gave smaller differences, so the curve came out too flat. The channels also need different curves on both real sets. The offsets absorbed the rest and tinted whole panels, by 12-25% in blue against green at the panel centers, where a correction should hardly change the color.

## Decision

- Divide each difference by the level of its two samples before minimizing it. The level is taken from the gain and vignetting terms only, so an offset cannot lower the residual. A floor of 5% of the channel's median level keeps it defined near zero.
- Fit one vignetting curve per channel in each lens group. The gain of a panel stays the same for all channels.
- Solve each channel in units of its own median level.
- Accept a curve down to 0.15 of the center brightness (before 0.3) and up to 2% uncertainty at the corner (before 1%). If one channel stays above that, the group gets no curve, so the channels never mix a fitted and a missing one.

## Alternatives

- Relative differences with one curve for all channels: the tint grows to 21-56%.
- The ratio of the two samples: not stable on noisy samples.
- A constant pedestal per camera channel: the center color stays about 10% off.

## Consequences

- The sky color of every aligned color mosaic with *Standard* brightness changes. Projects keep their settings; stored solutions are solved again on the next preview or export.
- The project file format and the CLI JSON fields are unchanged. `corner_vignetting_percent` is now the mean of the channels.
- Seam steps change little, in both directions.
- Star colors do not confirm the weaker blue falloff clearly, so it is an effect measured on the sky, not a proven lens property.
