import 'dart:ui';

class LabelAnnotation {
  LabelAnnotation({
    required this.id,
    required this.categoryId,
    required this.label,
    required this.bboxNorm,
    required List<double> polygonNorm,
    List<List<double>>? polygonParts,
  })  : polygonNorm = List<double>.from(polygonNorm),
        polygonParts = polygonParts
                ?.map((part) => List<double>.from(part))
                .toList() ??
            const [];

  final int id;
  final int categoryId;
  final String label;
  final List<double> bboxNorm;
  List<double> polygonNorm;
  final List<List<double>> polygonParts;

  bool get hasPolygon =>
      polygonParts.isNotEmpty || polygonNorm.length >= 6;

  bool get isMask {
    for (final part in allPolygonNorms) {
      if (_isMaskPart(part)) {
        return true;
      }
    }
    return false;
  }

  List<List<double>> get allPolygonNorms {
    if (polygonParts.isNotEmpty) {
      return polygonParts;
    }
    if (polygonNorm.length >= 6) {
      return [polygonNorm];
    }
    return const [];
  }

  bool _isMaskPart(List<double> part) {
    if (part.length < 6) {
      return false;
    }
    if (part.length > 8) {
      return true;
    }
    final xs = [part[0], part[2], part[4], part[6]];
    final ys = [part[1], part[3], part[5], part[7]];
    final xUnique = xs.map((v) => (v * 1000).round()).toSet().length <= 2;
    final yUnique = ys.map((v) => (v * 1000).round()).toSet().length <= 2;
    return !(xUnique && yUnique);
  }

  List<List<Offset>> polygonPartsPoints(double width, double height) {
    final parts = allPolygonNorms;
    if (parts.isEmpty) {
      return [bboxCorners(width, height)];
    }
    return parts
        .map(
          (part) => [
            for (var index = 0; index < part.length; index += 2)
              Offset(part[index] * width, part[index + 1] * height),
          ],
        )
        .where((points) => points.length >= 3)
        .toList();
  }

  List<Offset> bboxCorners(double width, double height) {
    if (bboxNorm.length < 4) {
      return const [];
    }
    final x1 = bboxNorm[0] * width;
    final y1 = bboxNorm[1] * height;
    final x2 = bboxNorm[2] * width;
    final y2 = bboxNorm[3] * height;
    return [
      Offset(x1, y1),
      Offset(x2, y1),
      Offset(x2, y2),
      Offset(x1, y2),
    ];
  }

  factory LabelAnnotation.fromJson(Map<String, dynamic> json) {
    final rawParts = json['polygon_parts'] as List<dynamic>? ?? const [];
    final polygonParts = rawParts
        .map(
          (part) => (part as List<dynamic>)
              .map((value) => (value as num).toDouble())
              .toList(),
        )
        .toList();
    final polygonNorm = (json['polygon_norm'] as List<dynamic>? ?? const [])
        .map((value) => (value as num).toDouble())
        .toList();

    return LabelAnnotation(
      id: (json['id'] as num).toInt(),
      categoryId: (json['category_id'] as num).toInt(),
      label: json['label'] as String? ?? 'object',
      bboxNorm: (json['bbox_norm'] as List<dynamic>)
          .map((value) => (value as num).toDouble())
          .toList(),
      polygonNorm: polygonNorm,
      polygonParts: polygonParts.isNotEmpty ? polygonParts : null,
    );
  }
}
