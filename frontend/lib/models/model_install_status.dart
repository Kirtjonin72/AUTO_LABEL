class ModelInstallStatus {
  const ModelInstallStatus({
    required this.id,
    required this.category,
    required this.label,
    required this.description,
    required this.installed,
    this.sizeBytes,
    this.downloading = false,
    this.progress,
    this.downloadMessage,
  });

  final String id;
  final String category;
  final String label;
  final String description;
  final bool installed;
  final int? sizeBytes;
  final bool downloading;
  final double? progress;
  final String? downloadMessage;

  ModelInstallStatus copyWith({
    String? id,
    String? category,
    String? label,
    String? description,
    bool? installed,
    int? sizeBytes,
    bool? downloading,
    double? progress,
    String? downloadMessage,
    bool clearProgress = false,
    bool clearDownloadMessage = false,
  }) {
    return ModelInstallStatus(
      id: id ?? this.id,
      category: category ?? this.category,
      label: label ?? this.label,
      description: description ?? this.description,
      installed: installed ?? this.installed,
      sizeBytes: sizeBytes ?? this.sizeBytes,
      downloading: downloading ?? this.downloading,
      progress: clearProgress ? null : (progress ?? this.progress),
      downloadMessage: clearDownloadMessage
          ? null
          : (downloadMessage ?? this.downloadMessage),
    );
  }

  factory ModelInstallStatus.fromJson(Map<String, dynamic> json) {
    return ModelInstallStatus(
      id: json['id'] as String? ?? '',
      category: json['category'] as String? ?? '',
      label: json['label'] as String? ?? '',
      description: json['description'] as String? ?? '',
      installed: json['installed'] == true,
      sizeBytes: json['size_bytes'] as int?,
    );
  }
}
