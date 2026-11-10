part of 'app_state_provider.dart';

/// Annotations: create, SAM, brush, eraser, undo/redo, cache, prefetch.
extension AppStateAnnotations on AppStateProvider {
  Future<void> createAnnotationFromBox(List<double> bboxNorm) async {
    if (_editorAnnotationMode != EditorAnnotationMode.bbox) {
      _flashEditorToast('This dataset uses segmentation masks, not boxes');
      return;
    }
    final image = currentDatasetImage;
    if (_activeDatasetDir == null || image == null) {
      return;
    }
    if (_editorCategories.isEmpty) {
      _flashEditorToast('Add a class first');
      return;
    }

    final targetFileName = image.fileName;
    final category = activeCategory;
    _flashEditorToast('Saving…');
    _pushUndoSnapshot();
    try {
      final response = await _webSocketService.createAnnotation(
        datasetPayload: _datasetPayload(),
        fileName: targetFileName,
        label: category.name,
        categoryId: category.id,
        bboxNorm: bboxNorm,
      );
      if (response['type'] == 'error') {
        _dropLastUndo();
        _flashEditorToast(response['message'] as String? ?? 'Create failed');
        return;
      }

      final created = LabelAnnotation.fromJson(
        response['annotation'] as Map<String, dynamic>,
      );
      if (_isStillOnImage(targetFileName)) {
        _currentAnnotations = [..._currentAnnotations, created];
        _adjustAnnotationCount(1);
        _syncCurrentAnnotationsToCache();
      } else {
        _dropLastUndo();
        final cached = _annotationCache[targetFileName] ?? const [];
        _cacheAnnotationsForFile(targetFileName, [...cached, created]);
        _updateLabeledFlagForFile(targetFileName, true);
      }
      _flashEditorToast('Label saved');
    } catch (error) {
      _dropLastUndo();
      _flashEditorToast('Create failed: $error');
    }
  }

  Future<void> createSamMaskAt(Offset point) async {
    if (!_segmentationMode || _samProcessing) {
      return;
    }
    final image = currentDatasetImage;
    if (_activeDatasetDir == null || image == null) {
      _flashEditorToast('Image not ready yet');
      return;
    }
    if (_editorCategories.isEmpty) {
      _flashEditorToast('Add a class first');
      return;
    }

    final targetFileName = image.fileName;
    final category = activeCategory;
    _pushUndoSnapshot();
    _pendingSamPoint = point;
    _samProcessing = true;
    _flashEditorToast('Saving…');
    try {
      final response = await _webSocketService.samPointMask(
        datasetPayload: _datasetPayload(),
        fileName: targetFileName,
        x: point.dx,
        y: point.dy,
        label: category.name,
        categoryId: category.id,
        engineConfig: _editorEngineConfigJson,
      );
      if (response['type'] == 'error') {
        _dropLastUndo();
        _flashEditorToast(response['message'] as String? ?? 'SAM failed');
        return;
      }

      if (_isStillOnImage(targetFileName)) {
        _replaceCategoryAnnotations(
          _parseAnnotationsList(response['annotations']),
          category.id,
          fileName: targetFileName,
        );
        _syncCurrentAnnotationsToCache();
      } else {
        _dropLastUndo();
      }
      final warning = response['warning'] as String?;
      _flashEditorToast(
        warning != null && warning.isNotEmpty ? warning : 'Mask saved',
      );
    } catch (error) {
      _dropLastUndo();
      _flashEditorToast('SAM failed: $error');
    } finally {
      _samProcessing = false;
      _pendingSamPoint = null;
      _notify();
    }
  }

  /// Groups eraser deletes into one undo step until the stroke ends.
  void beginStrokeSession() {
    _strokeSessionActive = true;
    _strokeSessionUndoPushed = false;
  }

  void finishStrokeSession() {
    _strokeSessionActive = false;
    _strokeSessionUndoPushed = false;
  }

