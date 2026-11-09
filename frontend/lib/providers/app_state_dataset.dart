part of 'app_state_provider.dart';

/// Editor dataset: paging, grid explorer order, image deletion.
extension AppStateDataset on AppStateProvider {
  int get datasetTotalCount =>
      _datasetTotalCount > 0 ? _datasetTotalCount : _datasetImageSlots.length;

  DatasetImage? get currentDatasetImage => datasetImageAt(_selectedImageIndex);

  DatasetImage? datasetImageAt(int index) {
    if (index < 0 || index >= _datasetImageSlots.length) {
      return null;
    }
    return _datasetImageSlots[index];
  }

  int get labeledDatasetImageCount => _labeledImageCount;
  GridExplorerSort get gridExplorerSort => _gridExplorerSort;
  List<int> get gridExplorerOrder => List<int>.unmodifiable(_gridExplorerOrder);
  double get gridExplorerScrollOffset => _gridExplorerScrollOffset;

  /// True when prev/next follow the grid explorer sort instead of index order.
  bool get _usesGridExplorerOrder =>
      _gridExplorerSort != GridExplorerSort.natural &&
      _gridExplorerOrder.length == datasetTotalCount;

  /// 1-based position of the selected image in prev/next order.
  int get editorNavigationPosition {
    if (datasetTotalCount <= 0) {
      return 0;
    }
    final position = _usesGridExplorerOrder
        ? _gridExplorerOrder.indexOf(_selectedImageIndex)
        : -1;
    return position < 0 ? _selectedImageIndex + 1 : position + 1;
  }

  void setGridExplorerSort(GridExplorerSort sort, [List<int>? displayOrder]) {
    _gridExplorerSort = sort;
    if (displayOrder != null) {
      _gridExplorerOrder = List<int>.from(displayOrder);
    } else if (sort == GridExplorerSort.natural) {
      _gridExplorerOrder = [];
    }
    _notify();
  }

  void setGridExplorerScrollOffset(double offset) {
    final next = offset < 0 ? 0.0 : offset;
    if (_gridExplorerScrollOffset == next) {
      return;
    }
    _gridExplorerScrollOffset = next;
    _notify();
  }

  void requestDatasetPageForIndex(int index, {bool prioritize = false}) {
    if (index < 0 || index >= _datasetTotalCount) {
      return;
    }
    requestDatasetPage(_pageStartForIndex(index), prioritize: prioritize);
  }

  void requestDatasetPage(int pageStart, {bool prioritize = false}) {
    if (pageStart < 0 ||
        pageStart >= _datasetTotalCount ||
        _isDatasetPageLoaded(pageStart) ||
        _pageLoadFutures.containsKey(pageStart)) {
      return;
    }
    if (!_gridPageQueueSet.add(pageStart)) {
      if (!prioritize) {
        return;
      }
      _gridPageQueue.remove(pageStart);
    }
    if (prioritize) {
      _gridPageQueue.insert(0, pageStart);
    } else {
      _gridPageQueue.add(pageStart);
    }
    unawaited(_drainGridPageQueue());
  }

  Future<void> _drainGridPageQueue() async {
    if (_drainingGridPages || !_backendReady) {
      return;
    }
    _drainingGridPages = true;
    final payload = _datasetPayload();
    try {
      while (_gridPageQueue.isNotEmpty) {
        final pageStart = _gridPageQueue.removeAt(0);
        _gridPageQueueSet.remove(pageStart);
        await _loadDatasetPage(payload, pageStart);
      }
    } finally {
      _drainingGridPages = false;
      if (_gridPageQueue.isNotEmpty) {
        unawaited(_drainGridPageQueue());
      }
    }
  }

  Future<void> prefetchAllDatasetPages() async {
    if (_datasetTotalCount <= 0 || !_backendReady) {
      return;
    }
    final payload = _datasetPayload();
    for (var offset = 0;
        offset < _datasetTotalCount;
        offset += AppConstants.datasetPageSize) {
      await _loadDatasetPage(payload, offset, notify: false);
    }
    _notify();
  }

  String? get _activeDatasetDir =>
      _activeProject?.exportDir ?? _editorFolder ?? _outputDir;

  /// Non-empty export folder for the open project or folder, if any.
  String? get _activeExportDir {
    final folder =
        _activeProject != null ? _activeProject!.exportDir : _editorFolder ?? _outputDir;
    return folder != null && folder.isNotEmpty ? folder : null;
  }

