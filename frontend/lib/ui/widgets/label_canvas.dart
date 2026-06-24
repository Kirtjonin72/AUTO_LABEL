import 'dart:async';
import 'dart:io';
import 'dart:math' as math;

import 'package:autolabel/core/editor_theme.dart';
import 'package:autolabel/models/app_workspace.dart';
import 'package:autolabel/models/label_annotation.dart';
import 'package:autolabel/ui/painters/annotation_overlay_painter.dart';
import 'package:autolabel/ui/painters/annotation_path_cache.dart';
import 'package:autolabel/ui/painters/brush_stroke_painter.dart';
import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';

typedef StrokeSessionFinish = void Function({bool cancel});

class LabelCanvas extends StatefulWidget {
  const LabelCanvas({
    super.key,
    required this.imagePath,
    required this.imageWidth,
    required this.imageHeight,
    required this.annotations,
    required this.annotationMode,
    required this.tool,
    required this.activeClassColor,
    this.categoryColors = const {},
    required this.brushRadius,
    required this.onCreateBox,
    required this.onSamPointClick,
    required this.onCreateBrushMask,
    this.onEraserClick,
    this.onCommitEraserMask,
    this.onSessionStart,
    this.onSessionFinish,
    this.onRequestFocus,
    this.inputBlocked = false,
    this.pendingSamPoint,
    this.samLoading = false,
  });

  final String imagePath;
  final int imageWidth;
  final int imageHeight;
  final List<LabelAnnotation> annotations;
  final EditorAnnotationMode annotationMode;
  final EditorInteractionTool tool;
  final Color activeClassColor;
  final Map<int, Color> categoryColors;
  final int brushRadius;
  final ValueChanged<List<double>>? onCreateBox;
  final ValueChanged<Offset>? onSamPointClick;
  final Future<bool> Function(List<Offset>)? onCreateBrushMask;
  final ValueChanged<Offset>? onEraserClick;
  final Future<bool> Function(List<Offset>)? onCommitEraserMask;
  final VoidCallback? onSessionStart;
  final StrokeSessionFinish? onSessionFinish;
  final VoidCallback? onRequestFocus;
  final bool inputBlocked;
  final Offset? pendingSamPoint;
  final bool samLoading;

  @override
  State<LabelCanvas> createState() => _LabelCanvasState();
}

class _ViewportMapping {
  const _ViewportMapping(this.displayRect, this.scale);

  final Rect displayRect;
  final double scale;

  static _ViewportMapping compute({
    required Size viewport,
    required Size image,
    double zoom = 1.0,
    Offset pan = Offset.zero,
    double inset = EditorTheme.stageInset,
  }) {
    if (image.width <= 0 || image.height <= 0) {
      return const _ViewportMapping(Rect.zero, 1);
    }
    final inner = Size(
      math.max(0, viewport.width - inset * 2),
      math.max(0, viewport.height - inset * 2),
    );
    if (inner.width <= 0 || inner.height <= 0) {
      return const _ViewportMapping(Rect.zero, 1);
    }
    final baseScale = math.min(
      inner.width / image.width,
      inner.height / image.height,
    );
    final scale = baseScale * zoom;
    final width = image.width * scale;
    final height = image.height * scale;
    return _ViewportMapping(
      Rect.fromLTWH(
        inset + (inner.width - width) * 0.5 + pan.dx,
        inset + (inner.height - height) * 0.5 + pan.dy,
        width,
        height,
      ),
      scale,
    );
  }

  Offset? toImage(Offset viewportPoint) {
    if (!displayRect.contains(viewportPoint)) {
      return null;
    }
    return Offset(
      (viewportPoint.dx - displayRect.left) / scale,
      (viewportPoint.dy - displayRect.top) / scale,
    );
  }
}

class _LabelCanvasState extends State<LabelCanvas> {
  static const _zoomStep = 1.12;
  static const _maxZoom = 12.0;