  Future<bool> commitEraserMask(List<Offset> strokePoints) async {
    if (!_segmentationMode) {
      _flashEditorToast('Eraser brush works in segmentation mode only');
      return false;
    }
    final image = currentDatasetImage;
    if (_activeDatasetDir == null || image == null || strokePoints.length < 2) {
      return false;
    }

    final fileName = image.fileName;
    _pushUndoSnapshot();
    try {
      final response = await _webSocketService.eraseBrushMask(
        datasetPayload: _datasetPayload(),
        fileName: fileName,
        strokes: [_flattenStroke(strokePoints)],
        brushRadius: _brushRadius,
      );
      if (response['type'] == 'error') {
        throw StateError(response['message'] as String? ?? 'Eraser failed');
      }
      if (!_isStillOnImage(fileName)) {
        _dropLastUndo();
        return false;
      }
      _currentAnnotations = _parseAnnotationsList(response['annotations']);
      _syncCurrentAnnotationsToCache();
      _notify();
      return true;
    } catch (error) {
      _dropLastUndo();
      _flashEditorToast('Eraser failed: $error');
      return false;
    }
  }

  Future<bool> commitBrushMask(List<Offset> strokePoints) async {
    if (!_segmentationMode) {
      _flashEditorToast('Brush works in segmentation mode only');
      return false;
    }
    final image = currentDatasetImage;
    if (_activeDatasetDir == null || image == null || strokePoints.length < 2) {
      return false;
    }
    if (_editorCategories.isEmpty) {
      _flashEditorToast('Add a class first');
      return false;
    }

    final fileName = image.fileName;
    final category = activeCategory;
    _flashEditorToast('Saving…');
    _pushUndoSnapshot();
    try {
      final response = await _webSocketService.createBrushMask(
        datasetPayload: _datasetPayload(),
        fileName: fileName,
        label: category.name,
        categoryId: category.id,
        strokes: [_flattenStroke(strokePoints)],
        brushRadius: _brushRadius,
      );
      if (response['type'] == 'error') {
        throw StateError(response['message'] as String? ?? 'Brush failed');
      }
      if (_isStillOnImage(fileName)) {
        _replaceCategoryAnnotations(
          _parseAnnotationsList(response['annotations']),
          category.id,
          fileName: fileName,
        );
        _syncCurrentAnnotationsToCache();
      } else {
        _dropLastUndo();
      }
      _flashEditorToast('Mask saved');
      return true;
    } catch (error) {
      _dropLastUndo();
      _flashEditorToast('Brush failed: $error');
      return false;
    }
  }

  Future<void> deleteAnnotationAt(
    Offset point,
    double width,
    double height,
  ) async {
    if (_editorAnnotationMode != EditorAnnotationMode.bbox) {
      return;
    }
    final hit = findTopmostAnnotationAt(
      _currentAnnotations,
      point,
      width,
      height,
    );
    if (hit == null) {
      _flashEditorToast('Eraser: no label under click');
      return;
    }
    await deleteAnnotation(hit);
  }

  Future<void> deleteAnnotation(LabelAnnotation annotation) async {
    final targetFileName = currentDatasetImage?.fileName;
    if (_activeDatasetDir == null || targetFileName == null) {
      return;
    }

    final targetId = annotation.id;
    if (!_strokeSessionActive) {
      _pushUndoSnapshot();
    } else if (!_strokeSessionUndoPushed) {
      _pushUndoSnapshot();
      _strokeSessionUndoPushed = true;
    }
    try {
      final response = await _webSocketService.deleteAnnotation(
        datasetPayload: _datasetPayload(),
        annotationId: targetId,
      );
      if (response['type'] == 'error') {
        _dropLastUndo();
        _flashEditorToast(response['message'] as String? ?? 'Delete failed');
        return;
      }
      if (!_isStillOnImage(targetFileName)) {
        _dropLastUndo();
        return;
      }
      if (!_currentAnnotations.any((item) => item.id == targetId)) {
        return;
      }

      _currentAnnotations =
          _currentAnnotations.where((item) => item.id != targetId).toList();
      _applyAnnotationCountFromResponse(response);
      _syncCurrentAnnotationsToCache();
      _notify();
    } catch (error) {
      _dropLastUndo();
      _flashEditorToast('Delete failed: $error');
    }
  }

