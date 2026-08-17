import 'package:autolabel/core/editor_theme.dart';
import 'package:autolabel/models/app_workspace.dart';
import 'package:autolabel/models/label_annotation.dart';
import 'package:autolabel/ui/painters/annotation_path_cache.dart';
import 'package:autolabel/ui/painters/brush_stroke_painter.dart';
import 'package:flutter/material.dart';

class AnnotationOverlayPainter extends CustomPainter {
  AnnotationOverlayPainter({
    required this.annotations,
    required this.renderMode,
    this.pathCache,
    this.categoryColors = const {},
    this.draftBoxNorm,
    this.draftColor = EditorTheme.accent,
    this.imageSize = Size.zero,
    this.activeStroke = const [],
    this.activeStrokeRadius = 18,
    this.activeStrokeIsEraser = false,
    this.pendingSamPoint,
    this.pendingSamColor = EditorTheme.accent,
  });

  final List<LabelAnnotation> annotations;
  final EditorAnnotationMode renderMode;
  final AnnotationPathCache? pathCache;
  final Map<int, Color> categoryColors;
  final List<double>? draftBoxNorm;
  final Color draftColor;
  final Size imageSize;
  final List<Offset> activeStroke;
  final int activeStrokeRadius;
  final bool activeStrokeIsEraser;
  final Offset? pendingSamPoint;
  final Color pendingSamColor;

  Color _colorForCategory(int categoryId) =>
      categoryColors[categoryId] ?? EditorTheme.colorForCategory(categoryId);

  Offset _toDisplay(Offset imagePoint, Size canvasSize) {
    if (imageSize.width <= 0 || imageSize.height <= 0) {
      return imagePoint;
    }
    return Offset(
      imagePoint.dx * canvasSize.width / imageSize.width,
      imagePoint.dy * canvasSize.height / imageSize.height,
    );
  }

  double _displayRadius(Size canvasSize) {
    if (imageSize.width <= 0) {
      return activeStrokeRadius.toDouble();
    }
    return activeStrokeRadius * canvasSize.width / imageSize.width;
  }

  Path? _pathForAnnotation(
    LabelAnnotation annotation, {
    Path? cached,
  }) {
    if (cached != null && BrushStrokePainter.isValidMaskPath(cached)) {
      return cached;
    }
    final parts = annotation.polygonPartsPoints(
      imageSize.width,
      imageSize.height,
    );
    if (parts.isEmpty) {
      return null;
    }
    final path = Path()..fillType = PathFillType.evenOdd;
    for (final points in parts) {
      if (points.length >= 3) {
        path.addPolygon(points, true);
      }
    }
    return path.getBounds().isEmpty ? null : path;
  }

