part of 'app_state_provider.dart';

const _defaultCategory = EditorCategory(id: 1, name: 'object');

/// Editor UI state: tools, categories, image selection, toasts.
extension AppStateEditor on AppStateProvider {
  int get selectedImageIndex => _selectedImageIndex;

  /// Annotations for the selected image, hidden while they are still loading
  /// or belong to the previous image.
  List<LabelAnnotation> get visibleAnnotations {
    final image = currentDatasetImage;
    if (image == null ||
        _annotationsLoading ||
        _annotationsFileName != image.fileName) {
      return const [];
    }
    return _currentAnnotations;
  }

  List<EditorCategory> get editorCategories => _editorCategories;
  bool get editorPanopticMode => _activeProject?.pipelineMode == 'panoptic';
  Map<int, Color> get editorCategoryColors => {
        for (final category in _editorCategories) category.id: category.color,
      };
  List<EditorCategory> get editorThingCategories =>
      _editorCategories.where((category) => category.isThing).toList();
  List<EditorCategory> get editorStuffCategories =>
      _editorCategories.where((category) => !category.isThing).toList();
  int get activeCategoryIndex => _activeCategoryIndex;
  EditorCategory get activeCategory => _editorCategories.isEmpty
      ? _defaultCategory
      : _editorCategories[
          _activeCategoryIndex.clamp(0, _editorCategories.length - 1)];
  bool get editorReady => _editorReady;
  EditorAnnotationMode get editorAnnotationMode => _editorAnnotationMode;
  EditorInteractionTool get interactionTool => _interactionTool;
  int get brushRadius => _brushRadius;
  bool get samProcessing => _samProcessing;
  Offset? get pendingSamPoint => _pendingSamPoint;
  bool get editorBusy => _editorBusy;
  bool get annotationsLoading => _annotationsLoading;
  bool get editorDatasetLoading => _editorDatasetLoading;

  bool get _segmentationMode =>
      _editorAnnotationMode == EditorAnnotationMode.segmentation;

  // --- Tools ---

  void selectSamTool() => _selectTool(EditorInteractionTool.sam);
  void selectBrushTool() => _selectTool(EditorInteractionTool.brush);
  void selectDrawBoxTool() => _selectTool(EditorInteractionTool.drawBox);
  void selectEraserTool() => _selectTool(EditorInteractionTool.eraser);

  void _selectTool(EditorInteractionTool tool) {
    if (_interactionTool == tool) {
      return;
    }
    _interactionTool = tool;
    _notify();
  }

  void cycleToolWithKeyE() {
    if (_segmentationMode) {
      _interactionTool = switch (_interactionTool) {
        EditorInteractionTool.sam => EditorInteractionTool.brush,
        EditorInteractionTool.brush => EditorInteractionTool.eraser,
        _ => EditorInteractionTool.sam,
      };
    } else {
      _interactionTool = _interactionTool == EditorInteractionTool.eraser
          ? EditorInteractionTool.drawBox
          : EditorInteractionTool.eraser;
    }
    _notify();
  }

  /// Updates the cursor preview while dragging, without rebuilding listeners.
  void previewBrushRadius(int value) {
    brushRadiusLive.value = value.clamp(1, 80);
  }

  void setBrushRadius(int value) {
    final next = value.clamp(1, 80);
    if (_brushRadius == next && brushRadiusLive.value == next) {
      return;
    }
    _brushRadius = next;
    brushRadiusLive.value = next;
    _notify();
  }

  void _applyAnnotationMode(String? mode) {
    _editorAnnotationMode = mode == 'segmentation'
        ? EditorAnnotationMode.segmentation
        : EditorAnnotationMode.bbox;
  }

  // --- Categories ---

  void selectCategoryByHotkey(int hotkey) => selectCategoryIndex(hotkey - 1);

  void selectCategoryIndex(int index) {
    if (index < 0 || index >= _editorCategories.length) {
      return;
    }
    _activeCategoryIndex = index;
    if (_segmentationMode &&
        _interactionTool == EditorInteractionTool.drawBox) {
      _interactionTool = EditorInteractionTool.sam;
    }
    _notify();
  }

  Future<void> addEditorCategory(String name, {required bool isThing}) async {
    final trimmed = name.trim();
    if (!_canEditCategories() || !_validCategoryName(trimmed)) {
      return;
    }

    final response = await _categoryRequest(
      'Could not add class',
      () => _webSocketService.addCategory(
        datasetPayload: _datasetPayload(),
        name: trimmed,
        categoryKind: editorPanopticMode ? (isThing ? 'thing' : 'stuff') : null,
      ),
    );
    if (response == null) {
      return;
    }
    _applyEditorCategoriesFromResponse(response['categories']);
    final addedId = (response['category'] as Map<String, dynamic>?)?['id'];
    if (addedId == null) {
      _activeCategoryIndex = _editorCategories.length - 1;
    } else {
      _selectCategoryById((addedId as num).toInt());
    }
    _flashEditorToast('Class added: $trimmed');
  }