  void _applyAnnotationCount(int count) {
    _annotationCount = count < 0 ? 0 : count;
    if (_annotationCount == 0) {
      _hasExportedLabels = false;
      _existingExportFormats = [];
    }
  }

  void _applyAnnotationCountFromResponse(Map<String, dynamic> response) {
    final count = response['annotation_count'];
    if (count is num) {
      _applyAnnotationCount(count.toInt());
    }
  }

  Map<String, dynamic> _datasetPayload([Map<String, dynamic>? extras]) {
    final dir = _activeDatasetDir;
    return {
      if (_activeProject != null)
        ..._activeProject!.toPayload()
      else if (dir != null)
        'output_dir': dir,
      ...?extras,
    };
  }

  Future<bool> deleteCurrentImage() => deleteDatasetImageAt(_selectedImageIndex);

  /// Deletes optimistically and rolls the editor back if the backend refuses.
  Future<bool> deleteDatasetImageAt(
    int datasetIndex, {
    bool allowWhileLoading = false,
  }) async {
    if (_imageDeleteInFlight || _samProcessing) {
      return false;
    }
    if (!allowWhileLoading && _annotationsLoading) {
      return false;
    }
    if (datasetIndex < 0 || datasetIndex >= datasetTotalCount) {
      return false;
    }
    if (_datasetImageSlots[datasetIndex] == null) {
      await _ensureDatasetIndexLoaded(datasetIndex);
    }
    final image = _datasetImageSlots[datasetIndex];
    if (image == null) {
      return false;
    }

    final fileName = image.fileName;
    final wasCurrent = datasetIndex == _selectedImageIndex;
    final rollback = _captureDatasetRollback();

    _imageDeleteInFlight = true;
    _applyLocalImageDelete(
      deletedIndex: datasetIndex,
      wasCurrent: wasCurrent,
      fileName: fileName,
    );
    _notify();

    try {
      final response = await _webSocketService.deleteDatasetImage(
        datasetPayload: _datasetPayload(),
        fileName: fileName,
      );
      if (response['type'] == 'error') {
        rollback();
        _flashEditorToast(response['message'] as String? ?? 'Delete failed');
        return false;
      }

      _datasetTotalCount =
          (response['total_images'] as num?)?.toInt() ?? _datasetTotalCount;
      _labeledImageCount =
          (response['labeled_count'] as num?)?.toInt() ?? _labeledImageCount;
      _applyAnnotationCountFromResponse(response);

      if (_datasetTotalCount <= 0) {
        _flashEditorToast('Image deleted · dataset is empty');
      } else {
        _flashEditorToast('Image deleted');
        if (wasCurrent) {
          unawaited(_fetchAnnotationsForSelection(
            _selectedImageIndex,
            _annotationLoadGeneration,
          ));
        }
      }
      return true;
    } catch (error) {
      rollback();
      _flashEditorToast('Delete failed: $error');
      return false;
    } finally {
      _imageDeleteInFlight = false;
      _notify();
    }
  }

  /// Snapshot of everything [_applyLocalImageDelete] touches.
  VoidCallback _captureDatasetRollback() {
    final slots = List<DatasetImage?>.from(_datasetImageSlots);
    final total = _datasetTotalCount;
    final selected = _selectedImageIndex;
    final labeled = _labeledImageCount;
    final gridOrder = List<int>.from(_gridExplorerOrder);
    final editorReady = _editorReady;
    final annotations = _cloneAnnotations(_currentAnnotations);
    final annotationsFileName = _annotationsFileName;
    final annotationsLoading = _annotationsLoading;
    final undo = _undoStack.map(_cloneAnnotations).toList();
    final redo = _redoStack.map(_cloneAnnotations).toList();
    return () {
      _datasetImageSlots = slots;
      _datasetTotalCount = total;
      _selectedImageIndex = selected;
      _labeledImageCount = labeled;
      _gridExplorerOrder = gridOrder;
      _editorReady = editorReady;
      _currentAnnotations = annotations;
      _annotationsFileName = annotationsFileName;
      _annotationsLoading = annotationsLoading;
      _undoStack
        ..clear()
        ..addAll(undo);
      _redoStack
        ..clear()
        ..addAll(redo);
    };
  }