  Offset? _drawStart;
  Offset? _drawCurrent;
  final List<Offset> _stroke = [];
  List<Offset> _pendingCommitStroke = const [];
  bool _pendingCommitIsEraser = false;
  bool _strokeDragging = false;
  Offset? _lastEraserPoint;

  double _zoom = 1.0;
  Offset _pan = Offset.zero;
  bool _viewPanning = false;
  int? _panPointerId;
  Offset? _lastPanPointer;
  Offset? _pointerDownViewport;
  bool _samClickPending = false;
  Size _viewport = Size.zero;
  final _pathCache = AnnotationPathCache();

  bool get _canRightClickPan => _zoom > 1.0;

  Size get _imageSize =>
      Size(widget.imageWidth.toDouble(), widget.imageHeight.toDouble());

  bool get _isSam =>
      widget.tool == EditorInteractionTool.sam &&
      widget.annotationMode == EditorAnnotationMode.segmentation;
  bool get _isBrush => widget.tool == EditorInteractionTool.brush;
  bool get _isEraserBrush =>
      widget.tool == EditorInteractionTool.eraser &&
      widget.annotationMode == EditorAnnotationMode.segmentation;
  bool get _isEraserBBox =>
      widget.tool == EditorInteractionTool.eraser &&
      widget.annotationMode == EditorAnnotationMode.bbox;
  bool get _isDrawBox => widget.tool == EditorInteractionTool.drawBox;
  bool get _isEraser => _isEraserBrush || _isEraserBBox;
  bool get _usesStrokeSession => _isBrush || _isEraser;