  Future<void> clearCurrentImageAnnotations() async {
    if (_editorBusy) {
      return;
    }
    if (_currentAnnotations.isEmpty) {
      _flashEditorToast('Image already empty');
      return;
    }
    final image = currentDatasetImage;
    if (_activeDatasetDir == null || image == null) {
      return;
    }

    final targetFileName = image.fileName;
    _pushUndoSnapshot();
    _editorBusy = true;
    _notify();
    try {
      final response = await _webSocketService.clearImageAnnotations(
        datasetPayload: _datasetPayload(),
        fileName: targetFileName,
      );
      if (response['type'] == 'error') {
        _dropLastUndo();
        _flashEditorToast(response['message'] as String? ?? 'Clear failed');
        return;
      }
      if (!_isStillOnImage(targetFileName)) {
        _dropLastUndo();
        return;
      }

      final removed = (response['removed_count'] as num?)?.toInt() ?? 0;
      _currentAnnotations = [];
      if (removed > 0) {
        _adjustAnnotationCount(-removed);
      }
      _syncCurrentAnnotationsToCache();
      _flashEditorToast('Image cleared');
    } catch (error) {
      _dropLastUndo();
      _flashEditorToast('Clear failed: $error');
    } finally {
      _editorBusy = false;
      _notify();
    }
  }

  Future<void> undoEditor() => _stepHistory(
        from: _undoStack,
        to: _redoStack,
        emptyMessage: 'Nothing to undo',
        doneMessage: 'Undone',
        failureMessage: 'Undo failed',
      );

  Future<void> redoEditor() => _stepHistory(
        from: _redoStack,
        to: _undoStack,
        emptyMessage: 'Nothing to redo',
        doneMessage: 'Redone',
        failureMessage: 'Redo failed',
      );

  /// Restores the newest snapshot of [from], saving the current state on [to].
  Future<void> _stepHistory({
    required List<List<LabelAnnotation>> from,
    required List<List<LabelAnnotation>> to,
    required String emptyMessage,
    required String doneMessage,
    required String failureMessage,
  }) async {
    if (from.isEmpty) {
      _flashEditorToast(emptyMessage);
      return;
    }
    if (_editorBusy) {
      return;
    }

    to.add(_cloneAnnotations(_currentAnnotations));
    final snapshot = from.removeLast();
    _editorBusy = true;
    _notify();
    try {
      await _restoreAnnotationSnapshot(snapshot);
      _flashEditorToast(doneMessage);
    } catch (error) {
      from.add(snapshot);
      if (to.isNotEmpty) {
        to.removeLast();
      }
      _flashEditorToast('$failureMessage: $error');
    } finally {
      _editorBusy = false;
      _notify();
    }
  }

  // --- Loading & cache ---

  Future<void> _loadAnnotationsForFile(
    int index,
    String fileName,
    int loadGeneration,
  ) async {
    if (!_isActiveAnnotationLoad(index, loadGeneration)) {
      return;
    }
    final cached = _annotationCache[fileName];
    if (cached != null) {
      _applyLoadedAnnotations(
        fileName: fileName,
        annotations: cached,
        index: index,
        loadGeneration: loadGeneration,
      );
      return;
    }

    _annotationsLoading = true;
    _notify();
    try {
      final response = await _webSocketService.getImageAnnotations(
        _datasetPayload({'file_name': fileName}),
      );
      if (!_isActiveAnnotationLoad(index, loadGeneration) ||
          !_isStillOnImage(fileName)) {
        return;
      }
      final responseFileName = response['file_name'] as String?;
      if (response['type'] == 'image_annotations' &&
          responseFileName != null &&
          responseFileName != fileName) {
        return;
      }

      var annotations = const <LabelAnnotation>[];
      if (response['type'] == 'error') {
        _statusMessage =
            response['message'] as String? ?? 'Failed to load annotations';
      } else {
        _applyImageDimensions(index, response);
        annotations = _parseAnnotationsList(response['annotations']);
        _cacheAnnotationsForFile(fileName, annotations);
        _updateLabeledFlagForFile(
          fileName,
          annotations.isNotEmpty,
          index: index,
        );
      }
      _applyLoadedAnnotations(
        fileName: fileName,
        annotations: annotations,
        index: index,
        loadGeneration: loadGeneration,
      );
    } finally {
      if (_isActiveAnnotationLoad(index, loadGeneration)) {
        _annotationsLoading = false;
        _notify();
      }
    }
  }

