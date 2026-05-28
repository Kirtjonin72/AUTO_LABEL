import 'dart:ui';

import 'package:autolabel/models/label_annotation.dart';

LabelAnnotation? findTopmostAnnotationAt(
  List<LabelAnnotation> annotations,
  Offset point,
  double width,
  double height,
) {
  for (var index = annotations.length - 1; index >= 0; index--) {
    if (_containsPoint(annotations[index], point, width, height)) {
      return annotations[index];
    }
  }
  return null;
}

bool _containsPoint(
  LabelAnnotation annotation,
  Offset point,
  double width,
  double height,
) {
  if (annotation.isMask) {
    for (final part in annotation.polygonPartsPoints(width, height)) {
      if (part.length < 3) {
        continue;
      }
      final path = Path()..addPolygon(part, true);
      if (path.contains(point)) {
        return true;
      }
    }
    return false;
  }

  if (annotation.bboxNorm.length < 4) {
    return false;
  }

  final rect = Rect.fromLTRB(
    annotation.bboxNorm[0] * width,
    annotation.bboxNorm[1] * height,
    annotation.bboxNorm[2] * width,
    annotation.bboxNorm[3] * height,
  );
  return rect.contains(point);
}
