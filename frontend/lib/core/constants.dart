/// App-wide constants: backend URLs, SAM models, pipeline modes, export formats.
class AppConstants {
  AppConstants._();

  // --- Backend connectivity ---

  static const appVersion = '0.1.0';

  static const backendPort = 8765;
  static const wsUrl = 'ws://127.0.0.1:8765/ws';
  static const healthUrl = 'http://127.0.0.1:8765/health';

  // --- Segmentation models (SAM 2 / SAM 3) ---

  /// Editor sidebar list (SAM 2 point-click only; SAM 3.1 is Create-only).
  static const samSegmentationModels = [
    'sam2-tiny',
    'sam2-small',
    'sam2-base-plus',
    'sam2-large',
  ];

  static const segmentationModelLabels = {
    'none': 'None (detection only)',
    'sam2-tiny': 'SAM 2.1 Tiny',
    'sam2-small': 'SAM 2.1 Small',
    'sam2-base-plus': 'SAM 2.1 Base+',
    'sam2-large': 'SAM 2.1 Large',
    'sam3.1': 'SAM 3.1',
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

  /// Florence-2 variants used with SAM 2.1 for phrase grounding / detection.
  static const detectionModels = [
    'florence-2-base',
    'florence-2-large',
  ];

  static const detectionModelLabels = {
    'florence-2-base': 'Florence-2 Base',
    'florence-2-large': 'Florence-2 Large',
  };

  static String detectionModelLabel(String id) =>
      detectionModelLabels[id] ?? id;

  /// Create / pipeline picker: SAM 2.1 runs with Florence-2 for labeling.
  static String createSegmentationModelLabel(String id) =>
      segmentationModelLabels[id] ?? id;

  // --- Pipeline modes ---

  static const pipelineModes = [
    'detection',
    'instance',
    'semantic',
    'panoptic',
  ];

  static const pipelineModeLabels = {
    'detection': 'Object Detection',
    'instance': 'Instance segmentation',
    'semantic': 'Semantic segmentation',
    'panoptic': 'Panoptic segmentation',
  };

  static String pipelineModeLabel(String id) => pipelineModeLabels[id] ?? id;

  static String normalizePipelineMode(
    String? mode, {
    String? annotationMode,
  }) {
    final normalized = (mode ?? '').trim().toLowerCase();
    if (pipelineModes.contains(normalized)) {
      return normalized;
    }
    if (annotationMode == 'segmentation') {
      return 'instance';
    }
    return 'detection';
  }

  // --- Export formats ---

  static const exportFormatShortLabels = {
    'yolo': 'YOLO TXT',
    'yolo_box': 'YOLO boxes',
    'voc': 'XML',
    'semantic_png': 'Semantic PNG',
    'rle': 'RLE JSON',
    'panoptic_coco': 'Panoptic COCO',
  };

  static const exportFormatDescriptions = {
    'yolo':
        'One .txt per image. Each line is a class id and a polygon, with values from 0 to 1. Detection mode writes a box instead, because it has no mask.',
    'yolo_box':
        'One .txt per image for a detector. Each line is class cx cy width height, all from 0 to 1. Tiny fragments are left out.',
    'voc':
        'One XML file per image. Each object is a box in pixels: the class name, then left, top, right, and bottom.',
    'semantic_png':
        'One PNG per image. Labeled pixels are 255. Background is 0.',
    'rle':
        'One JSON file for the set. Each object has a class id and a mask written as runs of on and off pixels.',
    'panoptic_coco':
        'One color PNG per image, plus one JSON file. Each color marks one segment. The JSON lists its class. Black means unlabeled.',
  };

  static String exportFormatShortLabel(String id) =>
      exportFormatShortLabels[id] ?? id;

  static String exportFormatDescription(String id) =>
      exportFormatDescriptions[id] ?? '';

  static const exportFormatsByPipelineMode = {
    'detection': ['yolo', 'voc'],
    'semantic': ['semantic_png', 'rle'],
    'instance': ['yolo', 'yolo_box', 'rle'],
    'panoptic': ['panoptic_coco'],
  };

  static const defaultExportFormatsByPipelineMode = {
    'detection': <String>[],
    'semantic': <String>[],
    'instance': <String>[],
    'panoptic': <String>[],
  };

  static List<String> exportFormatsForPipelineMode(String mode) =>
      List<String>.from(exportFormatsByPipelineMode[mode] ?? const ['yolo']);

  static List<String> defaultExportFormatsForPipelineMode(String mode) =>
      List<String>.from(
        defaultExportFormatsByPipelineMode[mode] ?? const <String>[],
      );

  /// Images fetched per WebSocket page when opening large datasets.
  static const datasetPageSize = 500;
}
