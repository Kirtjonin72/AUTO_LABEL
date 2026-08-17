class DatasetImage {
  const DatasetImage({
    required this.fileName,
    required this.width,
    required this.height,
    required this.imagePath,
    this.labeled = false,
  });

  final String fileName;
  final int width;
  final int height;
  final String imagePath;
  final bool labeled;

  DatasetImage copyWith({
    String? fileName,
    int? width,
    int? height,
    String? imagePath,
    bool? labeled,
  }) {
    return DatasetImage(
      fileName: fileName ?? this.fileName,
      width: width ?? this.width,
      height: height ?? this.height,
      imagePath: imagePath ?? this.imagePath,
      labeled: labeled ?? this.labeled,
    );
  }

  factory DatasetImage.fromJson(Map<String, dynamic> json) {
    return DatasetImage(
      fileName: json['file_name'] as String,
      width: (json['width'] as num).toInt(),
      height: (json['height'] as num).toInt(),
      imagePath: json['image_path'] as String,
      labeled: json['labeled'] == true,
    );
  }
}
