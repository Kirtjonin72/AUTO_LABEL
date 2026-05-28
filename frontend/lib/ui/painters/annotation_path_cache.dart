import 'package:autolabel/models/label_annotation.dart';
import 'package:autolabel/ui/painters/brush_stroke_painter.dart';
import 'package:flutter/material.dart';

/// Reuses [Path] objects for committed mask polygons between repaints.
class AnnotationPathCache {
  int _signature = 0;
  final Map<int, Path> _pathsById = {};

  Path? pathFor(int annotationId) => _pathsById[annotationId];

  void ensureBuilt({
    required String imageKey,
    required List<LabelAnnotation> annotations,
    required Size imageSize,
    required Size canvasSize,
  }) {
    final signature = Object.hash(
      imageKey,
      canvasSize.width,
      canvasSize.height,
      imageSize.width,
      imageSize.height,
      Object.hashAll(
        annotations.map(
          (annotation) => Object.hash(
            annotation.id,
            Object.hashAll(
              annotation.polygonParts.expand((part) => part),
            ),
          ),
        ),
      ),
    );
    if (signature == _signature) {
      return;
    }
    _signature = signature;
    _pathsById.clear();

    if (imageSize.width <= 0 || imageSize.height <= 0) {
      return;
    }

    final scaleX = canvasSize.width / imageSize.width;
    final scaleY = canvasSize.height / imageSize.height;

    for (final annotation in annotations) {
      if (!annotation.isMask) {
        continue;
      }
      final parts = annotation.polygonPartsPoints(
        imageSize.width,
        imageSize.height,
      );
      if (parts.isEmpty) {
        continue;
      }
      final path = Path()..fillType = PathFillType.evenOdd;
      for (final points in parts) {
        if (points.length >= 3) {
          path.addPolygon(
            [
              for (final point in points)
                Offset(point.dx * scaleX, point.dy * scaleY),
            ],
            true,
          );
        }
      }
      if (!path.getBounds().isEmpty &&
          BrushStrokePainter.isValidMaskPath(path)) {
        _pathsById[annotation.id] = path;
      }
    }
  }

  void clear() {
    _signature = 0;
    _pathsById.clear();
  }
}
