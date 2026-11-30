"""Decode a bounded JPEG, PNG or WebP upload without trusting its filename."""
from PIL import Image, ImageOps, UnidentifiedImageError


def read_photo(upload):
    if not upload or not upload.filename:
        raise ValueError("Choose a JPG, PNG, or WebP image.")
    try:
        with Image.open(upload.stream) as source:
            if source.format not in {"JPEG", "PNG", "WEBP"}:
                raise ValueError("Choose a JPG, PNG, or WebP image.")
            if source.width * source.height > 16_000_000 or min(source.size) < 32:
                raise ValueError("Use an image between 32 pixels per edge and 16 megapixels.")
            image = ImageOps.exif_transpose(source)
            image.thumbnail((1600, 1600))
            return image.convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError("The selected image could not be read.") from exc