  Future<void> renameEditorCategory(int categoryId, String name) async {
    final trimmed = name.trim();
    if (!_canEditCategories() ||
        !_validCategoryName(trimmed, exceptId: categoryId)) {
      return;
    }

    final response = await _categoryRequest(
      'Could not rename class',
      () => _webSocketService.renameCategory(
        datasetPayload: _datasetPayload(),
        categoryId: categoryId,
        name: trimmed,
      ),
    );
    if (response == null) {
      return;
    }
    _applyEditorCategoriesFromResponse(response['categories']);
    final renamedId = (response['category'] as Map<String, dynamic>?)?['id'];
    if (renamedId != null) {
      _selectCategoryById((renamedId as num).toInt());
    }
    _flashEditorToast('Class renamed to $trimmed');
  }

  Future<void> setEditorCategoryColor(int categoryId, Color color) async {
    if (!_canEditCategories()) {
      return;
    }
    final current = _editorCategories
        .where((category) => category.id == categoryId)
        .firstOrNull;
    if (current == null) {
      return;
    }

    final colorHex = CategoryColors.toHex(color);
    if (CategoryColors.normalizeHex(current.colorHex) == colorHex ||
        CategoryColors.colorsEqual(current.color, color)) {
      return;
    }
    final taken = _editorCategories.any(
      (category) =>
          category.id != categoryId &&
          CategoryColors.colorsEqual(category.color, color),
    );
    if (taken) {
      _flashEditorToast('That color is already used by another class');
      return;
    }

    final response = await _categoryRequest(
      'Could not update class color',
      () => _webSocketService.setCategoryColor(
        datasetPayload: _datasetPayload(),
        categoryId: categoryId,
        colorHex: colorHex,
      ),
    );
    if (response == null) {
      return;
    }
    _applyEditorCategoriesFromResponse(response['categories']);
    _selectCategoryById(categoryId);
    _notify();
  }

  Future<void> deleteEditorCategory(int categoryId) async {
    if (!_canEditCategories()) {
      return;
    }

    final response = await _categoryRequest(
      'Could not delete class',
      () => _webSocketService.deleteCategory(
        datasetPayload: _datasetPayload(),
        categoryId: categoryId,
      ),
    );
    if (response == null) {
      return;
    }
    _applyEditorCategoriesFromResponse(response['categories']);
    _applyAnnotationCountFromResponse(response);
    final labeledCount = response['labeled_count'];
    if (labeledCount is num) {
      _labeledImageCount = labeledCount.toInt();
    }

    // Annotations of the deleted class are gone on disk; refetch.
    _annotationCache.clear();
    _undoStack.clear();
    _redoStack.clear();
    if (!_editorReady || currentDatasetImage == null) {
      _currentAnnotations = [];
    }
    try {
      await _reloadSelectedImageAnnotations();
      _flashEditorToast('Class deleted');
    } catch (error) {
      _flashEditorToast('Could not delete class: $error');
    }
  }

  bool _canEditCategories() {
    if (_activeDatasetDir != null) {
      return true;
    }
    _flashEditorToast('Open a project or folder first');
    return false;
  }

  bool _validCategoryName(String name, {int? exceptId}) {
    if (name.isEmpty) {
      _flashEditorToast('Enter a class name');
      return false;
    }
    final normalized = normalizeClassName(name);
    final duplicate = _editorCategories.any(
      (category) =>
          category.id != exceptId &&
          normalizeClassName(category.name) == normalized,
    );
    if (duplicate) {
      _flashEditorToast('Class already exists: $name');
      return false;
    }
    return true;
  }

  /// Runs a category command; on failure shows a toast and returns null.
  Future<Map<String, dynamic>?> _categoryRequest(
    String failureMessage,
    Future<Map<String, dynamic>> Function() send,
  ) async {
    try {
      final response = await send();
      if (response['type'] == 'error') {
        _flashEditorToast(response['message'] as String? ?? failureMessage);
        return null;
      }
      return response;
    } catch (error) {
      _flashEditorToast('$failureMessage: $error');
      return null;
    }
  }

  void _selectCategoryById(int categoryId) {
    final index =
        _editorCategories.indexWhere((category) => category.id == categoryId);
    if (index >= 0) {
      _activeCategoryIndex = index;
    }
  }

  void _applyEditorCategoriesFromResponse(Object? raw) {
    _editorCategories = _parseCategories(raw);
    _activeCategoryIndex = _editorCategories.isEmpty
        ? 0
        : _activeCategoryIndex.clamp(0, _editorCategories.length - 1);
  }