  void _applyLocalImageDelete({
    required int deletedIndex,
    required bool wasCurrent,
    required String fileName,
  }) {
    _annotationCache.remove(fileName);
    if (deletedIndex >= 0 && deletedIndex < _datasetImageSlots.length) {
      final removed = _datasetImageSlots[deletedIndex];
      if (removed?.labeled == true && _labeledImageCount > 0) {
        _labeledImageCount--;
      }
      _datasetImageSlots = List<DatasetImage?>.from(_datasetImageSlots)
        ..removeAt(deletedIndex);
    }
    _datasetTotalCount = _datasetTotalCount > 0 ? _datasetTotalCount - 1 : 0;

    if (_gridExplorerOrder.isNotEmpty) {
      _gridExplorerOrder = [
        for (final index in _gridExplorerOrder)
          if (index != deletedIndex) index > deletedIndex ? index - 1 : index,
      ];
    }

    if (_datasetTotalCount <= 0) {
      _selectedImageIndex = 0;
      _editorReady = false;
      _clearSelectedAnnotations(loading: false);
    } else if (wasCurrent) {
      _selectedImageIndex = deletedIndex.clamp(0, _datasetTotalCount - 1);
      _clearSelectedAnnotations(loading: true);
      _annotationLoadGeneration++;
    } else if (deletedIndex < _selectedImageIndex) {
      _selectedImageIndex -= 1;
    }
  }

  void _clearSelectedAnnotations({required bool loading}) {
    _currentAnnotations = [];
    _annotationsFileName = null;
    _annotationsLoading = loading;
    _undoStack.clear();
    _redoStack.clear();
  }

  Future<void> _loadEditorDataset(
    Map<String, dynamic> payload, {
    String? initialFileName,
  }) async {
    if (!_backendReady) {
      return;
    }

    _editorDatasetLoading = true;
    _annotationCache.clear();
    _pageLoadFutures.clear();
    _gridPageQueue.clear();
    _gridPageQueueSet.clear();
    _drainingGridPages = false;
    _labeledImageCount = 0;
    _datasetTotalCount = 0;
    _gridExplorerSort = GridExplorerSort.natural;
    _gridExplorerOrder = [];
    _gridExplorerScrollOffset = 0;
    _annotationLoadGeneration++;
    _notify();

    try {
      final trimmedInitial = initialFileName?.trim() ?? '';
      final response = await _webSocketService.loadDataset(
        {
          ...payload,
          if (trimmedInitial.isNotEmpty) 'initial_file_name': trimmedInitial,
        },
        offset: 0,
        limit: AppConstants.datasetPageSize,
      );
      if (response['type'] == 'error') {
        final message =
            response['message'] as String? ?? 'Failed to load dataset';
        _failEditorLoad(message == 'Backend request timed out'
            ? 'Dataset saved, but loading the editor timed out. Try opening the project again.'
            : message);
        return;
      }

      final batch = _parseDatasetImages(response['images']);
      _datasetTotalCount =
          (response['total_images'] as num?)?.toInt() ?? batch.length;
      _labeledImageCount = (response['labeled_count'] as num?)?.toInt() ?? 0;
      _datasetImageSlots =
          List<DatasetImage?>.filled(_datasetTotalCount, null, growable: true);
      _applyDatasetPage(0, batch);

      _editorCategories = _parseCategories(response['categories']);
      _activeCategoryIndex = 0;
      _editorReady = _datasetTotalCount > 0;
      _applyAnnotationMode(response['annotation_mode'] as String?);
      // Keep format checkboxes off unless the user toggles them explicitly.
      _exportFormats = const [];
      _applyExistingExportFormats(
        _stringList(response['existing_export_formats']),
      );
      _applyAnnotationCount(
        (response['annotation_count'] as num?)?.toInt() ??
            (response['has_labels'] == true ? 1 : 0),
      );
      _hasExportedLabels = response['has_exports'] == true;
      _interactionTool =
          _editorAnnotationMode == EditorAnnotationMode.segmentation
              ? EditorInteractionTool.sam
              : EditorInteractionTool.drawBox;

      if (_editorReady) {
        _currentAnnotations = [];
        _annotationsFileName = null;
        final initialIndex = (response['initial_index'] as num?)?.toInt();
        final targetIndex = initialIndex != null &&
                initialIndex >= 0 &&
                initialIndex < _datasetTotalCount
            ? initialIndex
            : 0;
        await selectDatasetImage(targetIndex, waitForLoad: true);
      }

      if (response['migrated_annotations'] == true) {
        _flashEditorToast('Moved annotations.json to private project storage');
      } else {
        _statusMessage = null;
      }
    } catch (error) {
      _failEditorLoad('Editor load failed: $error');
    } finally {
      _editorDatasetLoading = false;
      _notify();
    }
  }

