"""Bundled native camera pixel sizes in µm. See docs/camera-pixel-sizes.md."""

import re

_MODEL = re.compile(r"[^a-z0-9]")
_MAKERS = ("nikon", "canon", "sony", "fujifilm", "zwo", "qhyccd")
_PIXEL_SIZES = {
    "z6": 5.94,
    "z62": 5.94,
    "z6ii": 5.94,
    "z7": 4.35,
    "z72": 4.35,
    "z7ii": 4.35,
    "z8": 4.35,
    "d5300": 3.92,
    "d5600": 3.92,
    "d750": 5.97,
    "d850": 4.35,
    "eos6d": 6.55,
    "eos6dmarkii": 5.67,
    "eosr5": 4.40,
    "eosr6": 6.56,
    "eosr6markii": 6.00,
    "eosr7": 3.20,
    "eosr8": 6.00,
    "ilce7r": 4.88,
    "a7r": 4.88,
    "ilce7m3": 5.93,
    "a7iii": 5.93,
    "ilce7m4": 5.12,
    "a7iv": 5.12,
    "ilce7rm4": 3.76,
    "ilce7rm4a": 3.76,
    "a7riv": 3.76,
    "ilce7rm5": 3.76,
    "a7rv": 3.76,
    "xt3": 3.77,
    "xt4": 3.77,
    "xt5": 3.04,
    "asi1600mmpro": 3.80,
    "asi183mcpro": 2.40,
    "asi183mmpro": 2.40,
    "asi2600mcpro": 3.76,
    "asi2600mmpro": 3.76,
    "asi294mcpro": 4.63,
    "asi533mcpro": 3.76,
    "asi533mmpro": 3.76,
    "asi585mcpro": 2.90,
}


def camera_pixel_size(model: object) -> float | None:
    if not isinstance(model, str):
        return None
    key = _MODEL.sub("", model.lower().replace("α", "a"))
    for maker in _MAKERS:
        if key.startswith(maker):
            key = key.removeprefix(maker)
            break
    return _PIXEL_SIZES.get(key)