  void _applyLoadedAnnotations({
    required String fileName,
    required List<LabelAnnotation> annotations,
    required int index,
    required int loadGeneration,
  }) {
    if (!_isActiveAnnotationLoad(index, loadGeneration) ||
        !_isStillOnImage(fileName)) {
      return;
    }
    _annotationsFileName = fileName;
    _currentAnnotations = _cloneAnnotations(annotations);
    _annotationsLoading = false;
    _notify();
    _scheduleAnnotationPrefetch(index);
  }

  void _applyImageDimensions(int index, Map<String, dynamic> raw) {
    final width = (raw['width'] as num?)?.toInt();
    final height = (raw['height'] as num?)?.toInt();
    if (width != null && height != null) {
      _updateImageDimensions(index, width, height);
    }
  }

  void _scheduleAnnotationPrefetch(int centerIndex) {
    _annotationPrefetchTimer?.cancel();
    _annotationPrefetchTimer = Timer(
      const Duration(milliseconds: 120),
      () => unawaited(_prefetchAnnotationWindow(centerIndex)),
    );
  }

  /// Warms the cache for the images the user is likely to open next.
  Future<void> _prefetchAnnotationWindow(int centerIndex) async {
    if (!_backendReady || _annotationPrefetchRunning) {
      return;
    }
    _annotationPrefetchRunning = true;
    try {
      final pending = <MapEntry<int, String>>[];
      for (final index in _prefetchIndicesAround(centerIndex)) {
        if (index < 0 || index >= datasetTotalCount) {
          continue;
        }
        await _ensureDatasetIndexLoaded(index);
        final fileName = datasetImageAt(index)?.fileName;
        if (fileName == null ||
            _annotationCache.containsKey(fileName) ||
            _annotationPrefetchInFlight.contains(fileName)) {
          continue;
        }
        pending.add(MapEntry(index, fileName));
      }

      for (var start = 0; start < pending.length; start += _prefetchBatchSize) {
        await _prefetchAnnotationBatch(
          pending.skip(start).take(_prefetchBatchSize).toList(),
        );
      }
    } finally {
      _annotationPrefetchRunning = false;
    }
  }

  /// Indices ahead of and behind [centerIndex] in navigation order, nearest
  /// first, favouring the direction the user is moving.
  List<int> _prefetchIndicesAround(int centerIndex) {
    final order = _usesGridExplorerOrder ? _gridExplorerOrder : null;
    final position = order == null ? centerIndex : order.indexOf(centerIndex);
    if (position < 0) {
      return const [];
    }
    final length = order?.length;
    final indices = <int>[];
    void add(int next) {
      if (length == null) {
        indices.add(next);
      } else if (next >= 0 && next < length) {
        indices.add(order![next]);
      }
    }

    for (var step = 1; step <= _prefetchAhead; step++) {
      add(position + _navigationDirection * step);
    }
    for (var step = 1; step <= _prefetchBehind; step++) {
      add(position - _navigationDirection * step);
    }
    return indices;
  }

  Future<void> _prefetchAnnotationBatch(
    List<MapEntry<int, String>> entries,
  ) async {
    if (entries.isEmpty || !_backendReady) {
      return;
    }

    final indexByFileName = {
      for (final entry in entries) entry.value: entry.key,
    };
    _annotationPrefetchInFlight.addAll(indexByFileName.keys);
    try {
      final response = await _webSocketService.getImageAnnotationsBatch(
        _datasetPayload({'file_names': indexByFileName.keys.toList()}),
      );
      if (response['type'] == 'error') {
        return;
      }
      for (final raw in response['images'] as List<dynamic>? ?? const []) {
        if (raw is! Map<String, dynamic> || raw['type'] == 'error') {
          continue;
        }
        final fileName = raw['file_name'] as String?;
        final index = indexByFileName[fileName];
        if (fileName == null || index == null) {
          continue;
        }
        _applyImageDimensions(index, raw);
        final annotations = _parseAnnotationsList(raw['annotations']);
        _cacheAnnotationsForFile(fileName, annotations);
        _updateLabeledFlagForFile(
          fileName,
          annotations.isNotEmpty,
          index: index,
        );
      }
    } finally {
      _annotationPrefetchInFlight.removeAll(indexByFileName.keys);
    }
  }

