import 'package:autolabel/models/label_annotation.dart';
import 'package:autolabel/ui/painters/brush_stroke_painter.dart';
import 'package:flutter/material.dart';

/// Reuses [Path] objects for committed mask polygons between repaints.
///
/// Paths are stored in image pixel coordinates so zoom/pan does not invalidate
/// the cache.
class AnnotationPathCache {
  String _imageKey = '';
  Size _imageSize = Size.zero;
  List<LabelAnnotation>? _lastAnnotations;
  final Map<int, Path> _pathsById = {};
  final Map<int, int> _signatureById = {};

  Path? pathFor(int annotationId) => _pathsById[annotationId];

  void ensureBuilt({
    required String imageKey,
    required List<LabelAnnotation> annotations,
    required Size imageSize,
  }) {
    if (imageSize.width <= 0 || imageSize.height <= 0) {
      return;
    }

    // Fast path: the provider replaces the annotations list instance on every
    // change, so an identical list means nothing to re-hash or rebuild. This
    // avoids hashing every polygon point on each canvas rebuild.
    if (imageKey == _imageKey &&
        imageSize == _imageSize &&
        identical(annotations, _lastAnnotations)) {
      return;
    }

    if (imageKey != _imageKey || imageSize != _imageSize) {
      _imageKey = imageKey;
      _imageSize = imageSize;
      _pathsById.clear();
      _signatureById.clear();
    }

    final liveIds = <int>{};
    for (final annotation in annotations) {
      if (!annotation.isMask) {
        continue;
      }
      liveIds.add(annotation.id);
      _ensurePathForAnnotation(annotation, imageSize);
    }

    for (final id in _pathsById.keys.toList()) {
      if (!liveIds.contains(id)) {
        _pathsById.remove(id);
        _signatureById.remove(id);
      }
    }
    _lastAnnotations = annotations;
  }

  void _ensurePathForAnnotation(
    LabelAnnotation annotation,
    Size imageSize,
  ) {
    final signature = Object.hash(
      annotation.id,
      Object.hashAll(
        annotation.polygonParts.expand((part) => part),
      ),
    );
    if (_signatureById[annotation.id] == signature &&
        _pathsById.containsKey(annotation.id)) {
      return;
    }

    final parts = annotation.polygonPartsPoints(
      imageSize.width,
      imageSize.height,
    );
    if (parts.isEmpty) {
      return;
    }

    final path = Path()..fillType = PathFillType.evenOdd;
    for (final points in parts) {
      if (points.length >= 3) {
        path.addPolygon(points, true);
      }
    }

    if (!path.getBounds().isEmpty && BrushStrokePainter.isValidMaskPath(path)) {
      _pathsById[annotation.id] = path;
      _signatureById[annotation.id] = signature;
    }
  }

  void clear() {
    _imageKey = '';
    _imageSize = Size.zero;
    _lastAnnotations = null;
    _pathsById.clear();
    _signatureById.clear();
  }
}