  @override
  void didUpdateWidget(covariant LabelCanvas oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.imagePath != widget.imagePath) {
      _zoom = 1.0;
      _pan = Offset.zero;
      _stroke.clear();
      _pendingCommitStroke = const [];
      _pendingCommitIsEraser = false;
      _pathCache.clear();
      _resetDragState();
      return;
    }
  }

  double _baseScale(Size viewport) {
    if (_imageSize.width <= 0 || _imageSize.height <= 0) {
      return 1;
    }
    final inset = EditorTheme.stageInset;
    return math.min(
      (viewport.width - inset * 2) / _imageSize.width,
      (viewport.height - inset * 2) / _imageSize.height,
    );
  }

  Offset _fitCenter(Size viewport, double scale) {
    final inset = EditorTheme.stageInset;
    final innerW = viewport.width - inset * 2;
    final innerH = viewport.height - inset * 2;
    final width = _imageSize.width * scale;
    final height = _imageSize.height * scale;
    return Offset(
      inset + (innerW - width) * 0.5,
      inset + (innerH - height) * 0.5,
    );
  }

  Offset _clampPan(Size viewport, double zoom, Offset pan) {
    if (zoom <= 1.0) {
      return Offset.zero;
    }

    final inset = EditorTheme.stageInset;
    final innerW = viewport.width - inset * 2;
    final innerH = viewport.height - inset * 2;
    final base = _baseScale(viewport);
    final scale = base * zoom;
    final displayW = _imageSize.width * scale;
    final displayH = _imageSize.height * scale;
    final fit = _fitCenter(viewport, scale);

    var panX = pan.dx;
    var panY = pan.dy;

    if (displayW > innerW) {
      final minPanX = inset + innerW - fit.dx - displayW;
      final maxPanX = inset - fit.dx;
      panX = pan.dx.clamp(minPanX, maxPanX);
    } else {
      panX = 0;
    }

    if (displayH > innerH) {
      final minPanY = inset + innerH - fit.dy - displayH;
      final maxPanY = inset - fit.dy;
      panY = pan.dy.clamp(minPanY, maxPanY);
    } else {
      panY = 0;
    }

    return Offset(panX, panY);
  }

  _ViewportMapping _mapping(Size viewport) {
    final pan = _clampPan(viewport, _zoom, _pan);
    return _ViewportMapping.compute(
      viewport: viewport,
      image: _imageSize,
      zoom: _zoom,
      pan: pan,
    );
  }

  void _applyViewChange(VoidCallback update) {
    setState(() {
      update();
      if (_viewport != Size.zero) {
        _pan = _clampPan(_viewport, _zoom, _pan);
      }
    });
  }

  void _zoomAt(Offset focal, double factor) {
    if (_viewport == Size.zero) {
      return;
    }

    final base = _baseScale(_viewport);
    final oldScale = base * _zoom;
    final fit = _fitCenter(_viewport, oldScale);
    final imageX = (focal.dx - fit.dx - _pan.dx) / oldScale;
    final imageY = (focal.dy - fit.dy - _pan.dy) / oldScale;

    var nextZoom = (_zoom * factor).clamp(1.0, _maxZoom);
    if (nextZoom <= 1.0) {
      _applyViewChange(() {
        _zoom = 1.0;
        _pan = Offset.zero;
      });
      return;
    }

    final newScale = base * nextZoom;
    final newFit = _fitCenter(_viewport, newScale);
    _applyViewChange(() {
      _zoom = nextZoom;
      _pan = Offset(
        focal.dx - newFit.dx - imageX * newScale,
        focal.dy - newFit.dy - imageY * newScale,
      );
    });
  }

  void _onPointerSignal(PointerSignalEvent event) {
    if (event is PointerScrollEvent) {
      final factor = event.scrollDelta.dy > 0 ? 1 / _zoomStep : _zoomStep;
      _zoomAt(event.localPosition, factor);
    }
  }

  void _onPointerDown(PointerDownEvent event) {
    widget.onRequestFocus?.call();
    if (event.buttons == kSecondaryButton && _canRightClickPan) {
      _viewPanning = true;
      _panPointerId = event.pointer;
      _lastPanPointer = event.localPosition;
      return;
    }

    if (event.buttons != kPrimaryButton) {
      return;
    }

    _pointerDownViewport = event.localPosition;

    if (_isSam && !widget.samLoading && _viewport != Size.zero) {
      final point = _mapping(_viewport).toImage(event.localPosition);
      _samClickPending = point != null;
    }
  }

  void _onPointerMove(PointerMoveEvent event) {
    if (!_viewPanning || _lastPanPointer == null) {
      return;
    }
    final delta = event.localPosition - _lastPanPointer!;
    _lastPanPointer = event.localPosition;
    _applyViewChange(() {
      _pan += delta;
    });
  }

  void _stopViewPan(int pointer) {
    if (_panPointerId != pointer) {
      return;
    }
    _viewPanning = false;
    _panPointerId = null;
    _lastPanPointer = null;
  }

  void _onPointerUp(PointerUpEvent event) {
    _stopViewPan(event.pointer);

    if (_samClickPending &&
        _pointerDownViewport != null &&
        !widget.samLoading &&
        _viewport != Size.zero) {
      final moved = (event.localPosition - _pointerDownViewport!).distance;
      if (moved < 8) {
        final point = _mapping(_viewport).toImage(_pointerDownViewport!);
        if (point != null) {
          widget.onSamPointClick?.call(point);
        }
      }
    }

    _pointerDownViewport = null;
    _samClickPending = false;
  }

  void _onPointerCancel(PointerCancelEvent event) {
    _stopViewPan(event.pointer);
    _pointerDownViewport = null;
    _samClickPending = false;
  }

  void _eraseAt(Offset point) {
    if (_lastEraserPoint != null && (point - _lastEraserPoint!).distance < 6) {
      return;
    }
    _lastEraserPoint = point;
    widget.onEraserClick?.call(point);
  }

  void _appendDensifiedPoint(Offset point) {
    BrushStrokePainter.appendDensified(
      _stroke,
      point,
      step: BrushStrokePainter.inputStep(widget.brushRadius.toDouble()),
    );
  }

  void _handlePanStart(DragStartDetails details, _ViewportMapping mapping) {
    if (_viewPanning || widget.inputBlocked) {
      return;
    }
    final point = mapping.toImage(details.localPosition);
    if (point == null) {
      return;
    }

    if (_usesStrokeSession) {
      widget.onSessionStart?.call();
      _strokeDragging = true;
      if (_isBrush || _isEraserBrush) {
        setState(() {
          _stroke
            ..clear()
            ..add(Offset(point.dx.floorToDouble(), point.dy.floorToDouble()));
        });
      } else if (_isEraserBBox) {
        _eraseAt(point);
      }
      return;
    }

    if (_isDrawBox) {
      setState(() {
        _drawStart = point;
        _drawCurrent = point;
      });
    }
  }

  void _handlePanUpdate(DragUpdateDetails details, _ViewportMapping mapping) {
    if (_viewPanning) {
      return;
    }
    final point = mapping.toImage(details.localPosition);
    if (point == null) {
      return;
    }

    if (_isBrush && _strokeDragging) {
      setState(() => _appendDensifiedPoint(point));
      return;
    }

    if (_isEraserBrush && _strokeDragging) {
      setState(() => _appendDensifiedPoint(point));
      return;
    }

    if (_isEraserBBox && _strokeDragging) {
      _eraseAt(point);
      return;
    }

    if (_isDrawBox && _drawStart != null) {
      setState(() => _drawCurrent = point);
    }
  }

  Future<void> _handlePanEnd(DragEndDetails details) async {
    if (_viewPanning) {
      return;
    }

    try {
      if (_isDrawBox && _drawStart != null && _drawCurrent != null) {
        _commitBBox();
      }

      if (_isBrush) {
        final points =
            _stroke.length >= 2 ? List<Offset>.from(_stroke) : null;
        if (points != null) {
          widget.onSessionFinish?.call(cancel: false);
          setState(() {
            _pendingCommitStroke = points;
            _pendingCommitIsEraser = false;
            _stroke.clear();
          });
          unawaited(
            widget.onCreateBrushMask!(points).whenComplete(() {
              if (mounted) {
                setState(() {
                  _pendingCommitStroke = const [];
                  _pendingCommitIsEraser = false;
                });
              }
            }),
          );
        } else {
          widget.onSessionFinish?.call(cancel: true);
        }
      } else if (_isEraserBrush) {
        final points =
            _stroke.length >= 2 ? List<Offset>.from(_stroke) : null;
        if (points != null) {
          widget.onSessionFinish?.call(cancel: false);
          setState(() {
            _pendingCommitStroke = points;
            _pendingCommitIsEraser = true;
            _stroke.clear();
          });
          unawaited(
            widget.onCommitEraserMask!(points).whenComplete(() {
              if (mounted) {
                setState(() {
                  _pendingCommitStroke = const [];
                  _pendingCommitIsEraser = false;
                });
              }
            }),
          );
        } else {
          widget.onSessionFinish?.call(cancel: true);
        }
      } else if (_strokeDragging) {
        widget.onSessionFinish?.call();
      }
    } finally {
      _strokeDragging = false;
      _lastEraserPoint = null;
      if (mounted) {
        setState(() {
          _resetDragState();
        });
      }
    }
  }

  void _commitBBox() {
    final start = _drawStart;
    final end = _drawCurrent;
    if (start == null || end == null) {
      _resetDragState();
      return;
    }
    final width = widget.imageWidth.toDouble();
    final height = widget.imageHeight.toDouble();
    final minX = (start.dx < end.dx ? start.dx : end.dx).clamp(0.0, width);
    final minY = (start.dy < end.dy ? start.dy : end.dy).clamp(0.0, height);
    final maxX = (start.dx > end.dx ? start.dx : end.dx).clamp(0.0, width);
    final maxY = (start.dy > end.dy ? start.dy : end.dy).clamp(0.0, height);
    if ((maxX - minX) >= 3 && (maxY - minY) >= 3) {
      widget.onCreateBox?.call([
        minX / width,
        minY / height,
        maxX / width,
        maxY / height,
      ]);
    }
    _resetDragState();
  }

  void _resetDragState() {
    _drawStart = null;
    _drawCurrent = null;
  }

  List<double>? _draftBoxNorm() {
    final start = _drawStart;
    final end = _drawCurrent;
    if (start == null || end == null) {
      return null;
    }
    final width = widget.imageWidth.toDouble();
    final height = widget.imageHeight.toDouble();
    final minX = (start.dx < end.dx ? start.dx : end.dx).clamp(0.0, width);
    final minY = (start.dy < end.dy ? start.dy : end.dy).clamp(0.0, height);
    final maxX = (start.dx > end.dx ? start.dx : end.dx).clamp(0.0, width);
    final maxY = (start.dy > end.dy ? start.dy : end.dy).clamp(0.0, height);
    return [minX / width, minY / height, maxX / width, maxY / height];
  }

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, constraints) {
        final viewport = Size(constraints.maxWidth, constraints.maxHeight);
        _viewport = viewport;
        final mapping = _mapping(viewport);

        final activeStroke = _stroke.isNotEmpty
            ? _stroke
            : (_pendingCommitStroke.length >= 2
                ? _pendingCommitStroke
                : const <Offset>[]);
        final activeStrokeIsEraser =
            (_isEraserBrush && _stroke.isNotEmpty) || _pendingCommitIsEraser;
        if (_imageSize.width > 0 && _imageSize.height > 0) {
          _pathCache.ensureBuilt(
            imageKey: widget.imagePath,
            annotations: widget.annotations,
            imageSize: _imageSize,
          );
        }

        final devicePixelRatio = MediaQuery.devicePixelRatioOf(context);
        final cacheWidth = (mapping.displayRect.width * devicePixelRatio)
            .round()
            .clamp(1, 8192);
        final cacheHeight = (mapping.displayRect.height * devicePixelRatio)
            .round()
            .clamp(1, 8192);

        return ClipRect(
          child: ColoredBox(
            color: EditorTheme.stageSurface,
            child: Listener(
              onPointerSignal: _onPointerSignal,
              onPointerDown: _onPointerDown,
              onPointerMove: _onPointerMove,
              onPointerUp: _onPointerUp,
              onPointerCancel: _onPointerCancel,
              child: GestureDetector(
                behavior: HitTestBehavior.opaque,
                onPanStart: _isDrawBox || _usesStrokeSession
                    ? (details) => _handlePanStart(details, mapping)
                    : null,
                onPanUpdate: _isDrawBox || _usesStrokeSession
                    ? (details) => _handlePanUpdate(details, mapping)
                    : null,
                onPanEnd: _handlePanEnd,
                child: Stack(
                  fit: StackFit.expand,
                  clipBehavior: Clip.hardEdge,
                  children: [
                    if (mapping.displayRect != Rect.zero)
                      Positioned.fromRect(
                        rect: mapping.displayRect,
                        child: Stack(
                          fit: StackFit.expand,
                          children: [
                            Image.file(
                              File(widget.imagePath),
                              fit: BoxFit.fill,
                              width: mapping.displayRect.width,
                              height: mapping.displayRect.height,
                              cacheWidth: cacheWidth,
                              cacheHeight: cacheHeight,
                              filterQuality: FilterQuality.medium,
                              gaplessPlayback: true,
                            ),
                            CustomPaint(
                              painter: AnnotationOverlayPainter(
                                annotations: widget.annotations,
                                renderMode: widget.annotationMode,
                                pathCache: _pathCache,
                                categoryColors: widget.categoryColors,
                                draftBoxNorm: _draftBoxNorm(),
                                draftColor: widget.activeClassColor,
                                imageSize: _imageSize,
                                activeStroke: activeStroke,
                                activeStrokeRadius: widget.brushRadius,
                                activeStrokeIsEraser: activeStrokeIsEraser,
                                pendingSamPoint: widget.pendingSamPoint,
                                pendingSamColor: widget.activeClassColor,
                              ),
                            ),
                          ],
                        ),
                      ),
                  ],
                ),
              ),
            ),
          ),
        );
      },
    );
  }
}
