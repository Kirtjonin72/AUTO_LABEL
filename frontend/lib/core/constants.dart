/// Application-wide constants: networking, models, pipelines, and export formats.
class AppConstants {
  AppConstants._();

  // --- Backend connectivity ---

  static const backendPort = 8765;
  static const wsUrl = 'ws://127.0.0.1:8765/ws';
  static const healthUrl = 'http://127.0.0.1:8765/health';

  // --- Segmentation models (SAM 2 / SAM 3) ---

  static const segmentationModels = [
    'none',
    'sam2-tiny',
    'sam2-small',
    'sam2-base-plus',
    'sam2-large',
    'sam3.1',
  ];

  /// Editor sidebar list (SAM 2 point-click only; SAM 3.1 is Create-only).
  static const samSegmentationModels = [
    'sam2-tiny',
    'sam2-small',
    'sam2-base-plus',
    'sam2-large',
  ];

  static const segmentationModelLabels = {
    'none': 'None (detection only)',
    'sam2-tiny': 'SAM 2.1 Tiny — auto-download, lowest VRAM',
    'sam2-small': 'SAM 2.1 Small — auto-download, balanced',
    'sam2-base-plus': 'SAM 2.1 Base+ — auto-download, higher quality',
    'sam2-large': 'SAM 2.1 Large — auto-download, best quality',
    'sam3.1': 'SAM 3.1 — text prompts (Create only)',
  };

  /// Create / pipeline picker (includes SAM 3.1; excludes detection-only).
  static const createSegmentationModels = [
    'sam2-tiny',
    'sam2-small',
    'sam2-base-plus',
    'sam2-large',
    'sam3.1',
  ];

  static String segmentationModelLabel(String id) =>
      segmentationModelLabels[id] ?? id;

  // --- Pipeline modes ---

  static const pipelineModes = [
    'detection',
    'instance',
    'semantic',
    'panoptic',
  ];

  static const detectionPipelineModes = ['detection'];

  static const segmentationPipelineModes = [
    'instance',
    'semantic',
    'panoptic',
  ];

  static List<String> pipelineModesForAnnotationMode(String? annotationMode) {
    if (annotationMode == 'segmentation') {
      return List<String>.from(segmentationPipelineModes);
    }
    if (annotationMode == 'bbox') {
      return List<String>.from(detectionPipelineModes);
    }
    return List<String>.from(pipelineModes);
  }

  static const pipelineModeLabels = {
    'detection': 'Object detection — bounding boxes',
    'instance': 'Instance segmentation',
    'semantic': 'Semantic segmentation',
    'panoptic': 'Panoptic segmentation',
  };

  static String pipelineModeLabel(String id) => pipelineModeLabels[id] ?? id;

  // --- Export formats ---

  static const exportFormatShortLabels = {
    'yolo': 'YOLO TXT',
    'voc': 'Pascal VOC',
    'semantic_png': 'Semantic PNG',
    'rle': 'RLE JSON',
    'binary_masks': 'Binary masks',
    'panoptic_coco': 'Panoptic COCO',
  };

  static const exportFormatDescriptions = {
    'yolo': 'One .txt per image with bbox or polygon lines.',
    'voc': 'One Pascal VOC XML per image with pixel bboxes.',
    'semantic_png': 'Train index PNGs (*.png) plus preview images (*_preview.png).',
    'rle': 'Compressed masks stored in annotations_rle.json.',
    'binary_masks': 'One numbered PNG per image (0001.png, 0002.png, …).',
    'panoptic_coco': 'RGB-encoded panoptic PNG plus panoptic.json.',
  };

  /// Legacy combined labels (name + description).
  static const exportFormatLabels = {
    'yolo': 'YOLO TXT — bbox or polygon lines per image',
    'voc': 'Pascal VOC XML — pixel bboxes per image',
    'semantic_png': 'Semantic PNG — train indices (*.png) + preview (*_preview.png)',
    'rle': 'RLE JSON — compressed masks in annotations_rle.json',
    'binary_masks': 'Binary masks — one PNG per image (0001.png, 0002.png, …)',
    'panoptic_coco': 'COCO Panoptic — RGB PNG + panoptic.json',
  };

  static String exportFormatLabel(String id) => exportFormatLabels[id] ?? id;

  static String exportFormatShortLabel(String id) =>
      exportFormatShortLabels[id] ?? id;

  static String exportFormatDescription(String id) =>
      exportFormatDescriptions[id] ?? '';

  static const exportFormatsByPipelineMode = {
    'detection': ['yolo', 'voc'],
    'semantic': ['semantic_png', 'rle'],
    'instance': ['yolo', 'binary_masks', 'rle'],
    'panoptic': ['panoptic_coco'],
  };

  static const defaultExportFormatsByPipelineMode = {
    'detection': ['yolo'],
    'semantic': ['semantic_png'],
    'instance': ['yolo'],
    'panoptic': ['panoptic_coco'],
  };

  static const exportFormatsByEditorMode = {
    'bbox': ['yolo', 'voc'],
    'segmentation': ['yolo', 'binary_masks', 'rle', 'semantic_png'],
  };

  static List<String> exportFormatsForPipelineMode(String mode) =>
      List<String>.from(exportFormatsByPipelineMode[mode] ?? const ['yolo']);

  static List<String> exportFormatsForProjectAnnotationMode(String mode) =>
      exportFormatsForPipelineMode(
        mode == 'segmentation' ? 'instance' : 'detection',
      );

  static List<String> defaultExportFormatsForPipelineMode(String mode) =>
      List<String>.from(
        defaultExportFormatsByPipelineMode[mode] ?? const ['yolo'],
      );

  static List<String> exportFormatsForEditorMode(String mode) =>
      List<String>.from(exportFormatsByEditorMode[mode] ?? const ['yolo']);

  /// Images fetched per WebSocket page when opening large datasets.
  static const datasetPageSize = 500;
}
