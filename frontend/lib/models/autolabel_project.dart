class AutolabelProject {
  const AutolabelProject({
    required this.id,
    required this.name,
    required this.imagesDir,
    required this.exportDir,
    required this.annotationsDir,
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
  final String annotationMode;
  final String? coverPath;
  final int? coverRevision;
  final int imageCount;
  final bool hasLabels;
  final bool hasImagesDir;

  bool get isSegmentation => annotationMode == 'segmentation';

  String get pipelineMode => isSegmentation ? 'instance' : 'detection';

  factory AutolabelProject.fromJson(Map<String, dynamic> json) {
    return AutolabelProject(
      id: json['id'] as String,
      name: json['name'] as String? ?? json['id'] as String,
      imagesDir: json['images_dir'] as String? ?? '',
      exportDir: json['export_dir'] as String? ?? '',
      annotationsDir: json['annotations_dir'] as String,
      annotationMode: json['annotation_mode'] as String? ?? 'bbox',
      coverPath: json['cover_path'] as String?,
      coverRevision: (json['cover_revision'] as num?)?.toInt(),
      imageCount: (json['image_count'] as num?)?.toInt() ?? 0,
      hasLabels: json['has_labels'] == true,
      hasImagesDir: json['has_images_dir'] == true,
    );
  }

  Map<String, dynamic> toPayload() {
    return {
      'project_id': id,
      if (imagesDir.isNotEmpty) 'images_dir': imagesDir,
      'annotations_dir': annotationsDir,
      'export_dir': exportDir,
      'output_dir': exportDir,
    };
  }
}
