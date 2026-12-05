import numpy as np

from backend.ai.masks import mask_to_polygons
from backend.export.yolo import export_coco_to_yolo_labels


def test_mask_polygons_drop_specks_and_simplify() -> None:
    mask = np.zeros((400, 400), dtype=np.uint8)
    mask[40:280, 40:300] = 1
    mask[10:16, 10:16] = 1
    mask[120:150, 120:160] = 0

    polygons = mask_to_polygons(mask)
    assert len(polygons) == 1
    assert len(polygons[0].segmentation) < 80


def test_yolo_box_export_skips_fragments(tmp_path) -> None:
    coco = {
        "images": [{"id": 1, "file_name": "car.jpg", "width": 1000, "height": 1000}],
        "categories": [{"id": 1, "name": "car"}],
        "annotations": [
            {
                "id": 1,
                "image_id": 1,
                "category_id": 1,
                "bbox": [100, 100, 400, 300],
                "area": 120000,
                "segmentation": [100, 100, 500, 100, 500, 400, 100, 400],
            },
            {
                "id": 2,
                "image_id": 1,
                "category_id": 1,
                "bbox": [10, 10, 8, 8],
                "area": 64,
                "segmentation": [10, 10, 18, 10, 18, 18, 10, 18],
            },
        ],
    }

    files, lines, _names = export_coco_to_yolo_labels(
        coco,
        tmp_path,
        boxes_only=True,
    )
    text = (tmp_path / "car.txt").read_text(encoding="utf-8").strip()
    parts = text.split()
    assert files == 1
    assert lines == 1
    assert len(parts) == 5
    assert parts[0] == "0"
