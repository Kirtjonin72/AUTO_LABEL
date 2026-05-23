from __future__ import annotations

from pathlib import Path

from backend.ai.factory import AIEngineFactory
from backend.ai.florence_tasks import (
    caption_matches_prompt,
    generate_caption,
    numpy_rgb_to_pil,
    vqa_yes_no,
)
from backend.utils.image_io import load_bgr_image, load_rgb_image


def verify_target_in_image(path: Path, prompt: str, factory: AIEngineFactory) -> bool:
    bgr = load_bgr_image(path)
    rgb = load_rgb_image(None, bgr)
    pil_image = numpy_rgb_to_pil(rgb)
    florence = factory.get_florence()

    question = f"Is there a {prompt.strip()} in this image?"
    if vqa_yes_no(florence, pil_image, question):
        return True

    caption = generate_caption(florence, pil_image)
    return caption_matches_prompt(caption, prompt)