  void _failEditorLoad(String message) {
    _editorReady = false;
    _datasetImageSlots = [];
    _datasetTotalCount = 0;
    _statusMessage = message;
  }

  int _pageStartForIndex(int index) =>
      (index ~/ AppConstants.datasetPageSize) * AppConstants.datasetPageSize;

  void _applyDatasetPage(int offset, List<DatasetImage> batch) {
    for (var index = 0; index < batch.length; index++) {
      final slot = offset + index;
      if (slot >= 0 && slot < _datasetImageSlots.length) {
        _datasetImageSlots[slot] = batch[index];
      }
    }
  }

  bool _isDatasetPageLoaded(int offset) {
    if (offset < 0 || offset >= _datasetImageSlots.length) {
      return false;
    }
    final end = (offset + AppConstants.datasetPageSize)
        .clamp(0, _datasetImageSlots.length);
    for (var index = offset; index < end; index++) {
      if (_datasetImageSlots[index] == null) {
        return false;
      }
    }
    return true;
  }

  /// Loads one page, sharing the request with any caller already waiting on it.
  Future<void> _loadDatasetPage(
    Map<String, dynamic> payload,
    int offset, {
    bool notify = true,
  }) async {
    if (offset < 0 ||
        offset >= _datasetTotalCount ||
        _isDatasetPageLoaded(offset)) {
      return;
    }

    final inFlight = _pageLoadFutures[offset];
    if (inFlight != null) {
      await inFlight;
      return;
    }

    final future = _fetchDatasetPage(payload, offset);
    _pageLoadFutures[offset] = future;
    try {
      await future;
      if (notify) {
        _notify();
      }
    } finally {
      if (identical(_pageLoadFutures[offset], future)) {
        _pageLoadFutures.remove(offset);
      }
    }
  }

  Future<void> _fetchDatasetPage(
    Map<String, dynamic> payload,
    int offset,
  ) async {
    final response = await _webSocketService.loadDataset(
      payload,
      offset: offset,
      limit: AppConstants.datasetPageSize,
    );
    if (response['type'] == 'dataset_loaded') {
      _applyDatasetPage(offset, _parseDatasetImages(response['images']));
    }
  }

  Future<void> _ensureDatasetIndexLoaded(int index) async {
    if (index < 0 || index >= _datasetTotalCount) {
      return;
    }
    if (datasetImageAt(index) != null) {
      return;
    }
    await _loadDatasetPage(_datasetPayload(), _pageStartForIndex(index));
  }

  /// [index] is where [fileName] usually sits; checking it first avoids a
  /// full scan of large datasets.
  void _updateLabeledFlagForFile(
    String fileName,
    bool labeled, {
    int? index,
  }) {
    var slot = index ?? -1;
    if (datasetImageAt(slot)?.fileName != fileName) {
      slot = _datasetImageSlots.indexWhere(
        (image) => image?.fileName == fileName,
      );
    }
    final image = datasetImageAt(slot);
    if (image == null || image.labeled == labeled) {
      return;
    }
    _datasetImageSlots[slot] = image.copyWith(labeled: labeled);
    _labeledImageCount = labeled
        ? _labeledImageCount + 1
        : (_labeledImageCount - 1).clamp(0, datasetTotalCount);
  }

  void _updateImageDimensions(int index, int width, int height) {
    final image = datasetImageAt(index);
    if (image == null || (image.width == width && image.height == height)) {
      return;
    }
    _datasetImageSlots[index] = image.copyWith(width: width, height: height);
  }
}

List<DatasetImage> _parseDatasetImages(Object? raw) => [
      for (final item in raw as List<dynamic>? ?? const [])
        DatasetImage.fromJson(item as Map<String, dynamic>),
    ];

List<EditorCategory> _parseCategories(Object? raw) => [
      for (final item in raw as List<dynamic>? ?? const [])
        EditorCategory.fromJson(item as Map<String, dynamic>),
    ];
