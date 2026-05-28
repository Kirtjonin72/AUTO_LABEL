import 'package:autolabel/core/editor_theme.dart';
import 'package:flutter/material.dart';

/// Bresenham + round stamps — matches backend rasterization (hard edges, Paint-like).
class BrushStrokePainter {
  /// Step between samples while dragging (pixels in image space).
  static double inputStep(double brushRadius) =>
      (brushRadius * 0.35).clamp(2.0, 8.0);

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
    if (bounds.isEmpty ||
        !bounds.width.isFinite ||
        !bounds.height.isFinite) {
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
  /// Stamps are fully opaque inside a layer, then tinted once — avoids soft overlap
  /// from stacking semi-transparent circles (which looked different after Apply).
  static void paintStroke(
    Canvas canvas,
    List<Offset> points,
    double radius,
    Color color, {
    Rect? clipBounds,
    double alpha = EditorTheme.maskOverlayAlpha,
  }) {
    if (points.isEmpty) {
      return;
    }

    final layerBounds = _layerBounds(points, radius, clipBounds);
    if (layerBounds.isEmpty) {
      return;
    }

    canvas.saveLayer(
      layerBounds,
      Paint()
        ..colorFilter = ColorFilter.mode(
          color.withValues(alpha: alpha),
          BlendMode.srcIn,
        ),
    );
    final stamp = Paint()
      ..color = const Color(0xFFFFFFFF)
      ..style = PaintingStyle.fill
      ..isAntiAlias = false;
    _drawStroke(canvas, points, radius, stamp);
    canvas.restore();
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

  static Rect _layerBounds(
    List<Offset> points,
    double radius,
    Rect? clipBounds,
  ) {
    var minX = points.first.dx;
    var maxX = minX;
    var minY = points.first.dy;
    var maxY = minY;
    for (final point in points) {
      if (point.dx < minX) {
        minX = point.dx;
      }
      if (point.dx > maxX) {
        maxX = point.dx;
      }
      if (point.dy < minY) {
        minY = point.dy;
      }
      if (point.dy > maxY) {
        maxY = point.dy;
      }
    }
    var bounds = Rect.fromLTRB(
      minX - radius,
      minY - radius,
      maxX + radius,
      maxY + radius,
    );
    if (clipBounds != null) {
      bounds = bounds.intersect(clipBounds);
    }
    return bounds;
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
    for (var index = 0; index < points.length - 1; index++) {
      _drawLine(canvas, points[index], points[index + 1], radius, paint);
    }
  }

  static void _drawDot(Canvas canvas, Offset center, double radius, Paint paint) {
    final cx = center.dx.round();
    final cy = center.dy.round();
    if (radius <= 0.5) {
      canvas.drawRect(Rect.fromLTWH(cx.toDouble(), cy.toDouble(), 1, 1), paint);
      return;
    }
    canvas.drawCircle(Offset(cx.toDouble(), cy.toDouble()), radius, paint);
  }

  static void _drawLine(
    Canvas canvas,
    Offset from,
    Offset to,
    double radius,
    Paint paint,
  ) {
    var x0 = from.dx.round();
    var y0 = from.dy.round();
    final x1 = to.dx.round();
    final y1 = to.dy.round();

    final dx = (x1 - x0).abs();
    final dy = (y1 - y0).abs();
    final sx = x0 < x1 ? 1 : -1;
    final sy = y0 < y1 ? 1 : -1;
    var err = dx - dy;

    while (true) {
      _drawDot(canvas, Offset(x0.toDouble(), y0.toDouble()), radius, paint);
      if (x0 == x1 && y0 == y1) {
        break;
      }
      final e2 = 2 * err;
      if (e2 > -dy) {
        err -= dy;
        x0 += sx;
      }
      if (e2 < dx) {
        err += dx;
        y0 += sy;
      }
    }
  }

  /// Insert intermediate points so fast mouse moves stay continuous.
  static void appendDensified(
    List<Offset> stroke,
    Offset point, {
    required double step,
  }) {
    final target = Offset(point.dx.floorToDouble(), point.dy.floorToDouble());
    if (stroke.isEmpty) {
      stroke.add(target);
      return;
    }
    final last = stroke.last;
    if (last == target) {
      return;
    }
    final delta = target - last;
    final distance = delta.distance;
    if (distance <= step) {
      stroke.add(target);
      return;
    }
    final segments = (distance / step).ceil();
    for (var part = 1; part <= segments; part++) {
      final t = part / segments;
      final sample = Offset(
        (last.dx + delta.dx * t).floorToDouble(),
        (last.dy + delta.dy * t).floorToDouble(),
      );
      if (stroke.last != sample) {
        stroke.add(sample);
      }
    }
  }
}
