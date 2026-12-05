# Sky Segmentation: Survey and U²-Net Trial

Date: 2026-12-05. Context: automatic sky masks of the *Sky + Ground* workflow, stage S1 ([design Section 6](superpowers/specs/2026-12-04-sky-ground-workflow-design.md#6-masks), [Q-056](../questions_open_topics.md#q-056---automatic-sky-masks-miss-lit-foreground-and-leave-open-columns-unclassified)). The owner asked how Photoshop finds the sky, which open-source work exists, and for a trial of the U²-Net sky model.

## Summary

- Photoshop's *Select Sky* and *Sky Replacement* use a closed machine-learning segmentation model (Adobe Sensei). Adobe publishes no architecture, training data or accuracy, so there is no algorithm to follow.
- Night-landscape stackers find the sky semi-automatically: Starry Landscape Stacker grows a mask from star "dots" placed in the sky; Sequator leaves the sky region to the user. Our estimator follows the same idea (starry region reaching the top is sky) without user input.
- Of the open-source sky models, only the U²-Net sky model by xiongzhu666 is usable with a permissive license (MIT, ONNX).
- In the trial on our three sets, U²-Net draws excellent boundaries on frames with a visible horizon. It fixes `panaroma1` panel 2, our only *Review* panel. It fails on star-only frames and on frames where the horizon is small or the stars are dense: it calls the starry sky ground. It also labels brightly lit foliage as sky.
- **Recommendation:** keep our estimator as the decision maker. U²-Net is worth considering later as an optional second opinion for *Review* panels, where both methods see a horizon. It is not worth a new runtime dependency for S1. Decide before S3, when the edge refinement is planned.

## Photoshop

- *Select › Sky* analyzes the scene and selects the sky. *Sky Replacement* uses the same masking and adds blending. [Adobe help](https://helpx.adobe.com/photoshop/desktop/quick-actions/select-skies-in-images.html)
- Both run on Sensei machine-learning models that Adobe says "know the difference between the foreground and the sky". [Adobe blog](https://blog.adobe.com/en/publish/2020/10/20/photoshop-the-worlds-most-advanced-ai-application-for-creatives), [TechRadar](https://www.techradar.com/news/photoshop-teases-ai-feature-that-gives-your-photos-an-entirely-new-sky)
- Press coverage describes supervised training on millions of images with labeled elements. This is a general description, not a documented detail of the sky model. [TechCrunch](https://techcrunch.com/2020/10/20/adobe-photoshop-gets-new-ai-smarts-with-neural-filters-sky-replacement-and-more)

## Night-landscape stackers

- **Starry Landscape Stacker (macOS):** places red dots on stars in the sky and grows a sky mask from them; the user paints or erases where it is wrong and may add dots near a horizon with few stars. It also accepts an external mask, for example one from Photoshop. [Processing images](https://www.sites.google.com/site/starrylandscapestacker/processing-images-with-starry-landscape-stacker-version-1-9), [Version 1.3.1](https://www.sites.google.com/site/starrylandscapestacker/Version-1-3-1), [External masks](https://www.sites.google.com/site/starrylandscapestacker/externally-generated-masks)
- **Sequator (Windows):** no automatic detection. The user marks the sky with a boundary line, a gradient or a brush. [Manual](https://sites.google.com/view/sequator/manual)

## Open-source work

| Project | What it is | License (checked 2026-12-05) | Fit |
| --- | --- | --- | --- |
| [xiongzhu666/Sky-Segmentation-and-Post-processing](https://github.com/xiongzhu666/Sky-Segmentation-and-Post-processing) | U²-Net trained on sky; mask refinement after Liba et al. 2020 | MIT | Usable. The ONNX file (176 MB) is mirrored on [Hugging Face](https://huggingface.co/JianyuanWang/skyseg) under MIT |
| [Parskatt/skyseg](https://github.com/Parskatt/skyseg) | Python wrapper of the model above with a color-model refinement | No license file | Code not reusable; the model is |
| [SkyWater-Seg](https://huggingface.co/Realcat/skywater_seg) | SegFormer-B2 fine-tuned on ADE20K: background, sky, water, person; ONNX | MIT (model card) | Second candidate; the base checkpoint's terms need checking |
| [NVlabs/SegFormer](https://github.com/NVlabs/SegFormer) | General scene segmentation, ADE20K has a sky class | NVIDIA source code license (no SPDX) | Not usable for distribution |
| [jiupinjia/SkyAR](https://github.com/jiupinjia/SkyAR) | Video sky replacement ([paper](https://levir.buaa.edu.cn/static/pdfs/2022_zhengxia_zou_castle.pdf)) | No license file | Not usable |
| [OpenDroneMap/SkyRemoval](https://github.com/OpenDroneMap/SkyRemoval) | Sky masks for photogrammetry | AGPL-3.0 | Not compatible with our distribution model |
| [google/sky-optimization](https://google.github.io/sky-optimization) | Low-light sky segmentation ([Liba et al., CVPRW 2020](https://openaccess.thecvf.com/content_CVPRW_2020/papers/w31/Liba_Sky_Optimization_Semantically_Aware_Image_Processing_of_Skies_in_Low-Light_CVPRW_2020_paper.pdf)) | Apache-2.0 | Sky-mask dataset published; model weights not found |

Classical methods: Shen et al. (2013) find one sky/ground boundary per column from image gradients, and later work solves the horizon line by dynamic programming over an energy function. They fail where non-sky regions look like sky, such as lit trees, water or white buildings. [Sensors 2018](https://www.mdpi.com/1424-8220/18/4/1060), [horizon comparison](https://arxiv.org/pdf/1805.08105). Our `masking.horizon_labels` cross-check belongs to this family. Other related work: [Segmenting Sky Pixels in Images](https://arxiv.org/pdf/1712.09161) and [nighttime sky/cloud segmentation](https://arxiv.org/pdf/1705.10583).

No open-source tool was found for foreground masks in starry landscape photos.

## U²-Net trial

**Setup.** `skyseg.onnx` from Hugging Face `JianyuanWang/skyseg` (SHA-256 `ab9c34c64c3d821220a2886a4a06da4642ffa14d5b30e8d5339056a089aa1d39`, matching the published ETag), onnxruntime 1.32.0 in a separate scratch environment, not the project environment. The inputs were the 384-cell mask thumbnails of all 33 panels of `pano16-denoise`, `pano16` and `panaroma1`, in two stretches: the desktop display stretch and an asinh stretch. The model runs at 320 × 320 with ImageNet normalization, and sky is a probability above 0.5. Our masks come from `estimate_mask` at commit `11db60c`.

**Results** (share of cells where U²-Net with the asinh stretch agrees with our mask):

| Frame type | Panels | Agreement | Who is right |
| --- | --- | --- | --- |
| Visible horizon, dark or ridge foreground | `pano16*` 1, 3, 4; `panaroma1` 3–7, 13 | 0.93–0.997 | Both. U²-Net's edges are a little smoother; the tree on `pano16-denoise` 1 matches to the branches |
| Brightly lit foliage | `panaroma1` 1, 8 | 0.86–0.91 | Ours. U²-Net labels the brightest lit crowns sky |
| Large lit pines against the sky | `panaroma1` 2 (our *Review*) | 0.60 | U²-Net. It labels the pines ground; ours labels the left pines sky |
| Small horizon, much sky | `pano16*` 2, 5; `panaroma1` 9–12, 16 | 0.70–0.99 | Mostly both; where they differ, ours. U²-Net breaks dense star fields into ground patches (`pano16` 5, `panaroma1` 11 and 16); with the display stretch it calls almost all of `panaroma1` 11 ground |
| Star-only frames | `panaroma1` 14, 15, 17–23 | 0.00–0.80 | Ours. U²-Net calls most or all of the starry sky ground |

**Cost.** 176 MB model; onnxruntime adds about 54 MB installed. CPU time is 0.16 s per 320 × 320 frame after a 0.3 s load.

**Reading.** U²-Net was trained on daytime photos. It recognizes a sky by its smoothness and its place above a horizon, not by its stars. A frame full of stars with no horizon looks like texture to it, so it calls that texture ground. Our estimator works the other way round: stars mark the sky, and structure joined to the bottom edge marks the ground. The two methods fail on different frames.

**Possible use (not planned).** For a panel our estimator flags *Review* where both methods find a horizon, U²-Net could be offered as an alternative mask, or replace the horizon detector as the cross-check. This would need:

- an optional dependency on onnxruntime;
- a model download the user agrees to, not shipped in the package;
- a redistribution review ([Q-005](../questions_open_topics.md#q-005---application-licensing-and-distribution-model));
- the asinh stretch on the input.

Not needed for S1: one panel in 33 needs review, and the editor fixes it.

The comparison images stay in the session scratchpad, not in the repository, because they show the owner's images.

## Follow-up: improving our estimator

Date: 2026-12-05. With the Milky Way floor (structure below 7% of the sky level stays sky), lit foliage was the main source of missed ground: its glints are single bright cells on the thumbnail and counted as stars. Three ideas were tried in the scratchpad:

- **Edge sharpness** (foliage edges are sharp, the Milky Way's are soft): no separation; a dark-fringe variant turned the sky between branches into ground. Dropped.
- **Verified stars** (peaks that match a star in the overlapping panel): matches exist only in the overlaps, and the sky near the horizon has none. Dropped.
- **Star shape** (adopted): a glint is about twice as wide as a star on the source pixels. Peaks wider than 1.6 times the median width of the peaks in the top quarter of the frame are glints when they form a cluster (at least half of the peaks, and at least three, in the 31-cell star window). A lone wide peak, such as a noise maximum on a sky patch between dark branches, is kept as a star: removing it emptied sparse star windows and turned sky around the `pano16-denoise` tree into ground.

Result on all 33 panels: `panaroma1` panel 2 changes from *Review* (ground 31%) to *Auto* (ground 75%, the lit pines included), and the lit crown on `panaroma1` panel 6 becomes ground. `pano16-denoise` and `pano16` change by at most 0.2 points. Every panel is *Auto*. The measurement reads the source once per panel in tiles.