  Future<void> _refreshEditorCategories() async {
    if (!_backendReady || _activeDatasetDir == null) {
      return;
    }
    try {
      final response = await _webSocketService.loadDataset(
        _datasetPayload(),
        offset: 0,
        limit: 1,
      );
      if (response['type'] == 'error') {
        return;
      }
      _applyEditorCategoriesFromResponse(response['categories']);
      _applyAnnotationCount(
        (response['annotation_count'] as num?)?.toInt() ?? _annotationCount,
      );
      final labeledCount = response['labeled_count'];
      if (labeledCount is num) {
        _labeledImageCount = labeledCount.toInt();
      }
      _notify();
      await _reloadSelectedImageAnnotations();
    } catch (_) {
      // Keep current editor state if a background refresh fails.
    }
  }

  // --- Image selection ---

  Future<void> navigateEditor(int delta) {
    _navigationDirection = delta >= 0 ? 1 : -1;
    final total = datasetTotalCount;
    if (total <= 0) {
      return Future.value();
    }
    final order = _usesGridExplorerOrder ? _gridExplorerOrder : null;
    final position = order?.indexOf(_selectedImageIndex) ?? -1;
    if (order == null || position < 0) {
      return selectDatasetImage((_selectedImageIndex + delta) % total);
    }
    return selectDatasetImage(order[(position + delta) % order.length]);
  }

  Future<void> selectDatasetImage(
    int index, {
    bool waitForLoad = false,
  }) async {
    if (index < 0 || index >= datasetTotalCount) {
      return;
    }
    if (index == _selectedImageIndex &&
        !_annotationsLoading &&
        _annotationsFileName == currentDatasetImage?.fileName) {
      return;
    }

    final loadGeneration = ++_annotationLoadGeneration;
    _selectedImageIndex = index;
    _undoStack.clear();
    _redoStack.clear();

    final fileName = datasetImageAt(index)?.fileName;
    final cached = fileName == null ? null : _annotationCache[fileName];
    if (cached != null) {
      _annotationsFileName = fileName;
      _currentAnnotations = _cloneAnnotations(cached);
      _annotationsLoading = false;
    } else {
      _currentAnnotations = [];
      _annotationsFileName = null;
      _annotationsLoading = true;
    }
    _notify();

    if (waitForLoad) {
      await _fetchAnnotationsForSelection(index, loadGeneration);
    } else {
      _queueAnnotationFetch(index, loadGeneration);
    }
    _scheduleAnnotationPrefetch(index);
  }

  /// Only the latest selection is fetched; rapid navigation skips the rest.
  void _queueAnnotationFetch(int index, int loadGeneration) {
    _queuedAnnotationFetchIndex = index;
    _queuedAnnotationFetchGeneration = loadGeneration;
    unawaited(_drainAnnotationFetchQueue());
  }

  Future<void> _drainAnnotationFetchQueue() async {
    if (_annotationFetchDraining) {
      return;
    }
    _annotationFetchDraining = true;
    try {
      while (_queuedAnnotationFetchIndex != null) {
        final index = _queuedAnnotationFetchIndex!;
        final generation = _queuedAnnotationFetchGeneration!;
        _queuedAnnotationFetchIndex = null;
        _queuedAnnotationFetchGeneration = null;
        await _fetchAnnotationsForSelection(index, generation);
      }
    } finally {
      _annotationFetchDraining = false;
    }
  }

  Future<void> _fetchAnnotationsForSelection(
    int index,
    int loadGeneration,
  ) async {
    if (!_isActiveAnnotationLoad(index, loadGeneration)) {
      return;
    }
    await _ensureDatasetIndexLoaded(index);
    if (!_isActiveAnnotationLoad(index, loadGeneration)) {
      return;
    }
    final image = datasetImageAt(index);
    if (image == null) {
      _annotationsLoading = false;
      _notify();
      return;
    }
    await _loadAnnotationsForFile(index, image.fileName, loadGeneration);
  }

  Future<void> _reloadSelectedImageAnnotations() async {
    final image = currentDatasetImage;
    if (!_editorReady || image == null) {
      return;
    }
    await _loadAnnotationsForFile(
      _selectedImageIndex,
      image.fileName,
      ++_annotationLoadGeneration,
    );
  }

  bool _isActiveAnnotationLoad(int index, int loadGeneration) {
    return loadGeneration == _annotationLoadGeneration &&
        _selectedImageIndex == index;
  }

  bool _isStillOnImage(String fileName) =>
      currentDatasetImage?.fileName == fileName;

  Future<void> _preloadSamModel() async {
    if (!_backendReady) {
      return;
    }
    try {
      await _webSocketService.preloadSam(_editorEngineConfigJson);
    } catch (_) {
      // SAM will load on first click if preload fails.
    }
  }

  /// Shows [message] in the editor for a few seconds; notifies listeners.
  void _flashEditorToast(String message) {
    _editorToastTimer?.cancel();
    _editorToastMessage = message;
    _editorToastTimer = Timer(_editorToastDuration, () {
      if (_editorToastMessage == message) {
        _editorToastMessage = null;
        _notify();
      }
    });
    _notify();
  }
}
