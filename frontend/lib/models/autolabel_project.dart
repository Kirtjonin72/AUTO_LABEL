import 'package:autolabel/core/constants.dart';

class AutolabelProject {
  const AutolabelProject({
    required this.id,
    required this.name,
    required this.imagesDir,
    required this.exportDir,
    required this.annotationsDir,
    this.pipelineMode = 'detection',
    this.annotationMode = 'bbox',
    this.coverPath,
    this.coverRevision,
    this.imageCount = 0,
    this.hasLabels = false,
    this.hasImagesDir = false,
  });

  final String id;
  final String name;
  final String imagesDir;
  final String exportDir;
  final String annotationsDir;
  final String pipelineMode;
  final String annotationMode;
  final String? coverPath;
  final int? coverRevision;
  final int imageCount;
  final bool hasLabels;
  final bool hasImagesDir;

  factory AutolabelProject.fromJson(Map<String, dynamic> json) {
    final annotationMode = json['annotation_mode'] as String? ?? 'bbox';
    final pipelineMode = AppConstants.normalizePipelineMode(
      json['pipeline_mode'] as String?,
      annotationMode: annotationMode,
    );
    return AutolabelProject(
      id: json['id'] as String,
      name: json['name'] as String? ?? json['id'] as String,
      imagesDir: json['images_dir'] as String? ?? '',
      exportDir: json['export_dir'] as String? ?? '',
      annotationsDir: json['annotations_dir'] as String,
      pipelineMode: pipelineMode,
      annotationMode: annotationMode,
      coverPath: json['cover_path'] as String?,
      coverRevision: (json['cover_revision'] as num?)?.toInt(),
      imageCount: (json['image_count'] as num?)?.toInt() ?? 0,
      hasLabels: json['has_labels'] == true,
      hasImagesDir: json['has_images_dir'] == true,
    );
  }

  AutolabelProject copyWith({int? imageCount, bool? hasLabels}) {
    return AutolabelProject(
      id: id,
      name: name,
      imagesDir: imagesDir,
      exportDir: exportDir,
      annotationsDir: annotationsDir,
      pipelineMode: pipelineMode,
      annotationMode: annotationMode,
      coverPath: coverPath,
      coverRevision: coverRevision,
      imageCount: imageCount ?? this.imageCount,
      hasLabels: hasLabels ?? this.hasLabels,
      hasImagesDir: hasImagesDir,
    );
  }

  Map<String, dynamic> toPayload() {
    return {
      'project_id': id,
      'pipeline_mode': pipelineMode,
      if (imagesDir.isNotEmpty) 'images_dir': imagesDir,
      'annotations_dir': annotationsDir,
      'export_dir': exportDir,
      'output_dir': exportDir,
    };
  }
}