  @override
  void paint(Canvas canvas, Size size) {
    final bboxStroke = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 2
      ..isAntiAlias = true;
    final maskFill = Paint()
      ..style = PaintingStyle.fill
      ..isAntiAlias = true;

    final useEraserLayer = renderMode == EditorAnnotationMode.segmentation &&
        activeStrokeIsEraser &&
        activeStroke.isNotEmpty;

    if (useEraserLayer) {
      canvas.saveLayer(Offset.zero & size, Paint());
    }

    if (renderMode == EditorAnnotationMode.segmentation) {
      final scaleX = imageSize.width > 0 ? size.width / imageSize.width : 1.0;
      final scaleY =
          imageSize.height > 0 ? size.height / imageSize.height : 1.0;
      final pathsByCategory = <int, List<Path>>{};
      for (final annotation in annotations) {
        if (!annotation.isMask) {
          continue;
        }
        final path = _pathForAnnotation(
          annotation,
          cached: pathCache?.pathFor(annotation.id),
        );
        if (path == null) {
          continue;
        }
        pathsByCategory
            .putIfAbsent(annotation.categoryId, () => <Path>[])
            .add(path);
      }

      canvas.save();
      canvas.scale(scaleX, scaleY);
      for (final entry in pathsByCategory.entries) {
        final color = _colorForCategory(entry.key);
        BrushStrokePainter.paintMaskPaths(canvas, entry.value, color);
      }
      canvas.restore();
    } else {
      for (final annotation in annotations) {
        final color = _colorForCategory(annotation.categoryId);
        if (annotation.bboxNorm.length >= 4) {
          bboxStroke.color = color;
          maskFill.color = color.withValues(alpha: 0.22);
          final rect = Rect.fromLTRB(
            annotation.bboxNorm[0] * size.width,
            annotation.bboxNorm[1] * size.height,
            annotation.bboxNorm[2] * size.width,
            annotation.bboxNorm[3] * size.height,
          );
          canvas.drawRect(rect, maskFill);
          canvas.drawRect(rect, bboxStroke);
        }
      }
    }

    if (renderMode == EditorAnnotationMode.segmentation &&
        activeStroke.isNotEmpty) {
      final points = activeStroke
          .map((point) => _toDisplay(point, size))
          .toList(growable: false);
      if (activeStrokeIsEraser) {
        BrushStrokePainter.paintEraserCutout(
          canvas,
          points,
          _displayRadius(size),
        );
      } else {
        BrushStrokePainter.paintStroke(
          canvas,
          points,
          _displayRadius(size),
          draftColor,
          clipBounds: Offset.zero & size,
        );
      }
    }

    if (useEraserLayer) {
      canvas.restore();
    }

    if (renderMode == EditorAnnotationMode.bbox) {
      final draft = draftBoxNorm;
      if (draft != null && draft.length >= 4) {
        final rect = Rect.fromLTRB(
          draft[0] * size.width,
          draft[1] * size.height,
          draft[2] * size.width,
          draft[3] * size.height,
        );
        canvas.drawRect(
          rect,
          Paint()
            ..color = draftColor.withValues(alpha: 0.15)
            ..style = PaintingStyle.fill,
        );
        _drawDashedRect(canvas, rect, draftColor);
      }
    }

    final samPoint = pendingSamPoint;
    if (renderMode == EditorAnnotationMode.segmentation && samPoint != null) {
      final center = _toDisplay(samPoint, size);
      final outer = Paint()
        ..color = pendingSamColor
        ..style = PaintingStyle.fill
        ..isAntiAlias = true;
      final inner = Paint()
        ..color = Colors.white
        ..style = PaintingStyle.fill
        ..isAntiAlias = true;
      canvas.drawCircle(center, 7, outer);
      canvas.drawCircle(center, 3, inner);
    }
  }

  void _drawDashedRect(Canvas canvas, Rect rect, Color color) {
    const dash = 8.0;
    const gap = 5.0;
    final paint = Paint()
      ..color = color
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1.5;

    for (final edge in [
      (Offset(rect.left, rect.top), Offset(rect.right, rect.top)),
      (Offset(rect.right, rect.top), Offset(rect.right, rect.bottom)),
      (Offset(rect.right, rect.bottom), Offset(rect.left, rect.bottom)),
      (Offset(rect.left, rect.bottom), Offset(rect.left, rect.top)),
    ]) {
      final start = edge.$1;
      final end = edge.$2;
      final total = (end - start).distance;
      if (total <= 0) {
        continue;
      }
      final direction = (end - start) / total;
      var traveled = 0.0;
      while (traveled < total) {
        final segEnd = traveled + dash > total ? total : traveled + dash;
        canvas.drawLine(
          start + direction * traveled,
          start + direction * segEnd,
          paint,
        );
        traveled += dash + gap;
      }
    }
  }

  @override
  bool shouldRepaint(covariant AnnotationOverlayPainter oldDelegate) {
    return oldDelegate.annotations != annotations ||
        oldDelegate.renderMode != renderMode ||
        oldDelegate.pathCache != pathCache ||
        oldDelegate.categoryColors != categoryColors ||
        oldDelegate.draftBoxNorm != draftBoxNorm ||
        oldDelegate.draftColor != draftColor ||
        oldDelegate.imageSize != imageSize ||
        oldDelegate.activeStroke != activeStroke ||
        oldDelegate.activeStrokeRadius != activeStrokeRadius ||
        oldDelegate.activeStrokeIsEraser != activeStrokeIsEraser ||
        oldDelegate.pendingSamPoint != pendingSamPoint;
  }
}