  /// LRU insert: re-adding moves [fileName] to the newest position.
  void _cacheAnnotationsForFile(
    String fileName,
    List<LabelAnnotation> annotations,
  ) {
    _annotationCache.remove(fileName);
    _annotationCache[fileName] = _cloneAnnotations(annotations);
    while (_annotationCache.length > _annotationCacheMax) {
      _annotationCache.remove(_annotationCache.keys.first);
    }
  }

  void _syncCurrentAnnotationsToCache() {
    final image = currentDatasetImage;
    if (image == null) {
      return;
    }
    _annotationsFileName = image.fileName;
    _cacheAnnotationsForFile(image.fileName, _currentAnnotations);
    _updateLabeledFlagForFile(
      image.fileName,
      _currentAnnotations.isNotEmpty,
      index: _selectedImageIndex,
    );
  }

  /// Replaces every annotation of the current image in one backend call.
  Future<void> _restoreAnnotationSnapshot(
    List<LabelAnnotation> snapshot,
  ) async {
    final image = currentDatasetImage;
    if (_activeDatasetDir == null || image == null) {
      return;
    }

    final response = await _webSocketService.restoreImageAnnotations(
      datasetPayload: _datasetPayload(),
      fileName: image.fileName,
      annotations: snapshot.map(_annotationSnapshotPayload).toList(),
    );
    if (response['type'] == 'error') {
      throw StateError(response['message'] as String? ?? 'Restore failed');
    }
    if (!_isStillOnImage(image.fileName)) {
      return;
    }

    _currentAnnotations = _parseAnnotationsList(response['annotations']);
    _applyAnnotationCountFromResponse(response);
    _syncCurrentAnnotationsToCache();
  }

  void _adjustAnnotationCount(int delta) {
    _applyAnnotationCount(_annotationCount + delta);
  }

  /// Swaps the current image's masks of [categoryId] for [incoming]. The
  /// dataset count tracks one mask per category per image.
  void _replaceCategoryAnnotations(
    List<LabelAnnotation> incoming,
    int categoryId, {
    required String fileName,
  }) {
    if (!_isStillOnImage(fileName)) {
      return;
    }
    final hadCategory =
        _currentAnnotations.any((item) => item.categoryId == categoryId);
    final hasCategory = incoming.isNotEmpty;
    if (hadCategory != hasCategory) {
      _adjustAnnotationCount(hasCategory ? 1 : -1);
    }
    _annotationsFileName = fileName;
    _currentAnnotations = [
      ..._currentAnnotations.where((item) => item.categoryId != categoryId),
      ...incoming,
    ];
  }

  void _pushUndoSnapshot() {
    _undoStack.add(_cloneAnnotations(_currentAnnotations));
    if (_undoStack.length > _undoMax) {
      _undoStack.removeAt(0);
    }
    _redoStack.clear();
  }

  /// Discards the snapshot pushed for an edit that failed or went stale.
  void _dropLastUndo() {
    if (_undoStack.isNotEmpty) {
      _undoStack.removeLast();
    }
  }
}

List<LabelAnnotation> _parseAnnotationsList(Object? raw) =>
    (raw as List<dynamic>? ?? const [])
        .map((item) => LabelAnnotation.fromJson(item as Map<String, dynamic>))
        .toList();

List<LabelAnnotation> _cloneAnnotations(List<LabelAnnotation> source) =>
    source
        .map(
          (item) => LabelAnnotation(
            id: item.id,
            categoryId: item.categoryId,
            label: item.label,
            bboxNorm: List<double>.from(item.bboxNorm),
            polygonNorm: List<double>.from(item.polygonNorm),
            polygonParts:
                item.polygonParts.map((part) => List<double>.from(part)).toList(),
          ),
        )
        .toList();

List<double> _flattenStroke(List<Offset> points) =>
    points.expand((point) => [point.dx, point.dy]).toList();

Map<String, dynamic> _annotationSnapshotPayload(LabelAnnotation item) => {
      'id': item.id,
      'category_id': item.categoryId,
      'label': item.label,
      'bbox_norm': item.bboxNorm,
      if (item.polygonParts.isNotEmpty)
        'polygon_parts':
            item.polygonParts.map((part) => List<double>.from(part)).toList(),
      if (item.polygonParts.isEmpty && item.polygonNorm.isNotEmpty)
        'polygon_norm': List<double>.from(item.polygonNorm),
    };
