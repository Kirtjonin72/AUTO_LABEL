from __future__ import annotations

from pathlib import Path

from backend.utils.image_io import list_sorted_images


def resolve_images_dir(root: Path | None) -> Path:
    """
    Pick the folder that actually holds dataset images.

    Mining and the annotation editor must use the same directory. Previously,
    mining wrote flat files to ``sportscar/`` while sync/load preferred a
    stale ``sportscar/images/`` subfolder, which wiped labels after labeling.
    """
    if root is None:
        raise ValueError("images_dir is not configured")

    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    nested = root / "images"
    root_files = list_sorted_images(root)
    nested_files = list_sorted_images(nested) if nested.is_dir() else []

    if len(nested_files) > len(root_files):
        return nested
    return root


def purge_mined_images(root: Path | None) -> None:
    """Remove mined image files from both flat and nested layouts."""
    if root is None:
        return

    from backend.utils.purge import purge_directory

    resolved = resolve_images_dir(root)
    purge_directory(resolved)
    nested = Path(root) / "images"
    if nested.is_dir() and nested.resolve() != resolved.resolve():
        purge_directory(nested)
    if resolved.resolve() != Path(root).resolve():
        purge_directory(Path(root))
