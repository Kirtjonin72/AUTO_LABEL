import 'dart:math' as math;

import 'package:autolabel/core/editor_theme.dart';
import 'package:flutter/material.dart';

/// Draws strokes as a single round-capped polyline path.
///
/// Visually equivalent to the backend rasterization (circles swept along each
/// segment = capsule), but O(1) draw calls per frame instead of one circle per
/// line pixel, which caused lag on long strokes.
class BrushStrokePainter {
  static bool isValidMaskPath(Path path) {
    final bounds = path.getBounds();
    return bounds.left.isFinite &&
        bounds.top.isFinite &&
        bounds.width.isFinite &&
        bounds.height.isFinite &&
        !bounds.isEmpty &&
        bounds.width > 0 &&
        bounds.height > 0;
  }

  /// Paints one or more paths in a single tinted layer (uniform alpha, no crash).
  static void paintMaskPaths(
    Canvas canvas,
    List<Path> paths,
    Color color, {
    double alpha = EditorTheme.maskOverlayAlpha,
  }) {
    final valid = paths.where(isValidMaskPath).toList(growable: false);
    if (valid.isEmpty) {
      return;
    }

    var bounds = valid.first.getBounds();
    for (var index = 1; index < valid.length; index++) {
      bounds = bounds.expandToInclude(valid[index].getBounds());
    }
    if (bounds.isEmpty || !bounds.width.isFinite || !bounds.height.isFinite) {
      return;
    }

    canvas.saveLayer(
      bounds,
      Paint()
        ..colorFilter = ColorFilter.mode(
          color.withValues(alpha: alpha),
          BlendMode.srcIn,
        ),
    );
    final fill = Paint()
      ..color = const Color(0xFFFFFFFF)
      ..style = PaintingStyle.fill
      ..isAntiAlias = false;
    for (final path in valid) {
      canvas.drawPath(path, fill);
    }
    canvas.restore();
  }

  /// Paints a brush stroke with the same flat color/alpha as committed mask polygons.
  ///
  /// A single drawPath applies alpha uniformly (self-overlaps within one draw
  /// op do not double-blend), so no saveLayer/tint pass is needed anymore.
  static void paintStroke(
    Canvas canvas,
    List<Offset> points,
    double radius,
    Color color, {
    double alpha = EditorTheme.maskOverlayAlpha,
  }) {
    if (points.isEmpty) {
      return;
    }
    final paint = Paint()
      ..color = color.withValues(alpha: alpha)
      ..isAntiAlias = false;
    _drawStroke(canvas, points, radius, paint);
  }

  static void paintEraserCutout(
    Canvas canvas,
    List<Offset> points,
    double radius,
  ) {
    if (points.isEmpty) {
      return;
    }
    final paint = Paint()
      ..blendMode = BlendMode.dstOut
      ..color = const Color(0xFFFFFFFF)
      ..style = PaintingStyle.fill
      ..isAntiAlias = false;
    _drawStroke(canvas, points, radius, paint);
  }

  static void _drawStroke(
    Canvas canvas,
    List<Offset> points,
    double radius,
    Paint paint,
  ) {
    if (points.length == 1) {
      _drawDot(canvas, points.first, radius, paint);
      return;
    }
    paint
      ..style = PaintingStyle.stroke
      ..strokeWidth = math.max(1.0, radius * 2)
      ..strokeCap = StrokeCap.round
      ..strokeJoin = StrokeJoin.round;
    final path = Path()
      ..moveTo(
        points.first.dx.roundToDouble(),
        points.first.dy.roundToDouble(),
      );
    for (var index = 1; index < points.length; index++) {
      path.lineTo(
        points[index].dx.roundToDouble(),
        points[index].dy.roundToDouble(),
      );
    }
    canvas.drawPath(path, paint);
  }

  static void _drawDot(
      Canvas canvas, Offset center, double radius, Paint paint) {
    paint.style = PaintingStyle.fill;
    final cx = center.dx.roundToDouble();
    final cy = center.dy.roundToDouble();
    if (radius <= 0.5) {
      canvas.drawRect(Rect.fromLTWH(cx, cy, 1, 1), paint);
      return;
    }
    canvas.drawCircle(Offset(cx, cy), radius, paint);
  }

  /// Append a pointer sample floored to whole pixels, skipping duplicates.
  ///
  /// No densification needed: the preview polyline and the backend Bresenham
  /// both bridge the gap between consecutive samples with straight segments.
  static void appendPoint(List<Offset> stroke, Offset point) {
    final target = Offset(point.dx.floorToDouble(), point.dy.floorToDouble());
    if (stroke.isNotEmpty && stroke.last == target) {
      return;
    }
    stroke.add(target);
  }
}
