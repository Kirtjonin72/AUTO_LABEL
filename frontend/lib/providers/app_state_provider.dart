// Global application state (Provider).
//
// Owns projects, active tab, AI engine config, prompts, web download, model
// installation, editor (annotations, SAM, brush), and Python backend WebSocket I/O.
//
// See `docs/CODEBASE.md` for a full responsibility map.

import 'dart:async';
import 'dart:collection';
import 'dart:io';
import 'dart:ui';

import 'package:autolabel/core/prompt_text.dart';
import 'package:autolabel/core/category_colors.dart';
import 'package:autolabel/core/constants.dart';
import 'package:autolabel/core/project_paths.dart';
import 'package:autolabel/models/autolabel_project.dart';
import 'package:autolabel/models/agent_progress.dart';
import 'package:autolabel/models/dataset_image_source.dart';
import 'package:autolabel/models/app_workspace.dart';
import 'package:autolabel/models/dataset_catalog.dart';
import 'package:autolabel/models/dataset_image.dart';
import 'package:autolabel/models/grid_explorer_sort.dart';
import 'package:autolabel/models/editor_category.dart';
import 'package:autolabel/models/engine_config.dart';
import 'package:autolabel/models/label_annotation.dart';
import 'package:autolabel/models/model_install_status.dart';
import 'package:autolabel/models/retrieval_source.dart';
import 'package:autolabel/services/backend_process_manager.dart';
import 'package:autolabel/services/runtime_bootstrap_service.dart';
import 'package:autolabel/services/websocket_service.dart';
import 'package:autolabel/utils/annotation_hit_test.dart';
import 'package:autolabel/ui/widgets/project_cover_image.dart';
import 'package:flutter/foundation.dart';

class AppStateProvider extends ChangeNotifier {
  AppStateProvider({
    BackendProcessManager? processManager,
    BackendWebSocketService? webSocketService,
    RuntimeBootstrapService? runtimeBootstrap,
  })  : _processManager = processManager ?? BackendProcessManager(),
        _webSocketService = webSocketService ?? BackendWebSocketService(),
        _runtimeBootstrap = runtimeBootstrap ?? RuntimeBootstrapService() {
    _bootstrapController = AppBootstrapController(
      processManager: _processManager,
      webSocketService: _webSocketService,
      runtimeBootstrap: _runtimeBootstrap,
    );
  }

  static const _undoMax = 50;
  static const _annotationCacheMax = 128;
  static const _prefetchAhead = 10;
  static const _prefetchBehind = 2;
  static const _prefetchBatchSize = 8;
  static const _editorToastDuration = Duration(milliseconds: 3500);

  final BackendProcessManager _processManager;
  final BackendWebSocketService _webSocketService;
  final RuntimeBootstrapService _runtimeBootstrap;
  late final AppBootstrapController _bootstrapController;

  bool _initializing = true;
  bool _bootstrapIsFirstTimeSetup = false;
  bool _backendReady = false;
  bool _isRunningAgent = false;
  bool _agentStopPending = false;
  String? _statusMessage;
  String? _editorToastMessage;
  Timer? _editorToastTimer;
  double? _bootstrapProgress;
  AgentProgress _progress = const AgentProgress(
    phase: AgentPhase.idle,
    current: 0,
    target: 0,
  );

  EngineConfig _engineConfig = const EngineConfig(
    detectionModel: 'florence-2-base',
    segmentationModel: 'sam2-small',
  );

  AppWorkspace _workspace = AppWorkspace.projects;
  String _prompt = '';
  String _thingsPrompt = '';
  String _stuffPrompt = '';
  int _totalImages = 10;
  bool _labelFolderAllImages = true;
  int _labelFolderMaxImages = 50;
  String _pipelineMode = 'instance';
  List<String> _exportFormats = const [];
  String? _outputDir;
  bool _labelImagesEnabled = false;
  DatasetImageSource _datasetImageSource = DatasetImageSource.web;
  String? _inputFolder;
  List<RetrievalSourceOption> _retrievalSources = [];
  final Set<String> _selectedRetrievalSourceIds = {};
  String? _retrievalSourcesMessage;
  String _miningContactEmail = '';
  bool _miningContactConfigured = false;
  bool _miningTurboEnabled = false;
  final Map<String, ModelInstallStatus> _modelInstallStatus = {};
  final Set<String> _modelDownloadsInFlight = {};
  String? _modelsCheckpointsDir;
  String? _modelsHfCacheDir;
  int _modelsInstalledCount = 0;
  int _modelsTotalSizeBytes = 0;

  String? _editorFolder;
  AutolabelProject? _activeProject;
  List<AutolabelProject> _projects = [];
  bool _projectsLoading = false;
  List<DatasetImage?> _datasetImageSlots = [];
  int _datasetTotalCount = 0;
  int _selectedImageIndex = 0;
  GridExplorerSort _gridExplorerSort = GridExplorerSort.natural;
  List<int> _gridExplorerOrder = [];
  double _gridExplorerScrollOffset = 0;
  List<LabelAnnotation> _currentAnnotations = [];
  String? _annotationsFileName;
  List<EditorCategory> _editorCategories = const [
    EditorCategory(id: 1, name: 'object'),
  ];
  int _activeCategoryIndex = 0;
  bool _editorReady = false;
  EditorAnnotationMode _editorAnnotationMode = EditorAnnotationMode.bbox;
  EditorInteractionTool _interactionTool = EditorInteractionTool.drawBox;
  int _brushRadius = 18;
  final ValueNotifier<int> brushRadiusLive = ValueNotifier<int>(18);
  bool _samProcessing = false;
  Offset? _pendingSamPoint;
  bool _strokeSessionActive = false;

  /// One undo snapshot per eraser stroke session (first delete in session).
  bool _strokeSessionUndoPushed = false;

  /// Blocks concurrent undo/redo while a restore is in flight.
  bool _editorBusy = false;
  bool _imageDeleteInFlight = false;
  bool _annotationsLoading = false;
  bool _syncingExports = false;
  bool _hasExportedLabels = false;
  List<String> _existingExportFormats = [];
  int _annotationCount = 0;
  bool _editorDatasetLoading = false;
  final LinkedHashMap<String, List<LabelAnnotation>> _annotationCache =
      LinkedHashMap<String, List<LabelAnnotation>>();
  final Set<String> _annotationPrefetchInFlight = {};
  int _navigationDirection = 1;
  int? _queuedAnnotationFetchIndex;
  int? _queuedAnnotationFetchGeneration;
  bool _annotationFetchDraining = false;
  Timer? _annotationPrefetchTimer;
  bool _annotationPrefetchRunning = false;
  final Map<int, Future<void>> _pageLoadFutures = {};
  final List<int> _gridPageQueue = [];
  final Set<int> _gridPageQueueSet = {};
  bool _drainingGridPages = false;
  int _labeledImageCount = 0;
  int _annotationLoadGeneration = 0;
  final List<List<LabelAnnotation>> _undoStack = [];
  final List<List<LabelAnnotation>> _redoStack = [];

  // --- Getters: backend and agent state ---

  bool get initializing => _initializing;
  bool get bootstrapIsFirstTimeSetup => _bootstrapIsFirstTimeSetup;
  bool get backendReady => _backendReady;
  bool get isRunningAgent => _isRunningAgent;
  bool get canStopAgentDownload =>
      _isRunningAgent && _progress.phase == AgentPhase.mining;
  bool get canStopLabeling =>
      _isRunningAgent && _progress.phase == AgentPhase.labeling;

  /// Editor is locked while folder labeling or web download+label runs.
  bool get isEditorBlocked {
    if (!_isRunningAgent) {
      return false;
    }
    return switch (_progress.phase) {
      AgentPhase.labeling => true,
      AgentPhase.mining => _labelImagesEnabled,
      _ => false,
    };
  }

  bool get agentStopPending => _agentStopPending;
  String? get statusMessage => _statusMessage;
  String? get editorToastMessage => _editorToastMessage;
  double? get bootstrapProgress => _bootstrapProgress;
  AgentProgress get progress => _progress;
  EngineConfig get engineConfig => _engineConfig;
  AppWorkspace get workspace => _workspace;
  String get pipelineMode => _pipelineMode;
  bool get isSam3Segmentation =>
      _engineConfig.segmentationModel?.startsWith('sam3') ?? false;

  /// SAM 2 variant used for editor point clicks (SAM 3.1 is Create-only).
  String get editorSegmentationModel {
    final model = _engineConfig.segmentationModel;
    if (model != null && model.startsWith('sam2')) {
      return model;
    }
    return 'sam2-small';
  }

  Map<String, dynamic> get _editorEngineConfigJson => _engineConfig
      .copyWith(segmentationModel: editorSegmentationModel)
      .toJson();
  List<String> get availablePipelineModes {
    final project = _activeProject;
    if (project != null) {
      return [project.pipelineMode];
    }
    return List<String>.from(AppConstants.pipelineModes);
  }

  List<String> get exportFormats => List.unmodifiable(_exportFormats);
  bool get labelImagesEnabled => _labelImagesEnabled;
  String get prompt => _prompt;
  String get thingsPrompt => _thingsPrompt;
  String get stuffPrompt => _stuffPrompt;
  int get totalImages => _totalImages;
  bool get labelFolderAllImages => _labelFolderAllImages;
  int get labelFolderMaxImages => _labelFolderMaxImages;
  DatasetImageSource get datasetImageSource => _datasetImageSource;
  bool get usesLocalFolder =>
      _datasetImageSource == DatasetImageSource.localFolder;
  bool get usesWebSource => _datasetImageSource == DatasetImageSource.web;
  bool get showLabelingConfig => usesLocalFolder || _labelImagesEnabled;
  String? get inputFolder => _inputFolder;
  List<RetrievalSourceOption> get retrievalSources =>
      List.unmodifiable(_retrievalSources);
  Set<String> get selectedRetrievalSourceIds =>
      Set.unmodifiable(_selectedRetrievalSourceIds);
  List<String> get orderedSelectedRetrievalSourceIds => _retrievalSources
      .where((source) => _selectedRetrievalSourceIds.contains(source.id))
      .map((source) => source.id)
      .toList(growable: false);
  String? get retrievalSourcesMessage => _retrievalSourcesMessage;
  String get miningContactEmail => _miningContactEmail;
  bool get miningContactConfigured => _miningContactConfigured;
  bool get miningTurboEnabled => _miningTurboEnabled;
  List<ModelInstallStatus> get modelInstallEntries =>
      List.unmodifiable(_modelInstallStatus.values);
  bool isModelInstalled(String modelId) =>
      _modelInstallStatus[modelId]?.installed ?? false;
  bool get selectedSegmentationModelInstalled {
    final model = _engineConfig.segmentationModel;
    if (model == null || model == 'none') {
      return true;
    }
    return isModelInstalled(model);
  }

  bool get selectedDetectionModelInstalled =>
      isModelInstalled(_engineConfig.detectionModel);

  bool get usesFlorenceForLabeling {
    if (_pipelineMode == 'detection') {
      return true;
    }
    final model = _engineConfig.segmentationModel;
    return model != null && model != 'none' && !model.startsWith('sam3');
  }

  bool get clipModelInstalled => isModelInstalled('clip-retrieval');
  bool get needsClipInstallHint =>
      usesWebSource && !_miningTurboEnabled && !clipModelInstalled;
  String? get modelsCheckpointsDir => _modelsCheckpointsDir;
  String? get modelsHfCacheDir => _modelsHfCacheDir;
  int get modelsInstalledCount => _modelsInstalledCount;
  int get modelsTotalSizeBytes => _modelsTotalSizeBytes;
  bool get canManageModels => _backendReady && !_isRunningAgent;

  static const _modelsTabHint = 'Open the Models tab and tap Install.';

  String? _missingModelMessage(String modelId) {
    final entry = _modelInstallStatus[modelId];
    final label = entry?.label ?? modelId;
    return '$label is not installed. $_modelsTabHint';
  }

  String? validateRequiredModelsForLabeling() {
    if (_pipelineMode == 'detection') {
      final detectionModel = _engineConfig.detectionModel;
      if (!isModelInstalled(detectionModel)) {
        return _missingModelMessage(detectionModel);
      }
      return null;
    }

    final segmentationModel = _engineConfig.segmentationModel;
    if (segmentationModel == null || segmentationModel == 'none') {
      return null;
    }
    if (!isModelInstalled(segmentationModel)) {
      return _missingModelMessage(segmentationModel);
    }
    if (!segmentationModel.startsWith('sam3') &&
        !isModelInstalled(_engineConfig.detectionModel)) {
      return _missingModelMessage(_engineConfig.detectionModel);
    }
    return null;
  }

  String? validateRequiredModelsForWebDownload(
      {required bool labelAfterDownload}) {
    if (!_miningTurboEnabled && !clipModelInstalled) {
      return _missingModelMessage('clip-retrieval');
    }
    if (labelAfterDownload) {
      return validateRequiredModelsForLabeling();
    }
    return null;
  }

  bool get needsMiningContactEmail {
    if (!usesWebSource) {
      return false;
    }
    if (_retrievalSources.isEmpty) {
      return true;
    }
    return orderedSelectedRetrievalSourceIds.contains('wikimedia');
  }

  String? get outputDir => _outputDir;
  String? get editorFolder => _editorFolder;
  AutolabelProject? get activeProject => _activeProject;
  List<AutolabelProject> get projects => List.unmodifiable(_projects);
  bool get projectsLoading => _projectsLoading;
  int get datasetTotalCount =>
      _datasetTotalCount > 0 ? _datasetTotalCount : _datasetImageSlots.length;
  int get selectedImageIndex => _selectedImageIndex;
  List<LabelAnnotation> get currentAnnotations => _currentAnnotations;
  List<LabelAnnotation> get visibleAnnotations {
    final image = currentDatasetImage;
    if (image == null || _annotationsLoading) {
      return const [];
    }
    if (_annotationsFileName != image.fileName) {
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
      ? const EditorCategory(id: 1, name: 'object')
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
  bool get syncingExports => _syncingExports;
  bool get hasExportedLabels => _hasExportedLabels && _annotationCount > 0;
  List<String> get existingExportFormats =>
      List.unmodifiable(_existingExportFormats);
  bool get canExportLabels =>
      _annotationCount > 0 &&
      _activeExportDir != null &&
      _activeExportDir!.isNotEmpty &&
      hasSelectedExportFormats;
  bool get editorDatasetLoading => _editorDatasetLoading;
  bool get hasSelectedExportFormats {
    final allowed = AppConstants.exportFormatsForPipelineMode(_pipelineMode);
    return _exportFormats.any(allowed.contains);
  }

  String get exportLabelsButtonLabel {
    if (_annotationCount <= 0) {
      return 'No labels to export';
    }
    if (!hasSelectedExportFormats) {
      return 'Select formats';
    }
    return _hasExportedLabels ? 'Update labels' : 'Export labels';
  }

  DatasetImage? get currentDatasetImage {
    if (_selectedImageIndex < 0 ||
        _selectedImageIndex >= _datasetImageSlots.length) {
      return null;
    }
    return _datasetImageSlots[_selectedImageIndex];
  }

  int get labeledDatasetImageCount => _labeledImageCount;

  GridExplorerSort get gridExplorerSort => _gridExplorerSort;

  List<int> get gridExplorerOrder => List<int>.unmodifiable(_gridExplorerOrder);

  double get gridExplorerScrollOffset => _gridExplorerScrollOffset;

  /// Dataset indices in editor prev/next order (matches grid explorer sort when active).
  List<int> get _editorNavigationOrder {
    final total = datasetTotalCount;
    if (total <= 0) {
      return const [];
    }
    if (_gridExplorerSort == GridExplorerSort.natural ||
        _gridExplorerOrder.length != total) {
      return List<int>.generate(total, (index) => index);
    }
    return _gridExplorerOrder;
  }

  int get editorNavigationPosition {
    final order = _editorNavigationOrder;
    if (order.isEmpty) {
      return 0;
    }
    final position = order.indexOf(_selectedImageIndex);
    return position < 0 ? _selectedImageIndex + 1 : position + 1;
  }

  void setGridExplorerSort(GridExplorerSort sort, [List<int>? displayOrder]) {
    _gridExplorerSort = sort;
    if (displayOrder != null) {
      _gridExplorerOrder = List<int>.from(displayOrder);
    } else if (sort == GridExplorerSort.natural) {
      _gridExplorerOrder = [];
    }
    notifyListeners();
  }

  void setGridExplorerScrollOffset(double offset) {
    final next = offset < 0 ? 0.0 : offset;
    if (_gridExplorerScrollOffset == next) {
      return;
    }
    _gridExplorerScrollOffset = next;
    notifyListeners();
  }

  DatasetCatalog get editorCatalog => DatasetCatalog(
        totalCount: datasetTotalCount,
        labeledCount: labeledDatasetImageCount,
        currentIndex: _selectedImageIndex,
        imageAt: datasetImageAt,
        ensureIndexLoaded: _ensureDatasetIndexLoaded,
      );

  DatasetImage? datasetImageAt(int index) {
    if (index < 0 || index >= _datasetImageSlots.length) {
      return null;
    }
    return _datasetImageSlots[index];
  }

  int _pageStartForIndex(int index) =>
      (index ~/ AppConstants.datasetPageSize) * AppConstants.datasetPageSize;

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
    if (_gridPageQueueSet.contains(pageStart)) {
      if (prioritize) {
        _gridPageQueue.remove(pageStart);
        _gridPageQueue.insert(0, pageStart);
      }
      return;
    }
    _gridPageQueueSet.add(pageStart);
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
        if (_isDatasetPageLoaded(pageStart)) {
          continue;
        }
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
    _notifyDatasetGridChanged();
  }

  Future<void> prefetchDatasetPageForIndex(int index) async {
    if (index < 0 || index >= _datasetTotalCount || !_backendReady) {
      return;
    }
    final pageStart = _pageStartForIndex(index);
    if (_isDatasetPageLoaded(pageStart)) {
      return;
    }
    requestDatasetPageForIndex(index);
    final inFlight = _pageLoadFutures[pageStart];
    if (inFlight != null) {
      await inFlight;
    }
  }

  void _notifyDatasetGridChanged() {
    notifyListeners();
  }

  String? get _activeDatasetDir =>
      _activeProject?.exportDir ?? _editorFolder ?? _outputDir;

  String? get _activeExportDir {
    final project = _activeProject;
    if (project != null) {
      return project.exportDir.isNotEmpty ? project.exportDir : null;
    }
    final folder = _editorFolder ?? _outputDir;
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
    final payload = _activeProject != null
        ? _activeProject!.toPayload()
        : <String, dynamic>{
            if (_activeDatasetDir != null) 'output_dir': _activeDatasetDir
          };
    if (extras != null) {
      payload.addAll(extras);
    }
    return payload;
  }

  // --- Wikimedia: contact email and turbo mode ---

  Future<void> refreshMiningContact() async {
    if (!_backendReady) {
      return;
    }
    try {
      final response = await _webSocketService.getMiningContact();
      if (response['type'] != 'mining_contact') {
        return;
      }
      _miningContactConfigured = response['configured'] == true;
      _miningContactEmail = (response['email'] as String? ?? '').trim();
    } catch (error) {
      _miningContactConfigured = false;
      _miningContactEmail = '';
    }
    notifyListeners();
  }

  Future<String?> saveMiningContact(String email) async {
    if (!_backendReady) {
      return 'Backend is not ready';
    }
    final trimmed = email.trim();
    if (trimmed.isEmpty) {
      return 'Contact email is required';
    }
    try {
      final response = await _webSocketService.setMiningContact(trimmed);
      if (response['type'] == 'error') {
        return response['message'] as String? ?? 'Could not save contact email';
      }
      _miningContactConfigured = response['configured'] == true;
      _miningContactEmail = (response['email'] as String? ?? trimmed).trim();
      await refreshRetrievalSources();
      notifyListeners();
      return null;
    } catch (error) {
      return 'Could not save contact email: $error';
    }
  }

  void setMiningTurboEnabled(bool value) {
    if (_miningTurboEnabled == value) {
      return;
    }
    _miningTurboEnabled = value;
    notifyListeners();
  }

  // --- Models tab: install / uninstall AI models ---

  Future<void> refreshModelStatus() async {
    if (!_backendReady) {
      return;
    }
    try {
      final response = await _webSocketService.listModels();
      if (response['type'] != 'models_status') {
        return;
      }
      _modelsCheckpointsDir = response['checkpoints_dir'] as String?;
      _modelsHfCacheDir = response['hf_cache_dir'] as String?;
      _modelsInstalledCount = response['installed_count'] as int? ?? 0;
      _modelsTotalSizeBytes = response['total_size_bytes'] as int? ?? 0;
      final models = response['models'] as List<dynamic>? ?? const [];
      for (final item in models) {
        final parsed = ModelInstallStatus.fromJson(
          item as Map<String, dynamic>,
        );
        if (parsed.id.isEmpty) {
          continue;
        }
        final previous = _modelInstallStatus[parsed.id];
        final inFlight = _modelDownloadsInFlight.contains(parsed.id);
        final downloading = inFlight || (previous?.downloading ?? false);
        _modelInstallStatus[parsed.id] = parsed.copyWith(
          downloading: downloading,
          progress: downloading ? previous?.progress : null,
          downloadMessage: downloading ? previous?.downloadMessage : null,
        );
      }
    } catch (error) {
      debugPrint('Could not load model status: $error');
    }
    notifyListeners();
  }

  Future<String?> installModel(String modelId) async {
    if (!_backendReady) {
      return 'Backend is not ready';
    }
    if (_modelDownloadsInFlight.contains(modelId)) {
      return null;
    }

    _modelDownloadsInFlight.add(modelId);
    _setModelDownloadState(
      modelId,
      downloading: true,
      downloadMessage: 'Starting download...',
    );
    notifyListeners();

    try {
      await for (final event in _webSocketService.downloadModel(modelId)) {
        final type = event['type'] as String?;
        if (type == 'model_download_progress') {
          _setModelDownloadState(
            modelId,
            downloading: true,
            progress: (event['percent'] as num?)?.toDouble(),
            downloadMessage: event['message'] as String?,
          );
          notifyListeners();
        } else if (type == 'error') {
          return event['message'] as String? ?? 'Download failed';
        } else if (type == 'model_download_complete') {
          break;
        }
      }
      _setModelDownloadState(
        modelId,
        downloading: false,
        clearProgress: true,
        clearDownloadMessage: true,
      );
      notifyListeners();
      await refreshModelStatus();
      return null;
    } catch (error) {
      return 'Download failed: $error';
    } finally {
      _modelDownloadsInFlight.remove(modelId);
      final current = _modelInstallStatus[modelId];
      if (current != null && current.downloading) {
        _modelInstallStatus[modelId] = current.copyWith(
          downloading: false,
          clearProgress: true,
          clearDownloadMessage: true,
        );
        notifyListeners();
      }
    }
  }

  void _setModelDownloadState(
    String modelId, {
    required bool downloading,
    double? progress,
    String? downloadMessage,
    bool clearProgress = false,
    bool clearDownloadMessage = false,
  }) {
    final existing = _modelInstallStatus[modelId];
    _modelInstallStatus[modelId] = (existing ??
            ModelInstallStatus(
              id: modelId,
              category: '',
              label: modelId,
              description: '',
              installed: false,
            ))
        .copyWith(
      downloading: downloading,
      progress: progress,
      downloadMessage: downloadMessage,
      clearProgress: clearProgress,
      clearDownloadMessage: clearDownloadMessage,
    );
  }

  Future<String?> uninstallModel(String modelId) async {
    if (!_backendReady) {
      return 'Backend is not ready';
    }
    if (_isRunningAgent) {
      return 'Stop labeling or downloading before uninstalling models';
    }

    try {
      final response = await _webSocketService.uninstallModel(modelId);
      if (response['type'] == 'error') {
        return response['message'] as String? ?? 'Uninstall failed';
      }
      await refreshModelStatus();
      return null;
    } catch (error) {
      return 'Uninstall failed: $error';
    }
  }

  Future<void> refreshRetrievalSources() async {
    if (!_backendReady) {
      return;
    }
    try {
      final response = await _webSocketService.listRetrievalSources();
      if (response['type'] != 'retrieval_sources') {
        return;
      }
      _retrievalSources = _mergeRetrievalSourceOrder(
        (response['sources'] as List<dynamic>? ?? const [])
            .map(
              (item) => RetrievalSourceOption.fromJson(
                item as Map<String, dynamic>,
              ),
            )
            .toList(),
      );
      _retrievalSourcesMessage = response['message'] as String?;
      final ids = _retrievalSources.map((source) => source.id).toSet();
      if (_selectedRetrievalSourceIds.isEmpty || ids.length == 1) {
        _selectedRetrievalSourceIds
          ..clear()
          ..addAll(ids);
      } else {
        _selectedRetrievalSourceIds.removeWhere((id) => !ids.contains(id));
        if (_selectedRetrievalSourceIds.isEmpty && ids.isNotEmpty) {
          _selectedRetrievalSourceIds.addAll(ids);
        }
      }
    } catch (error) {
      _retrievalSources = [];
      _retrievalSourcesMessage = 'Could not load retrieval sources: $error';
    }
    notifyListeners();
  }

  void toggleRetrievalSource(String sourceId) {
    if (_retrievalSources.length <= 1) {
      return;
    }
    if (_selectedRetrievalSourceIds.contains(sourceId)) {
      if (_selectedRetrievalSourceIds.length <= 1) {
        return;
      }
      _selectedRetrievalSourceIds.remove(sourceId);
    } else {
      _selectedRetrievalSourceIds.add(sourceId);
    }
    notifyListeners();
  }

  void selectAllRetrievalSources() {
    if (_retrievalSources.length <= 1) {
      return;
    }
    _selectedRetrievalSourceIds
      ..clear()
      ..addAll(_retrievalSources.map((source) => source.id));
    notifyListeners();
  }

  void clearRetrievalSources() {
    if (_retrievalSources.length <= 1) {
      return;
    }
    _selectedRetrievalSourceIds.clear();
    notifyListeners();
  }

  void reorderRetrievalSources(int oldIndex, int newIndex) {
    if (_retrievalSources.length <= 1) {
      return;
    }
    if (oldIndex < newIndex) {
      newIndex -= 1;
    }
    final updated = List<RetrievalSourceOption>.from(_retrievalSources);
    final item = updated.removeAt(oldIndex);
    updated.insert(newIndex, item);
    _retrievalSources = updated;
    notifyListeners();
  }

  List<RetrievalSourceOption> _mergeRetrievalSourceOrder(
    List<RetrievalSourceOption> incoming,
  ) {
    if (_retrievalSources.isEmpty || incoming.isEmpty) {
      return incoming;
    }
    final byId = {for (final source in incoming) source.id: source};
    final merged = <RetrievalSourceOption>[];
    for (final existing in _retrievalSources) {
      final source = byId.remove(existing.id);
      if (source != null) {
        merged.add(source);
      }
    }
    merged.addAll(byId.values);
    return merged;
  }

  // --- Projects: list, open, create, delete ---

  Future<void> refreshProjects({bool background = false}) async {
    if (!_backendReady) {
      return;
    }
    final showBlockingLoader = !background || _projects.isEmpty;
    if (showBlockingLoader) {
      _projectsLoading = true;
      notifyListeners();
    }
    try {
      final response = await _webSocketService.listProjects();
      if (response['type'] == 'projects_list') {
        _projects = (response['projects'] as List<dynamic>? ?? const [])
            .map((item) =>
                AutolabelProject.fromJson(item as Map<String, dynamic>))
            .toList();
      }
    } catch (_) {
      if (_projects.isEmpty) {
        _projects = [];
      }
    } finally {
      if (showBlockingLoader) {
        _projectsLoading = false;
      }
      notifyListeners();
    }
  }

  Future<bool> createProject({
    String? name,
    String? imagesDir,
    String? exportDir,
    String pipelineMode = 'detection',
  }) async {
    if (!_backendReady) {
      return false;
    }
    try {
      final response = await _webSocketService.createProject(
        name: name,
        imagesDir: imagesDir,
        exportDir: exportDir,
        pipelineMode: pipelineMode,
      );
      if (response['type'] == 'error') {
        _statusMessage =
            response['message'] as String? ?? 'Could not create project';
        notifyListeners();
        return false;
      }
      await refreshProjects();
      _statusMessage = 'Project created';
      notifyListeners();
      return true;
    } catch (error) {
      _statusMessage = 'Could not create project: $error';
      notifyListeners();
      return false;
    }
  }

  Future<AutolabelProject?> updateProject(
    String projectId, {
    String? name,
    String? imagesDir,
    String? exportDir,
    String? coverImagePath,
    bool resetCover = false,
    bool reloadEditorIfActive = false,
  }) async {
    if (!_backendReady) {
      return null;
    }
    try {
      final response = await _webSocketService.updateProject(
        projectId: projectId,
        name: name,
        imagesDir: imagesDir,
        exportDir: exportDir,
        coverImagePath: coverImagePath,
        resetCover: resetCover,
      );
      if (response['type'] == 'error') {
        _statusMessage =
            response['message'] as String? ?? 'Could not update project';
        notifyListeners();
        return null;
      }
      final updated = AutolabelProject.fromJson(
        response['project'] as Map<String, dynamic>,
      );
      if (coverImagePath != null || resetCover) {
        await refreshProjectCoverCache(updated.coverPath);
      }
      if (_activeProject?.id == projectId) {
        _activeProject = updated;
      }
      await refreshProjects();
      _statusMessage = 'Project updated';
      notifyListeners();
      if (reloadEditorIfActive && _activeProject?.id == projectId) {
        try {
          await _loadEditorDataset(updated.toPayload());
        } catch (error) {
          _statusMessage = 'Project updated, but editor reload failed: $error';
          notifyListeners();
        }
      }
      return updated;
    } catch (error) {
      _statusMessage = 'Could not update project: $error';
      notifyListeners();
      return null;
    }
  }

  Future<bool> openProject(AutolabelProject project) async {
    if (isEditorBlocked) {
      return false;
    }
    _activeProject = project;
    _editorFolder = null;
    _editorReady = false;
    _datasetImageSlots = [];
    _datasetTotalCount = 0;
    _currentAnnotations = [];
    _undoStack.clear();
    _redoStack.clear();
    _workspace = AppWorkspace.editor;
    _syncCreateFromActiveProject();
    notifyListeners();
    await _loadEditorDataset(project.toPayload());
    return true;
  }

  Future<bool> deleteProject(String projectId) async {
    if (!_backendReady) {
      return false;
    }
    if (_activeProject?.id == projectId) {
      _activeProject = null;
      _editorReady = false;
      _editorFolder = null;
      _datasetImageSlots = [];
      _datasetTotalCount = 0;
      _currentAnnotations = [];
      _undoStack.clear();
      _redoStack.clear();
      _workspace = AppWorkspace.projects;
      notifyListeners();
    }
    try {
      final response = await _webSocketService.deleteProject(projectId);
      if (response['type'] == 'error') {
        _statusMessage =
            response['message'] as String? ?? 'Could not delete project';
        notifyListeners();
        return false;
      }
      _projects.removeWhere((project) => project.id == projectId);
      notifyListeners();
      await refreshProjects();
      return true;
    } catch (error) {
      _statusMessage = 'Could not delete project: $error';
      notifyListeners();
      return false;
    }
  }

  // --- Bootstrap: Python runtime, health check, WebSocket ---

  Future<void> bootstrap() async {
    if (_backendReady) {
      return;
    }

    _initializing = true;
    _bootstrapIsFirstTimeSetup = false;
    _bootstrapProgress = null;
    _statusMessage = 'Loading...';
    notifyListeners();

    try {
      _engineConfig = await _bootstrapController.start(
        engineConfig: _engineConfig,
        onUpdate: (update) {
          _statusMessage = update.message;
          _bootstrapProgress = update.progress;
          _bootstrapIsFirstTimeSetup = update.isFirstTimeSetup;
          notifyListeners();
        },
      );
      _statusMessage = 'Loading your workspace...';
      _backendReady = true;
      _initializing = false;
      _bootstrapIsFirstTimeSetup = false;
      _bootstrapProgress = null;
      notifyListeners();
      await refreshProjects();
      unawaited(_syncEngineConfig());
      unawaited(refreshModelStatus());
    } catch (error) {
      _statusMessage = _bootstrapController.failureMessage(error);
      _initializing = false;
      _bootstrapIsFirstTimeSetup = false;
      _bootstrapProgress = null;
      notifyListeners();
    }
  }

  Future<void> _startBackend({required bool reconnect}) async {
    await _processManager.start();
    if (reconnect) {
      await _webSocketService.disconnect();
    }
    await _webSocketService.connect();
  }

  Future<bool> _ensureBackendHealthy() async {
    if (await _processManager.isHealthy()) {
      return true;
    }

    _backendReady = false;
    _statusMessage = 'Reconnecting...';
    notifyListeners();

    try {
      await _processManager.stop();
      await _startBackend(reconnect: true);
      _backendReady = true;
      _statusMessage = 'Back online';
      notifyListeners();
      return true;
    } catch (error) {
      _statusMessage = 'Could not reconnect: $error';
      notifyListeners();
      return false;
    }
  }

  String _friendlyAgentError(Object error) {
    final text = error.toString();
    if (text.contains('Connection refused') ||
        text.contains('rechaz') ||
        text.contains('Backend connection closed')) {
      return 'Connection lost. Close and reopen AUTOLABEL, '
          'or wait for an automatic restart.';
    }
    return text;
  }

  Future<void> shutdown() async {
    await _webSocketService.disconnect();
    await _processManager.stop();
    _backendReady = false;
    notifyListeners();
  }

  void shutdownSync() {
    _webSocketService.disconnect();
    _processManager.stopSync();
    _backendReady = false;
  }

  void setWorkspace(AppWorkspace workspace) {
    if (workspace == AppWorkspace.editor && isEditorBlocked) {
      return;
    }
    if (_workspace == AppWorkspace.editor &&
        workspace == AppWorkspace.projects) {
      _patchActiveProjectStatsFromEditor();
    }
    _workspace = workspace;
    if (workspace == AppWorkspace.projects && _backendReady) {
      unawaited(refreshProjects(background: true));
    }
    if (workspace == AppWorkspace.createDataset) {
      _syncCreateFromActiveProject();
      if (_backendReady) {
        unawaited(refreshRetrievalSources());
        unawaited(refreshMiningContact());
        unawaited(refreshModelStatus());
        unawaited(_syncEngineConfig());
      }
    }
    if (workspace == AppWorkspace.editor && _backendReady) {
      unawaited(refreshModelStatus());
      if (_editorReady && _editorCategories.isEmpty && _annotationCount > 0) {
        unawaited(_refreshEditorCategories());
      }
    }
    if (workspace == AppWorkspace.models && _backendReady) {
      unawaited(refreshModelStatus());
    }
    notifyListeners();
  }

  void _redirectEditorIfBlocked() {
    // Auto-labeling runs on Create; keep user out of Editor until it finishes.
    if (isEditorBlocked && _workspace == AppWorkspace.editor) {
      _workspace = AppWorkspace.createDataset;
    }
  }

  void _patchActiveProjectStatsFromEditor() {
    final active = _activeProject;
    if (active == null || _datasetTotalCount <= 0) {
      return;
    }

    final hasLabels = _labeledImageCount > 0;
    final index = _projects.indexWhere((project) => project.id == active.id);
    if (index < 0) {
      return;
    }

    final current = _projects[index];
    if (current.imageCount == _datasetTotalCount &&
        current.hasLabels == hasLabels) {
      return;
    }

    _projects[index] = AutolabelProject(
      id: current.id,
      name: current.name,
      imagesDir: current.imagesDir,
      exportDir: current.exportDir,
      annotationsDir: current.annotationsDir,
      pipelineMode: current.pipelineMode,
      annotationMode: current.annotationMode,
      coverPath: current.coverPath,
      coverRevision: current.coverRevision,
      imageCount: _datasetTotalCount,
      hasLabels: hasLabels,
      hasImagesDir: current.hasImagesDir,
    );
  }

  void _syncCreateFromActiveProject() {
    final project = _activeProject;
    if (project == null) {
      return;
    }

    _pipelineMode = project.pipelineMode;
    _clampPipelineModeToProject();
    _exportFormats =
        AppConstants.defaultExportFormatsForPipelineMode(_pipelineMode);
    if (project.exportDir.isNotEmpty) {
      _outputDir = project.exportDir;
    }
    if (project.hasImagesDir) {
      _inputFolder = project.imagesDir;
    }
  }

  void _clampPipelineModeToProject() {
    final allowed = availablePipelineModes;
    if (allowed.isEmpty) {
      return;
    }
    if (!allowed.contains(_pipelineMode)) {
      _pipelineMode = allowed.first;
      _exportFormats =
          AppConstants.defaultExportFormatsForPipelineMode(_pipelineMode);
    }
  }

  void setSegmentationModel(String value) {
    _engineConfig = _engineConfig.copyWith(
      segmentationModel: value == 'none' ? null : value,
    );
    _syncEngineConfig();
    if (!_isRunningAgent &&
        _editorReady &&
        _editorAnnotationMode == EditorAnnotationMode.segmentation) {
      unawaited(_preloadSamModel());
    }
    notifyListeners();
  }

  void setDetectionModel(String value) {
    if (!AppConstants.detectionModels.contains(value)) {
      return;
    }
    _engineConfig = _engineConfig.copyWith(detectionModel: value);
    _syncEngineConfig();
    notifyListeners();
  }

  void setPrompt(String value) {
    _prompt = value;
    notifyListeners();
  }

  void setThingsPrompt(String value) {
    _thingsPrompt = value;
    notifyListeners();
  }

  void setStuffPrompt(String value) {
    _stuffPrompt = value;
    notifyListeners();
  }

  void setTotalImages(int value) {
    _totalImages = value.clamp(1, 9999);
    notifyListeners();
  }

  void setLabelFolderAllImages(bool value) {
    _labelFolderAllImages = value;
    notifyListeners();
  }

  void setLabelFolderMaxImages(int value) {
    _labelFolderMaxImages = value.clamp(1, 99999);
    notifyListeners();
  }

  void setPipelineMode(String value) {
    if (!availablePipelineModes.contains(value)) {
      return;
    }
    _pipelineMode = value;
    _exportFormats = AppConstants.defaultExportFormatsForPipelineMode(value);
    notifyListeners();
  }

  void toggleExportFormat(String format, bool enabled) {
    final allowed = AppConstants.exportFormatsForPipelineMode(_pipelineMode);
    if (!allowed.contains(format)) {
      return;
    }
    if (enabled) {
      if (!_exportFormats.contains(format)) {
        _exportFormats = [..._exportFormats, format];
      }
    } else {
      _exportFormats = _exportFormats.where((item) => item != format).toList();
    }
    notifyListeners();
  }

  void _applyExistingExportFormats(List<String> formats) {
    final allowed = AppConstants.exportFormatsForPipelineMode(_pipelineMode);
    _existingExportFormats =
        formats.where(allowed.contains).toList(growable: false);
    if (_workspace == AppWorkspace.editor &&
        _existingExportFormats.isNotEmpty) {
      final merged = <String>{
        ..._exportFormats,
        ..._existingExportFormats,
      }.where(allowed.contains);
      _exportFormats = merged.toList(growable: false);
    }
  }

  void _applyLoadedExportFormats(List<String> formats) {
    // Keep checkboxes off unless the user toggles them explicitly.
    _exportFormats = const [];
  }

  // --- Export: sync labels to disk ---

  Future<void> syncExportedLabels() async {
    if (!_backendReady || _syncingExports) {
      _flashEditorToast('Backend is not ready yet');
      notifyListeners();
      return;
    }

    final exportDir = _activeExportDir;
    if (exportDir == null || exportDir.isEmpty) {
      _flashEditorToast('Set an export folder first');
      notifyListeners();
      return;
    }

    if (_annotationCount <= 0) {
      _flashEditorToast(
          'No labels to export. Create annotations in the editor first.');
      notifyListeners();
      return;
    }

    final formats = _activeExportFormats();
    if (formats.isEmpty) {
      _flashEditorToast('Select at least one export format');
      notifyListeners();
      return;
    }

    _syncingExports = true;
    final wasUpdate = _hasExportedLabels;
    _statusMessage =
        wasUpdate ? 'Updating exported labels...' : 'Exporting labels...';
    notifyListeners();

    try {
      final response = await _webSocketService.syncExports(
        datasetPayload: _datasetPayload(),
        exportFormats: formats,
      );
      if (response['type'] == 'error') {
        _statusMessage = response['message'] as String? ?? 'Export failed';
        _flashEditorToast(_statusMessage!);
      } else {
        final formats =
            (response['export_formats'] as List<dynamic>? ?? const [])
                .map((item) => item.toString())
                .toList();
        if (formats.isNotEmpty) {
          _exportFormats = formats;
        }
        _applyExistingExportFormats(
          (response['existing_export_formats'] as List<dynamic>? ?? formats)
              .map((item) => item.toString())
              .toList(),
        );
        _applyAnnotationCountFromResponse(response);
        _hasExportedLabels = response['has_exports'] == true;
        final targetDir = response['export_dir'] as String? ?? exportDir;
        _statusMessage = wasUpdate
            ? 'Exported labels updated in $targetDir'
            : 'Labels exported to $targetDir';
        _flashEditorToast(_statusMessage!);
      }
    } catch (error) {
      _statusMessage = 'Export failed: $error';
      _flashEditorToast(_statusMessage!);
    } finally {
      _syncingExports = false;
      notifyListeners();
    }
  }

  Future<void> removeExportedFormat(String format) async {
    if (!_backendReady || _syncingExports) {
      _flashEditorToast('Backend is not ready yet');
      notifyListeners();
      return;
    }

    final exportDir = _activeExportDir;
    if (exportDir == null || exportDir.isEmpty) {
      _flashEditorToast('Set an export folder first');
      notifyListeners();
      return;
    }

    _syncingExports = true;
    notifyListeners();

    try {
      final response = await _webSocketService.removeExportFormat(
        datasetPayload: _datasetPayload(),
        format: format,
      );
      if (response['type'] == 'error') {
        _statusMessage = response['message'] as String? ?? 'Remove failed';
        _flashEditorToast(_statusMessage!);
        return;
      }

      final formats = (response['export_formats'] as List<dynamic>? ?? const [])
          .map((item) => item.toString())
          .toList();
      _exportFormats = formats;
      _applyExistingExportFormats(
        (response['existing_export_formats'] as List<dynamic>? ?? const [])
            .map((item) => item.toString())
            .toList(),
      );
      _exportFormats = _exportFormats
          .where((item) => item != format)
          .toList(growable: false);
      _hasExportedLabels = response['has_exports'] == true;
      _statusMessage =
          'Removed ${AppConstants.exportFormatShortLabel(format)} from export folder';
      _flashEditorToast(_statusMessage!);
    } catch (error) {
      _statusMessage = 'Remove failed: $error';
      _flashEditorToast(_statusMessage!);
    } finally {
      _syncingExports = false;
      notifyListeners();
    }
  }

  List<String> _activeExportFormats() {
    final allowed = AppConstants.exportFormatsForPipelineMode(_pipelineMode);
    return _exportFormats.where(allowed.contains).toList();
  }

  void setOutputDir(String? value) {
    _outputDir = value;
    notifyListeners();
  }

  void setLabelImagesEnabled(bool value) {
    _labelImagesEnabled = value;
    notifyListeners();
  }

  void setDatasetImageSource(DatasetImageSource value) {
    _datasetImageSource = value;
    notifyListeners();
  }

  void setInputFolder(String? value) {
    _inputFolder = value;
    notifyListeners();
  }

  void selectSamTool() {
    if (_interactionTool == EditorInteractionTool.sam) {
      return;
    }
    _interactionTool = EditorInteractionTool.sam;
    notifyListeners();
  }

  void selectBrushTool() {
    if (_interactionTool == EditorInteractionTool.brush) {
      return;
    }
    _interactionTool = EditorInteractionTool.brush;
    notifyListeners();
  }

  void selectDrawBoxTool() {
    if (_interactionTool == EditorInteractionTool.drawBox) {
      return;
    }
    _interactionTool = EditorInteractionTool.drawBox;
    notifyListeners();
  }

  void selectEraserTool() {
    if (_interactionTool == EditorInteractionTool.eraser) {
      return;
    }
    _interactionTool = EditorInteractionTool.eraser;
    notifyListeners();
  }

  void cycleToolWithKeyE() {
    if (_editorAnnotationMode == EditorAnnotationMode.segmentation) {
      _interactionTool = switch (_interactionTool) {
        EditorInteractionTool.sam => EditorInteractionTool.brush,
        EditorInteractionTool.brush => EditorInteractionTool.eraser,
        EditorInteractionTool.eraser => EditorInteractionTool.sam,
        _ => EditorInteractionTool.sam,
      };
    } else {
      _interactionTool = _interactionTool == EditorInteractionTool.eraser
          ? EditorInteractionTool.drawBox
          : EditorInteractionTool.eraser;
    }
    notifyListeners();
  }

  void previewBrushRadius(int value) {
    final next = value.clamp(1, 80);
    if (brushRadiusLive.value == next) {
      return;
    }
    brushRadiusLive.value = next;
  }

  void setBrushRadius(int value) {
    final next = value.clamp(1, 80);
    if (_brushRadius == next && brushRadiusLive.value == next) {
      return;
    }
    _brushRadius = next;
    brushRadiusLive.value = next;
    notifyListeners();
  }

  void _applyAnnotationMode(String? mode) {
    _editorAnnotationMode = mode == 'segmentation'
        ? EditorAnnotationMode.segmentation
        : EditorAnnotationMode.bbox;
  }

  void selectCategoryByHotkey(int hotkey) {
    final index = hotkey - 1;
    if (index < 0 || index >= _editorCategories.length) {
      return;
    }
    _activeCategoryIndex = index;
    if (_editorAnnotationMode == EditorAnnotationMode.segmentation &&
        _interactionTool == EditorInteractionTool.drawBox) {
      _interactionTool = EditorInteractionTool.sam;
    }
    notifyListeners();
  }

  void selectCategoryIndex(int index) {
    if (index < 0 || index >= _editorCategories.length) {
      return;
    }
    _activeCategoryIndex = index;
    if (_editorAnnotationMode == EditorAnnotationMode.segmentation &&
        _interactionTool == EditorInteractionTool.drawBox) {
      _interactionTool = EditorInteractionTool.sam;
    }
    notifyListeners();
  }

  Future<void> addEditorCategory(String name, {required bool isThing}) async {
    final folder = _activeDatasetDir;
    if (folder == null) {
      _flashEditorToast('Open a project or folder first');
      notifyListeners();
      return;
    }

    final trimmed = name.trim();
    if (trimmed.isEmpty) {
      _flashEditorToast('Enter a class name');
      notifyListeners();
      return;
    }

    final duplicate = _editorCategories.any(
      (category) =>
          normalizeClassName(category.name) == normalizeClassName(trimmed),
    );
    if (duplicate) {
      _flashEditorToast('Class already exists: $trimmed');
      notifyListeners();
      return;
    }

    try {
      final response = await _webSocketService.addCategory(
        datasetPayload: _datasetPayload(),
        name: trimmed,
        categoryKind: editorPanopticMode ? (isThing ? 'thing' : 'stuff') : null,
      );
      if (response['type'] == 'error') {
        _flashEditorToast(
            response['message'] as String? ?? 'Could not add class');
        notifyListeners();
        return;
      }

      _editorCategories = (response['categories'] as List<dynamic>? ?? const [])
          .map((item) => EditorCategory.fromJson(item as Map<String, dynamic>))
          .toList();
      final addedId = (response['category'] as Map<String, dynamic>?)?['id'];
      if (addedId != null) {
        final index = _editorCategories.indexWhere(
          (category) => category.id == (addedId as num).toInt(),
        );
        if (index >= 0) {
          _activeCategoryIndex = index;
        }
      } else {
        _activeCategoryIndex = _editorCategories.length - 1;
      }
      _flashEditorToast('Class added: $trimmed');
      notifyListeners();
    } catch (error) {
      _flashEditorToast('Could not add class: $error');
      notifyListeners();
    }
  }

  void _applyEditorCategoriesFromResponse(List<dynamic>? raw) {
    final categories = (raw ?? const [])
        .map((item) => EditorCategory.fromJson(item as Map<String, dynamic>))
        .toList();
    _editorCategories = categories;
    _activeCategoryIndex = categories.isEmpty
        ? 0
        : _activeCategoryIndex.clamp(0, categories.length - 1);
  }

  Future<void> renameEditorCategory(int categoryId, String name) async {
    final folder = _activeDatasetDir;
    if (folder == null) {
      _flashEditorToast('Open a project or folder first');
      notifyListeners();
      return;
    }

    final trimmed = name.trim();
    if (trimmed.isEmpty) {
      _flashEditorToast('Enter a class name');
      notifyListeners();
      return;
    }

    final duplicate = _editorCategories.any(
      (category) =>
          category.id != categoryId &&
          normalizeClassName(category.name) == normalizeClassName(trimmed),
    );
    if (duplicate) {
      _flashEditorToast('Class already exists: $trimmed');
      notifyListeners();
      return;
    }

    try {
      final response = await _webSocketService.renameCategory(
        datasetPayload: _datasetPayload(),
        categoryId: categoryId,
        name: trimmed,
      );
      if (response['type'] == 'error') {
        _flashEditorToast(
            response['message'] as String? ?? 'Could not rename class');
        notifyListeners();
        return;
      }

      _applyEditorCategoriesFromResponse(
        response['categories'] as List<dynamic>?,
      );
      final renamedId = (response['category'] as Map<String, dynamic>?)?['id'];
      if (renamedId != null) {
        final index = _editorCategories.indexWhere(
          (category) => category.id == (renamedId as num).toInt(),
        );
        if (index >= 0) {
          _activeCategoryIndex = index;
        }
      }
      _flashEditorToast('Class renamed to $trimmed');
      notifyListeners();
    } catch (error) {
      _flashEditorToast('Could not rename class: $error');
      notifyListeners();
    }
  }

  Future<void> setEditorCategoryColor(int categoryId, Color color) async {
    final folder = _activeDatasetDir;
    if (folder == null) {
      _flashEditorToast('Open a project or folder first');
      notifyListeners();
      return;
    }

    final current = _editorCategories.firstWhere(
      (category) => category.id == categoryId,
      orElse: () => const EditorCategory(id: -1, name: ''),
    );
    if (current.id < 0) {
      return;
    }

    final colorHex = CategoryColors.toHex(color);
    if (CategoryColors.normalizeHex(current.colorHex) == colorHex ||
        CategoryColors.colorsEqual(current.color, color)) {
      return;
    }

    final taken = _editorCategories
        .where((category) => category.id != categoryId)
        .any((category) => CategoryColors.colorsEqual(category.color, color));
    if (taken) {
      _flashEditorToast('That color is already used by another class');
      notifyListeners();
      return;
    }

    try {
      final response = await _webSocketService.setCategoryColor(
        datasetPayload: _datasetPayload(),
        categoryId: categoryId,
        colorHex: colorHex,
      );
      if (response['type'] == 'error') {
        _flashEditorToast(
          response['message'] as String? ?? 'Could not update class color',
        );
        notifyListeners();
        return;
      }

      _applyEditorCategoriesFromResponse(
        response['categories'] as List<dynamic>?,
      );
      final index = _editorCategories.indexWhere(
        (category) => category.id == categoryId,
      );
      if (index >= 0) {
        _activeCategoryIndex = index;
      }
      notifyListeners();
    } catch (error) {
      _flashEditorToast('Could not update class color: $error');
      notifyListeners();
    }
  }

  Future<void> deleteEditorCategory(int categoryId) async {
    final folder = _activeDatasetDir;
    if (folder == null) {
      _flashEditorToast('Open a project or folder first');
      notifyListeners();
      return;
    }

    try {
      final response = await _webSocketService.deleteCategory(
        datasetPayload: _datasetPayload(),
        categoryId: categoryId,
      );
      if (response['type'] == 'error') {
        _flashEditorToast(
            response['message'] as String? ?? 'Could not delete class');
        notifyListeners();
        return;
      }

      _applyEditorCategoriesFromResponse(
        response['categories'] as List<dynamic>?,
      );
      _applyAnnotationCountFromResponse(response);
      final labeledCount = response['labeled_count'];
      if (labeledCount is num) {
        _labeledImageCount = labeledCount.toInt();
      }

      _annotationCache.clear();
      _undoStack.clear();
      _redoStack.clear();

      final image = currentDatasetImage;
      if (image != null && _editorReady) {
        final index = _selectedImageIndex;
        final generation = ++_annotationLoadGeneration;
        await _loadAnnotationsForFile(index, image.fileName, generation);
      } else {
        _currentAnnotations = [];
      }

      _flashEditorToast('Class deleted');
      notifyListeners();
    } catch (error) {
      _flashEditorToast('Could not delete class: $error');
      notifyListeners();
    }
  }

  String? _validatePanopticPrompts() {
    if (_thingsPrompt.trim().isEmpty) {
      return 'Enter a things prompt (countable objects, e.g. car, person)';
    }
    if (_stuffPrompt.trim().isEmpty) {
      return 'Enter a stuff prompt (background, e.g. sky, road, grass)';
    }
    return null;
  }

  Map<String, dynamic> _pipelinePayloadExtras() {
    final payload = <String, dynamic>{
      'pipeline_mode': _pipelineMode,
      'engine_config': _engineConfig.toJson(),
      'export_formats': _exportFormats,
    };
    if (_pipelineMode == 'panoptic') {
      payload['things_prompt'] = _thingsPrompt.trim();
      payload['stuff_prompt'] = _stuffPrompt.trim();
      payload['prompt'] = _thingsPrompt.trim();
    } else {
      payload['prompt'] = _prompt.trim();
    }
    return payload;
  }

  // --- Create: web agent and folder labeling ---

  Future<void> runAgent() async {
    if (_isRunningAgent) {
      return;
    }

    if (!await _ensureBackendHealthy()) {
      return;
    }

    if (_prompt.trim().isEmpty) {
      _statusMessage = 'Enter a dataset prompt';
      notifyListeners();
      return;
    }

    if (_labelImagesEnabled && _pipelineMode == 'panoptic') {
      final panopticError = _validatePanopticPrompts();
      if (panopticError != null) {
        _statusMessage = panopticError;
        notifyListeners();
        return;
      }
    }

    if (_outputDir == null || _outputDir!.isEmpty) {
      _statusMessage = 'Select an output folder';
      notifyListeners();
      return;
    }

    if (_retrievalSources.isNotEmpty && _selectedRetrievalSourceIds.isEmpty) {
      _statusMessage = 'Select at least one image source';
      notifyListeners();
      return;
    }

    if (needsMiningContactEmail && !_miningContactConfigured) {
      _statusMessage =
          'Save your contact email before downloading from the web';
      notifyListeners();
      return;
    }

    final modelError = validateRequiredModelsForWebDownload(
      labelAfterDownload: _labelImagesEnabled,
    );
    if (modelError != null) {
      _statusMessage = modelError;
      notifyListeners();
      return;
    }

    _isRunningAgent = true;
    _agentStopPending = false;
    _progress = AgentProgress(
      phase: AgentPhase.mining,
      current: 0,
      target: _totalImages,
    );
    _statusMessage = 'Mining images...';
    _redirectEditorIfBlocked();
    notifyListeners();

    try {
      final payload = <String, dynamic>{
        'prompt': _prompt.trim(),
        'total_images': _totalImages,
        'output_dir': _outputDir,
        'label_images': _labelImagesEnabled,
        'engine_config':
            _labelImagesEnabled ? _engineConfig.toJson() : <String, dynamic>{},
      };
      final backends = orderedSelectedRetrievalSourceIds;
      if (backends.isNotEmpty) {
        payload['search_backends'] = backends;
      }
      if (_miningTurboEnabled) {
        payload['mining_turbo'] = true;
      }
      if (_labelImagesEnabled) {
        payload.addAll(_pipelinePayloadExtras());
        if (_pipelineMode == 'panoptic') {
          payload['things_prompt'] = _thingsPrompt.trim();
          payload['stuff_prompt'] = _stuffPrompt.trim();
        }
      }
      final project = _activeProject;
      if (project != null) {
        payload.addAll(project.toPayload());
      }

      await for (final event in _webSocketService.runAgent(payload)) {
        await _handleAgentEvent(event);
        notifyListeners();
      }
    } catch (error) {
      final message = _friendlyAgentError(error);
      if (!await _processManager.isHealthy()) {
        _backendReady = false;
        await _ensureBackendHealthy();
      }
      _progress = AgentProgress(
        phase: AgentPhase.error,
        current: _progress.current,
        target: _totalImages,
        message: message,
      );
      _statusMessage = 'Agent failed: $message';
    } finally {
      _isRunningAgent = false;
      _agentStopPending = false;
      notifyListeners();
    }
  }

  Future<void> stopAgentDownload() async {
    if (!canStopAgentDownload || _agentStopPending) {
      return;
    }

    _agentStopPending = true;
    _statusMessage = 'Stopping downloads...';
    notifyListeners();

    try {
      await _webSocketService.stopAgent();
    } catch (_) {
      // The dedicated agent stream keeps running until the backend stops mining.
    }
  }

  Future<void> stopLabeling() async {
    if (!canStopLabeling || _agentStopPending) {
      return;
    }

    _agentStopPending = true;
    _statusMessage = 'Stopping labeling...';
    notifyListeners();

    try {
      await _webSocketService.stopAgent();
    } catch (_) {
      // Pipeline keeps running until the backend finishes the current image.
    }
  }

  Future<void> runLabelFolder() async {
    if (!_backendReady || _isRunningAgent) {
      return;
    }

    if (_inputFolder == null || _inputFolder!.trim().isEmpty) {
      _statusMessage = 'Enter a folder path with images';
      notifyListeners();
      return;
    }

    if (_pipelineMode == 'panoptic') {
      final panopticError = _validatePanopticPrompts();
      if (panopticError != null) {
        _statusMessage = panopticError;
        notifyListeners();
        return;
      }
    } else if (_prompt.trim().isEmpty) {
      _statusMessage = 'Enter a prompt describing what to label';
      notifyListeners();
      return;
    }

    final needsSam = _pipelineMode != 'detection';
    if (needsSam &&
        (_engineConfig.segmentationModel == null ||
            _engineConfig.segmentationModel == 'none')) {
      _statusMessage = 'Select a segmentation model for $_pipelineMode';
      notifyListeners();
      return;
    }

    final modelError = validateRequiredModelsForLabeling();
    if (modelError != null) {
      _statusMessage = modelError;
      notifyListeners();
      return;
    }

    _isRunningAgent = true;
    _progress = const AgentProgress(
      phase: AgentPhase.labeling,
      current: 0,
      target: 0,
    );
    _statusMessage = 'Loading models...';
    _redirectEditorIfBlocked();
    notifyListeners();

    try {
      final folder = _inputFolder!.trim();
      final pipelinePayload = <String, dynamic>{
        'folder_path': folder,
        ..._pipelinePayloadExtras(),
      };
      if (_activeProject != null) {
        pipelinePayload.addAll(_activeProject!.toPayload());
      } else {
        pipelinePayload['output_dir'] = folder;
      }
      if (!_labelFolderAllImages) {
        pipelinePayload['max_images'] = _labelFolderMaxImages;
      }

      var sawPipelineResult = false;
      await for (final event
          in _webSocketService.runPipeline(pipelinePayload)) {
        if (event['type'] == 'pipeline_result') {
          sawPipelineResult = true;
        }
        await _handlePipelineEvent(event);
        notifyListeners();
      }

      if (!sawPipelineResult &&
          _progress.target > 0 &&
          _progress.current >= _progress.target &&
          _progress.phase == AgentPhase.error &&
          _progress.message == 'Backend connection closed') {
        await _handlePipelineEvent({
          'type': 'pipeline_result',
          'status': 'completed',
          'images_processed': _progress.current,
          'images_skipped': 0,
          if (_activeProject != null) 'project_id': _activeProject!.id,
        });
        notifyListeners();
      }
    } catch (error) {
      _progress = AgentProgress(
        phase: AgentPhase.error,
        current: _progress.current,
        target: _progress.target,
        message: error.toString(),
      );
      _statusMessage = 'Labeling failed: $error';
    } finally {
      _isRunningAgent = false;
      _agentStopPending = false;
      notifyListeners();
    }
  }

  // --- Editor: navigation, annotations, SAM, brush, undo ---

  Future<void> navigateEditor(int delta) async {
    _navigationDirection = delta >= 0 ? 1 : -1;
    final order = _editorNavigationOrder;
    if (order.isEmpty) {
      return;
    }

    final currentPosition = order.indexOf(_selectedImageIndex);
    if (currentPosition < 0) {
      final total = datasetTotalCount;
      final next = (_selectedImageIndex + delta) % total;
      final wrapped = next < 0 ? total - 1 : next;
      await selectDatasetImage(wrapped);
      return;
    }

    var nextPosition = (currentPosition + delta) % order.length;
    if (nextPosition < 0) {
      nextPosition += order.length;
    }
    unawaited(selectDatasetImage(order[nextPosition]));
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

    _annotationLoadGeneration++;
    final loadGeneration = _annotationLoadGeneration;

    final slotImage =
        index < _datasetImageSlots.length ? _datasetImageSlots[index] : null;

    _selectedImageIndex = index;
    _undoStack.clear();
    _redoStack.clear();

    if (slotImage != null && _annotationCache.containsKey(slotImage.fileName)) {
      _annotationsFileName = slotImage.fileName;
      _currentAnnotations =
          _cloneAnnotations(_annotationCache[slotImage.fileName]!);
      _annotationsLoading = false;
    } else {
      _currentAnnotations = [];
      _annotationsFileName = null;
      _annotationsLoading = true;
    }
    notifyListeners();

    if (waitForLoad) {
      await _fetchAnnotationsForSelection(index, loadGeneration);
    } else {
      _queueAnnotationFetch(index, loadGeneration);
    }
    _scheduleAnnotationPrefetch(index);
  }

  void _queueAnnotationFetch(int index, int loadGeneration) {
    _queuedAnnotationFetchIndex = index;
    _queuedAnnotationFetchGeneration = loadGeneration;
    if (!_annotationFetchDraining) {
      unawaited(_drainAnnotationFetchQueue());
    }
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
      if (_queuedAnnotationFetchIndex != null) {
        unawaited(_drainAnnotationFetchQueue());
      }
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
    if (index >= _datasetImageSlots.length ||
        _datasetImageSlots[index] == null) {
      if (_isActiveAnnotationLoad(index, loadGeneration)) {
        _annotationsLoading = false;
        notifyListeners();
      }
      return;
    }

    await _loadAnnotationsForFile(
      index,
      _datasetImageSlots[index]!.fileName,
      loadGeneration,
    );
  }

  bool _isActiveAnnotationLoad(int index, int loadGeneration) {
    return loadGeneration == _annotationLoadGeneration &&
        _selectedImageIndex == index;
  }

  bool _isStillOnImage(String fileName) {
    return currentDatasetImage?.fileName == fileName;
  }

  Future<void> createAnnotationFromBox(List<double> bboxNorm) async {
    if (_editorAnnotationMode != EditorAnnotationMode.bbox) {
      _flashEditorToast('This dataset uses segmentation masks, not boxes');
      return;
    }
    final folder = _activeDatasetDir;
    final image = currentDatasetImage;
    if (folder == null || image == null) {
      return;
    }

    final targetFileName = image.fileName;
    _flashEditorToast('Saving…');
    _pushUndoSnapshot();
    final category = activeCategory;
    try {
      final response = await _webSocketService.createAnnotation(
        datasetPayload: _datasetPayload(),
        fileName: targetFileName,
        label: category.name,
        categoryId: category.id,
        bboxNorm: bboxNorm,
      );
      if (response['type'] == 'error') {
        _undoStack.removeLast();
        _flashEditorToast(response['message'] as String? ?? 'Create failed');
        notifyListeners();
        return;
      }

      final created = LabelAnnotation.fromJson(
        response['annotation'] as Map<String, dynamic>,
      );
      if (_isStillOnImage(targetFileName)) {
        _currentAnnotations = [..._currentAnnotations, created];
        _annotationsFileName = targetFileName;
        _adjustAnnotationCount(1);
        _syncCurrentAnnotationsToCache();
      } else {
        _undoStack.removeLast();
        final cached = _annotationCache[targetFileName] ?? const [];
        _cacheAnnotationsForFile(
          targetFileName,
          [...cached, created],
        );
        _updateLabeledFlagForFile(targetFileName, true);
      }
      _flashEditorToast('Label saved');
      notifyListeners();
    } catch (error) {
      if (_undoStack.isNotEmpty) {
        _undoStack.removeLast();
      }
      _flashEditorToast('Create failed: $error');
      notifyListeners();
    }
  }

  Future<void> createSamMaskAt(Offset point) async {
    if (_editorAnnotationMode != EditorAnnotationMode.segmentation) {
      return;
    }
    if (_samProcessing) {
      return;
    }

    final folder = _activeDatasetDir;
    final image = currentDatasetImage;
    if (folder == null || image == null) {
      _flashEditorToast('Image not ready yet');
      notifyListeners();
      return;
    }

    final targetFileName = image.fileName;
    _flashEditorToast('Saving…');
    _pushUndoSnapshot();
    _pendingSamPoint = point;
    _samProcessing = true;
    notifyListeners();

    final category = activeCategory;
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
        _undoStack.removeLast();
        _flashEditorToast(response['message'] as String? ?? 'SAM failed');
        notifyListeners();
        return;
      }

      final created = (response['annotations'] as List<dynamic>)
          .map((item) => LabelAnnotation.fromJson(item as Map<String, dynamic>))
          .toList();
      if (_isStillOnImage(targetFileName)) {
        _replaceCategoryAnnotations(
          created,
          category.id,
          fileName: targetFileName,
        );
        _syncCurrentAnnotationsToCache();
      } else {
        _undoStack.removeLast();
      }
      final warning = response['warning'] as String?;
      if (warning != null && warning.isNotEmpty) {
        _flashEditorToast(warning);
      } else {
        _flashEditorToast('Mask saved');
      }
      notifyListeners();
    } catch (error) {
      if (_undoStack.isNotEmpty) {
        _undoStack.removeLast();
      }
      _flashEditorToast('SAM failed: $error');
      notifyListeners();
    } finally {
      _samProcessing = false;
      _pendingSamPoint = null;
      notifyListeners();
    }
  }

  void beginStrokeSession() {
    // Groups eraser deletes into one undo step until the stroke ends.
    _strokeSessionActive = true;
    _strokeSessionUndoPushed = false;
  }

  void finishStrokeSession() {
    if (!_strokeSessionActive) {
      return;
    }
    _strokeSessionActive = false;
    _strokeSessionUndoPushed = false;
  }

  Future<bool> commitEraserMask(List<Offset> strokePoints) async {
    if (_editorAnnotationMode != EditorAnnotationMode.segmentation) {
      _flashEditorToast('Eraser brush works in segmentation mode only');
      return false;
    }

    final folder = _activeDatasetDir;
    final image = currentDatasetImage;
    if (folder == null || image == null || strokePoints.length < 2) {
      return false;
    }

    final fileName = image.fileName;
    _pushUndoSnapshot();

    try {
      final response = await _webSocketService.eraseBrushMask(
        datasetPayload: _datasetPayload(),
        fileName: fileName,
        strokes: [
          strokePoints.expand((point) => [point.dx, point.dy]).toList(),
        ],
        brushRadius: _brushRadius,
      );
      if (response['type'] == 'error') {
        throw StateError(response['message'] as String? ?? 'Eraser failed');
      }
      if (!_isStillOnImage(fileName)) {
        if (_undoStack.isNotEmpty) {
          _undoStack.removeLast();
        }
        return false;
      }
      _currentAnnotations = (response['annotations'] as List<dynamic>)
          .map(
            (item) => LabelAnnotation.fromJson(item as Map<String, dynamic>),
          )
          .toList();
      _annotationsFileName = fileName;
      _syncCurrentAnnotationsToCache();
      notifyListeners();
      return true;
    } catch (error) {
      if (_undoStack.isNotEmpty) {
        _undoStack.removeLast();
      }
      _flashEditorToast('Eraser failed: $error');
      notifyListeners();
      return false;
    }
  }

  Future<bool> commitBrushMask(List<Offset> strokePoints) async {
    if (_editorAnnotationMode != EditorAnnotationMode.segmentation) {
      _flashEditorToast('Brush works in segmentation mode only');
      return false;
    }

    final folder = _activeDatasetDir;
    final image = currentDatasetImage;
    if (folder == null || image == null || strokePoints.length < 2) {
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
        strokes: [
          strokePoints.expand((point) => [point.dx, point.dy]).toList(),
        ],
        brushRadius: _brushRadius,
      );
      if (response['type'] == 'error') {
        throw StateError(response['message'] as String? ?? 'Brush failed');
      }
      if (!_isStillOnImage(fileName)) {
        if (_undoStack.isNotEmpty) {
          _undoStack.removeLast();
        }
        _flashEditorToast('Mask saved');
        notifyListeners();
        return true;
      }
      final created = (response['annotations'] as List<dynamic>)
          .map(
            (item) => LabelAnnotation.fromJson(item as Map<String, dynamic>),
          )
          .toList();
      _replaceCategoryAnnotations(
        created,
        category.id,
        fileName: fileName,
      );
      _syncCurrentAnnotationsToCache();
      _flashEditorToast('Mask saved');
      notifyListeners();
      return true;
    } catch (error) {
      if (_undoStack.isNotEmpty) {
        _undoStack.removeLast();
      }
      _flashEditorToast('Brush failed: $error');
      notifyListeners();
      return false;
    }
  }

  Future<void> deleteAnnotationAt(
      Offset point, double width, double height) async {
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
    final folder = _activeDatasetDir;
    if (folder == null) {
      return;
    }

    final targetFileName = currentDatasetImage?.fileName;
    if (targetFileName == null) {
      return;
    }

    final targetId = annotation.id;
    if (_strokeSessionActive) {
      if (!_strokeSessionUndoPushed) {
        _pushUndoSnapshot();
        _strokeSessionUndoPushed = true;
      }
    } else {
      _pushUndoSnapshot();
    }
    try {
      final response = await _webSocketService.deleteAnnotation(
        datasetPayload: _datasetPayload(),
        annotationId: targetId,
      );
      if (response['type'] == 'error') {
        if (_undoStack.isNotEmpty) {
          _undoStack.removeLast();
        }
        _flashEditorToast(response['message'] as String? ?? 'Delete failed');
        notifyListeners();
        return;
      }
      if (!_isStillOnImage(targetFileName)) {
        if (_undoStack.isNotEmpty) {
          _undoStack.removeLast();
        }
        return;
      }
      if (!_currentAnnotations.any((item) => item.id == targetId)) {
        return;
      }

      _currentAnnotations =
          _currentAnnotations.where((item) => item.id != targetId).toList();
      _applyAnnotationCountFromResponse(response);
      _syncCurrentAnnotationsToCache();
      notifyListeners();
    } catch (error) {
      if (_undoStack.isNotEmpty) {
        _undoStack.removeLast();
      }
      _flashEditorToast('Delete failed: $error');
      notifyListeners();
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

    final folder = _activeDatasetDir;
    final image = currentDatasetImage;
    if (folder == null || image == null) {
      return;
    }

    final targetFileName = image.fileName;

    _pushUndoSnapshot();
    _editorBusy = true;
    notifyListeners();
    try {
      final response = await _webSocketService.clearImageAnnotations(
        datasetPayload: _datasetPayload(),
        fileName: targetFileName,
      );
      if (response['type'] == 'error') {
        if (_undoStack.isNotEmpty) {
          _undoStack.removeLast();
        }
        _flashEditorToast(response['message'] as String? ?? 'Clear failed');
        return;
      }
      if (!_isStillOnImage(targetFileName)) {
        if (_undoStack.isNotEmpty) {
          _undoStack.removeLast();
        }
        return;
      }

      final removed = (response['removed_count'] as num?)?.toInt() ?? 0;
      _currentAnnotations = [];
      if (removed > 0) {
        _adjustAnnotationCount(-removed);
      }
      _syncCurrentAnnotationsToCache();
      _flashEditorToast('Image cleared');
      notifyListeners();
    } catch (error) {
      if (_undoStack.isNotEmpty) {
        _undoStack.removeLast();
      }
      _flashEditorToast('Clear failed: $error');
      notifyListeners();
    } finally {
      _editorBusy = false;
      notifyListeners();
    }
  }

  Future<bool> deleteCurrentImage() {
    return deleteDatasetImageAt(_selectedImageIndex);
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
      _gridExplorerOrder = _gridExplorerOrder
          .where((index) => index != deletedIndex)
          .map((index) => index > deletedIndex ? index - 1 : index)
          .toList();
    }

    if (_datasetTotalCount <= 0) {
      _selectedImageIndex = 0;
      _editorReady = false;
      _currentAnnotations = [];
      _annotationsFileName = null;
      _annotationsLoading = false;
      _undoStack.clear();
      _redoStack.clear();
      _notifyDatasetGridChanged();
      return;
    }

    if (wasCurrent) {
      final nextIndex = deletedIndex.clamp(0, _datasetTotalCount - 1);
      _selectedImageIndex = nextIndex;
      _currentAnnotations = [];
      _annotationsFileName = null;
      _annotationsLoading = true;
      _annotationLoadGeneration++;
      _undoStack.clear();
      _redoStack.clear();
    } else if (deletedIndex < _selectedImageIndex) {
      _selectedImageIndex -= 1;
    }

    _notifyDatasetGridChanged();
  }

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
    if (image == null || datasetTotalCount == 0) {
      return false;
    }

    final targetFileName = image.fileName;
    final deletedIndex = datasetIndex;
    final wasCurrent = deletedIndex == _selectedImageIndex;

    final revertSlots = List<DatasetImage?>.from(_datasetImageSlots);
    final revertTotal = _datasetTotalCount;
    final revertSelected = _selectedImageIndex;
    final revertLabeled = _labeledImageCount;
    final revertGridOrder = List<int>.from(_gridExplorerOrder);
    final revertEditorReady = _editorReady;
    final revertAnnotations = _cloneAnnotations(_currentAnnotations);
    final revertAnnotationsFileName = _annotationsFileName;
    final revertAnnotationsLoading = _annotationsLoading;
    final revertUndo = _undoStack.map(_cloneAnnotations).toList();
    final revertRedo = _redoStack.map(_cloneAnnotations).toList();

    _imageDeleteInFlight = true;
    _applyLocalImageDelete(
      deletedIndex: deletedIndex,
      wasCurrent: wasCurrent,
      fileName: targetFileName,
    );
    notifyListeners();

    try {
      final response = await _webSocketService.deleteDatasetImage(
        datasetPayload: _datasetPayload(),
        fileName: targetFileName,
      );
      if (response['type'] == 'error') {
        _datasetImageSlots = revertSlots;
        _datasetTotalCount = revertTotal;
        _selectedImageIndex = revertSelected;
        _labeledImageCount = revertLabeled;
        _gridExplorerOrder = revertGridOrder;
        _editorReady = revertEditorReady;
        _currentAnnotations = revertAnnotations;
        _annotationsFileName = revertAnnotationsFileName;
        _annotationsLoading = revertAnnotationsLoading;
        _undoStack
          ..clear()
          ..addAll(revertUndo);
        _redoStack
          ..clear()
          ..addAll(revertRedo);
        _flashEditorToast(response['message'] as String? ?? 'Delete failed');
        _notifyDatasetGridChanged();
        notifyListeners();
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
          final generation = _annotationLoadGeneration;
          unawaited(
            _fetchAnnotationsForSelection(_selectedImageIndex, generation),
          );
        }
      }
      notifyListeners();
      return true;
    } catch (error) {
      _datasetImageSlots = revertSlots;
      _datasetTotalCount = revertTotal;
      _selectedImageIndex = revertSelected;
      _labeledImageCount = revertLabeled;
      _gridExplorerOrder = revertGridOrder;
      _editorReady = revertEditorReady;
      _currentAnnotations = revertAnnotations;
      _annotationsFileName = revertAnnotationsFileName;
      _annotationsLoading = revertAnnotationsLoading;
      _undoStack
        ..clear()
        ..addAll(revertUndo);
      _redoStack
        ..clear()
        ..addAll(revertRedo);
      _flashEditorToast('Delete failed: $error');
      _notifyDatasetGridChanged();
      notifyListeners();
      return false;
    } finally {
      _imageDeleteInFlight = false;
      notifyListeners();
    }
  }

  Future<void> undoEditor() async {
    if (_undoStack.isEmpty || _editorBusy) {
      if (_undoStack.isEmpty) {
        _flashEditorToast('Nothing to undo');
      }
      return;
    }

    _redoStack.add(_cloneAnnotations(_currentAnnotations));
    final snapshot = _undoStack.removeLast();
    _editorBusy = true;
    notifyListeners();
    try {
      await _restoreAnnotationSnapshot(snapshot);
      _flashEditorToast('Undone');
    } catch (error) {
      _undoStack.add(snapshot);
      if (_redoStack.isNotEmpty) {
        _redoStack.removeLast();
      }
      _flashEditorToast('Undo failed: $error');
    } finally {
      _editorBusy = false;
      notifyListeners();
    }
  }

  Future<void> redoEditor() async {
    if (_redoStack.isEmpty || _editorBusy) {
      if (_redoStack.isEmpty) {
        _flashEditorToast('Nothing to redo');
      }
      return;
    }

    _undoStack.add(_cloneAnnotations(_currentAnnotations));
    final snapshot = _redoStack.removeLast();
    _editorBusy = true;
    notifyListeners();
    try {
      await _restoreAnnotationSnapshot(snapshot);
      _flashEditorToast('Redone');
    } catch (error) {
      _redoStack.add(snapshot);
      if (_undoStack.isNotEmpty) {
        _undoStack.removeLast();
      }
      _flashEditorToast('Redo failed: $error');
    } finally {
      _editorBusy = false;
      notifyListeners();
    }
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
    notifyListeners();

    try {
      final requestPayload = {
        ...payload,
        if (initialFileName != null && initialFileName.trim().isNotEmpty)
          'initial_file_name': initialFileName.trim(),
      };
      final response = await _webSocketService.loadDataset(
        requestPayload,
        offset: 0,
        limit: AppConstants.datasetPageSize,
      );
      if (response['type'] == 'error') {
        _editorReady = false;
        _datasetImageSlots = [];
        _datasetTotalCount = 0;
        final message =
            response['message'] as String? ?? 'Failed to load dataset';
        _statusMessage = message == 'Backend request timed out'
            ? 'Dataset saved, but loading the editor timed out. Try opening the project again.'
            : message;
        return;
      }

      final batch = (response['images'] as List<dynamic>)
          .map((item) => DatasetImage.fromJson(item as Map<String, dynamic>))
          .toList();
      _datasetTotalCount =
          (response['total_images'] as num?)?.toInt() ?? batch.length;
      _labeledImageCount = (response['labeled_count'] as num?)?.toInt() ?? 0;
      _datasetImageSlots =
          List<DatasetImage?>.filled(_datasetTotalCount, null, growable: true);
      _applyDatasetPage(0, batch);

      final categories = (response['categories'] as List<dynamic>? ?? const [])
          .map((item) => EditorCategory.fromJson(item as Map<String, dynamic>))
          .toList();
      _editorCategories = categories;
      _activeCategoryIndex = 0;
      _editorReady = _datasetTotalCount > 0;
      _applyAnnotationMode(response['annotation_mode'] as String?);
      _applyLoadedExportFormats(
        (response['export_formats'] as List<dynamic>? ?? const [])
            .map((item) => item.toString())
            .toList(),
      );
      _applyExistingExportFormats(
        (response['existing_export_formats'] as List<dynamic>? ?? const [])
            .map((item) => item.toString())
            .toList(),
      );
      _applyAnnotationCount(
        (response['annotation_count'] as num?)?.toInt() ??
            ((response['has_labels'] == true) ? 1 : 0),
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

      final migrated = response['migrated_annotations'] == true;
      if (migrated) {
        _flashEditorToast('Moved annotations.json to private project storage');
      } else {
        _statusMessage = null;
      }
    } catch (error) {
      _editorReady = false;
      _datasetImageSlots = [];
      _datasetTotalCount = 0;
      _statusMessage = 'Editor load failed: $error';
    } finally {
      _editorDatasetLoading = false;
      notifyListeners();
    }
  }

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
    return end > offset;
  }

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
        _notifyDatasetGridChanged();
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
    if (_isDatasetPageLoaded(offset)) {
      return;
    }

    final response = await _webSocketService.loadDataset(
      payload,
      offset: offset,
      limit: AppConstants.datasetPageSize,
    );
    if (response['type'] != 'dataset_loaded') {
      return;
    }

    final batch = (response['images'] as List<dynamic>? ?? const [])
        .map((item) => DatasetImage.fromJson(item as Map<String, dynamic>))
        .toList();
    if (batch.isEmpty) {
      return;
    }

    _applyDatasetPage(offset, batch);
  }

  Future<void> _ensureDatasetIndexLoaded(int index) async {
    if (index < 0 || index >= _datasetTotalCount) {
      return;
    }
    if (index < _datasetImageSlots.length &&
        _datasetImageSlots[index] != null) {
      return;
    }

    final pageStart =
        (index ~/ AppConstants.datasetPageSize) * AppConstants.datasetPageSize;
    await _loadDatasetPage(_datasetPayload(), pageStart);
  }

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

  void _updateLabeledFlagForFile(String fileName, bool labeled) {
    for (var slot = 0; slot < _datasetImageSlots.length; slot++) {
      final image = _datasetImageSlots[slot];
      if (image?.fileName != fileName) {
        continue;
      }
      if (image!.labeled == labeled) {
        return;
      }
      _datasetImageSlots[slot] = image.copyWith(labeled: labeled);
      if (labeled) {
        _labeledImageCount++;
      } else {
        _labeledImageCount =
            (_labeledImageCount - 1).clamp(0, datasetTotalCount);
      }
      return;
    }
  }

  void _updateImageDimensions(int index, int width, int height) {
    if (index < 0 || index >= _datasetImageSlots.length) {
      return;
    }
    final image = _datasetImageSlots[index];
    if (image == null || (image.width == width && image.height == height)) {
      return;
    }
    _datasetImageSlots[index] = image.copyWith(
      width: width,
      height: height,
    );
  }

  Future<void> _handleAgentEvent(Map<String, dynamic> event) async {
    final type = event['type'] as String?;
    if (type == 'error') {
      _progress = AgentProgress(
        phase: AgentPhase.error,
        current: _progress.current,
        target: _totalImages,
        message: event['message'] as String?,
      );
      _statusMessage = null;
      return;
    }

    if (type == 'agent_progress') {
      final phaseName = event['phase'] as String? ?? 'mining';
      final phase = switch (phaseName) {
        'labeling' => AgentPhase.labeling,
        'mining' => AgentPhase.mining,
        _ => AgentPhase.mining,
      };
      _progress = AgentProgress(
        phase: phase,
        current: (event['current'] as num?)?.toInt() ?? 0,
        target: (event['target'] as num?)?.toInt() ?? _totalImages,
        detail: (event['detail'] as String?)?.trim().isNotEmpty == true
            ? event['detail'] as String?
            : event['file_name'] as String?,
      );
      _statusMessage = null;
      return;
    }

    if (type == 'agent_result') {
      final resultStatus = event['status'] as String? ?? 'completed';
      if (resultStatus == 'cancelled') {
        _progress = AgentProgress(
          phase: AgentPhase.completed,
          current: _progress.current,
          target: _progress.target,
          detail: event['message'] as String? ?? 'Labeling stopped',
        );
        _statusMessage =
            event['message'] as String? ?? 'Labeling stopped before completion';
        _agentStopPending = false;
        return;
      }

      _progress = AgentProgress(
        phase: AgentPhase.completed,
        current: _totalImages,
        target: _totalImages,
      );
      final warning = event['warning'] as String?;
      _statusMessage = warning ??
          (_labelImagesEnabled
              ? 'Dataset ready in $_outputDir'
              : 'Downloaded ${(event['verified_images'] as num?)?.toInt() ?? _progress.current} images to $_outputDir');
      unawaited(_openEditorAfterAgent(event));
      return;
    }
  }

  Future<void> _openEditorAfterAgent(Map<String, dynamic> event) async {
    try {
      final projectId = event['project_id'] as String?;
      if (projectId != null && _activeProject?.id == projectId) {
        _workspace = AppWorkspace.editor;
        _statusMessage = null;
        await refreshProjects();
        final refreshed = _projects.firstWhere(
          (item) => item.id == projectId,
          orElse: () => _activeProject!,
        );
        _activeProject = refreshed;
        await _loadEditorDataset(
          refreshed.toPayload(),
          initialFileName: event['first_labeled_file_name'] as String?,
        );
        return;
      }
      if (_outputDir != null) {
        final payload = <String, dynamic>{'output_dir': _outputDir!};
        final nestedImages = '$_outputDir/images';
        if (Directory(nestedImages).existsSync()) {
          payload['images_dir'] = nestedImages;
        }
        _editorFolder = _outputDir;
        _workspace = AppWorkspace.editor;
        await _loadEditorDataset(
          payload,
          initialFileName: event['first_labeled_file_name'] as String?,
        );
      }
    } catch (error) {
      _statusMessage = 'Dataset saved, but opening the editor failed: $error';
    } finally {
      notifyListeners();
    }
  }

  Future<void> _handlePipelineEvent(Map<String, dynamic> event) async {
    final type = event['type'] as String?;
    if (type == 'error') {
      _progress = AgentProgress(
        phase: AgentPhase.error,
        current: _progress.current,
        target: _progress.target,
        message: event['message'] as String?,
      );
      _statusMessage = null;
      return;
    }

    if (type == 'pipeline_progress') {
      _progress = AgentProgress(
        phase: AgentPhase.labeling,
        current: (event['current'] as num?)?.toInt() ?? 0,
        target: (event['target'] as num?)?.toInt() ?? 0,
        detail: (event['detail'] as String?)?.trim().isNotEmpty == true
            ? event['detail'] as String?
            : event['file_name'] as String?,
      );
      _statusMessage = null;
      return;
    }

    if (type == 'pipeline_result') {
      final status = event['status'] as String? ?? 'completed';
      final total =
          (event['images_processed'] as num?)?.toInt() ?? _progress.target;
      final skipped = (event['images_skipped'] as num?)?.toInt() ?? 0;
      final resultMessage = event['message'] as String?;

      if (status == 'cancelled') {
        _progress = AgentProgress(
          phase: AgentPhase.completed,
          current: total,
          target: _progress.target,
          detail: resultMessage ?? 'Labeling stopped',
        );
        _statusMessage = resultMessage ??
            (total > 0
                ? 'Labeling stopped after $total images'
                : 'Labeling stopped');
        _agentStopPending = false;
        if (total > 0) {
          unawaited(_syncEditorAfterPipeline(event));
        }
        return;
      }

      _progress = AgentProgress(
        phase: AgentPhase.completed,
        current: total,
        target: total,
        detail: resultMessage ?? 'Labels saved',
      );
      final projectId = event['project_id'] as String?;
      if (projectId != null && _activeProject?.id == projectId) {
        _statusMessage = resultMessage ??
            (skipped > 0
                ? 'Labeled $total images ($skipped already had labels)'
                : 'Labels saved to project ${_activeProject!.name}');
        if (total > 0) {
          _workspace = AppWorkspace.editor;
          unawaited(_syncEditorAfterPipeline(event));
        }
      } else if (_inputFolder != null) {
        _statusMessage = resultMessage ??
            (skipped > 0
                ? 'Labeled $total images ($skipped already had labels)'
                : 'Labels created in $_inputFolder');
        if (total > 0) {
          _editorFolder = _inputFolder;
          _workspace = AppWorkspace.editor;
          unawaited(_syncEditorAfterPipeline(event));
        }
      }
      return;
    }
  }

  int _pipelineImagesProcessed(Map<String, dynamic> event) {
    final processed = event['images_processed'] ?? event['current'];
    if (processed is num) {
      return processed.toInt();
    }
    return 0;
  }

  Future<void> _syncEditorAfterPipeline(Map<String, dynamic> event) async {
    final done = _pipelineImagesProcessed(event);
    if (done <= 0) {
      return;
    }

    final initialFileName = event['first_labeled_file_name'] as String?;
    try {
      final projectId = event['project_id'] as String?;
      if (projectId != null && _activeProject?.id == projectId) {
        await refreshProjects();
        final refreshed = _projects.firstWhere(
          (item) => item.id == projectId,
          orElse: () => _activeProject!,
        );
        _activeProject = refreshed;
        await _loadEditorDataset(
          refreshed.toPayload(),
          initialFileName: initialFileName,
        );
        _patchActiveProjectStatsFromEditor();
        return;
      }

      final folder = _inputFolder;
      if (folder != null) {
        await _loadEditorDataset(
          {'output_dir': folder},
          initialFileName: initialFileName,
        );
      }
    } catch (error) {
      _statusMessage = 'Labels saved, but editor reload failed: $error';
      notifyListeners();
    }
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

      final categories = (response['categories'] as List<dynamic>? ?? const [])
          .map((item) => EditorCategory.fromJson(item as Map<String, dynamic>))
          .toList();
      _editorCategories = categories;
      _activeCategoryIndex = categories.isEmpty
          ? 0
          : _activeCategoryIndex.clamp(0, categories.length - 1);
      _applyAnnotationCount(
        (response['annotation_count'] as num?)?.toInt() ?? _annotationCount,
      );
      final labeledCount = response['labeled_count'];
      if (labeledCount is num) {
        _labeledImageCount = labeledCount.toInt();
      }
      notifyListeners();

      if (_editorReady && currentDatasetImage != null) {
        final index = _selectedImageIndex;
        final generation = ++_annotationLoadGeneration;
        await _loadAnnotationsForFile(
          index,
          currentDatasetImage!.fileName,
          generation,
        );
      }
    } catch (_) {
      // Keep current editor state if a background refresh fails.
    }
  }

  Future<void> _loadAnnotationsForFile(
    int index,
    String fileName,
    int loadGeneration,
  ) async {
    if (!_isActiveAnnotationLoad(index, loadGeneration)) {
      return;
    }

    if (_annotationCache.containsKey(fileName)) {
      _applyLoadedAnnotations(
        fileName: fileName,
        annotations: _annotationCache[fileName]!,
        index: index,
        loadGeneration: loadGeneration,
      );
      return;
    }

    if (!_isActiveAnnotationLoad(index, loadGeneration)) {
      return;
    }

    _annotationsLoading = true;
    notifyListeners();

    try {
      if (!_isActiveAnnotationLoad(index, loadGeneration)) {
        return;
      }
      final response = await _webSocketService.getImageAnnotations(
        _datasetPayload({'file_name': fileName}),
      );
      if (!_isActiveAnnotationLoad(index, loadGeneration)) {
        return;
      }
      if (currentDatasetImage?.fileName != fileName) {
        return;
      }
      final responseFileName = response['file_name'] as String?;
      if (response['type'] == 'image_annotations' &&
          responseFileName != null &&
          responseFileName != fileName) {
        return;
      }
      if (response['type'] == 'error') {
        _statusMessage =
            response['message'] as String? ?? 'Failed to load annotations';
        _applyLoadedAnnotations(
          fileName: fileName,
          annotations: const [],
          index: index,
          loadGeneration: loadGeneration,
        );
        return;
      }

      final width = (response['width'] as num?)?.toInt();
      final height = (response['height'] as num?)?.toInt();
      if (width != null && height != null) {
        _updateImageDimensions(index, width, height);
      }
      final annotations = _parseAnnotationsList(
        response['annotations'] as List<dynamic>? ?? const [],
      );
      _cacheAnnotationsForFile(fileName, annotations);
      _updateLabeledFlagForFile(fileName, annotations.isNotEmpty);
      _applyLoadedAnnotations(
        fileName: fileName,
        annotations: annotations,
        index: index,
        loadGeneration: loadGeneration,
      );
    } finally {
      if (_isActiveAnnotationLoad(index, loadGeneration)) {
        _annotationsLoading = false;
        notifyListeners();
      }
    }
  }

  void _applyLoadedAnnotations({
    required String fileName,
    required List<LabelAnnotation> annotations,
    required int index,
    required int loadGeneration,
  }) {
    if (!_isActiveAnnotationLoad(index, loadGeneration)) {
      return;
    }
    if (currentDatasetImage?.fileName != fileName) {
      return;
    }
    _annotationsFileName = fileName;
    _currentAnnotations = _cloneAnnotations(annotations);
    _annotationsLoading = false;
    notifyListeners();
    _scheduleAnnotationPrefetch(index);
  }

  void _scheduleAnnotationPrefetch(int centerIndex) {
    _annotationPrefetchTimer?.cancel();
    _annotationPrefetchTimer = Timer(
      const Duration(milliseconds: 120),
      () => unawaited(_prefetchAnnotationWindow(centerIndex)),
    );
  }

  Future<void> _prefetchAnnotationWindow(int centerIndex) async {
    if (!_backendReady || _annotationPrefetchRunning) {
      return;
    }
    _annotationPrefetchRunning = true;
    try {
      final indices = _prefetchIndicesAround(centerIndex);
      final pending = <MapEntry<int, String>>[];
      for (final index in indices) {
        if (index < 0 || index >= datasetTotalCount) {
          continue;
        }
        await _ensureDatasetIndexLoaded(index);
        if (index >= _datasetImageSlots.length) {
          continue;
        }
        final image = _datasetImageSlots[index];
        if (image == null) {
          continue;
        }
        final fileName = image.fileName;
        if (_annotationCache.containsKey(fileName) ||
            _annotationPrefetchInFlight.contains(fileName)) {
          continue;
        }
        pending.add(MapEntry(index, fileName));
      }

      for (var start = 0; start < pending.length; start += _prefetchBatchSize) {
        final chunk = pending.skip(start).take(_prefetchBatchSize).toList();
        await _prefetchAnnotationBatch(chunk);
      }
    } finally {
      _annotationPrefetchRunning = false;
    }
  }

  List<int> _prefetchIndicesAround(int centerIndex) {
    final order = _editorNavigationOrder;
    final indices = <int>[];
    if (order.isEmpty || order.length != datasetTotalCount) {
      for (var step = 1; step <= _prefetchAhead; step++) {
        indices.add(centerIndex + _navigationDirection * step);
      }
      for (var step = 1; step <= _prefetchBehind; step++) {
        indices.add(centerIndex - _navigationDirection * step);
      }
      return indices;
    }

    final position = order.indexOf(centerIndex);
    if (position < 0) {
      return indices;
    }
    for (var step = 1; step <= _prefetchAhead; step++) {
      final next = position + _navigationDirection * step;
      if (next >= 0 && next < order.length) {
        indices.add(order[next]);
      }
    }
    for (var step = 1; step <= _prefetchBehind; step++) {
      final previous = position - _navigationDirection * step;
      if (previous >= 0 && previous < order.length) {
        indices.add(order[previous]);
      }
    }
    return indices;
  }

  Future<void> _prefetchAnnotationBatch(
    List<MapEntry<int, String>> entries,
  ) async {
    if (entries.isEmpty || !_backendReady) {
      return;
    }

    for (final entry in entries) {
      _annotationPrefetchInFlight.add(entry.value);
    }

    try {
      final response = await _webSocketService.getImageAnnotationsBatch(
        _datasetPayload({
          'file_names': entries.map((entry) => entry.value).toList(),
        }),
      );
      if (response['type'] == 'error') {
        return;
      }
      final indexByFileName = {
        for (final entry in entries) entry.value: entry.key,
      };
      final images = response['images'] as List<dynamic>? ?? const [];
      for (final raw in images) {
        if (raw is! Map<String, dynamic>) {
          continue;
        }
        if (raw['type'] == 'error') {
          continue;
        }
        final fileName = raw['file_name'] as String?;
        if (fileName == null) {
          continue;
        }
        final index = indexByFileName[fileName];
        if (index == null) {
          continue;
        }
        final width = (raw['width'] as num?)?.toInt();
        final height = (raw['height'] as num?)?.toInt();
        if (width != null && height != null) {
          _updateImageDimensions(index, width, height);
        }
        final annotations = _parseAnnotationsList(
          raw['annotations'] as List<dynamic>? ?? const [],
        );
        _cacheAnnotationsForFile(fileName, annotations);
        _updateLabeledFlagForFile(fileName, annotations.isNotEmpty);
      }
    } finally {
      for (final entry in entries) {
        _annotationPrefetchInFlight.remove(entry.value);
      }
    }
  }

  List<LabelAnnotation> _parseAnnotationsList(List<dynamic> raw) {
    return raw
        .map((item) => LabelAnnotation.fromJson(item as Map<String, dynamic>))
        .toList();
  }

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
    );
  }

  Future<void> _restoreAnnotationSnapshot(
      List<LabelAnnotation> snapshot) async {
    // Single backend call replaces all annotations for the current image.
    final folder = _activeDatasetDir;
    final image = currentDatasetImage;
    if (folder == null || image == null) {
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

    _currentAnnotations = (response['annotations'] as List<dynamic>)
        .map((item) => LabelAnnotation.fromJson(item as Map<String, dynamic>))
        .toList();
    _annotationsFileName = image.fileName;
    _applyAnnotationCountFromResponse(response);
    _syncCurrentAnnotationsToCache();
  }

  Map<String, dynamic> _annotationSnapshotPayload(LabelAnnotation item) {
    return {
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
  }

  void _adjustAnnotationCount(int delta) {
    _applyAnnotationCount(_annotationCount + delta);
  }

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
    if (!hadCategory && hasCategory) {
      _adjustAnnotationCount(1);
    } else if (hadCategory && !hasCategory) {
      _adjustAnnotationCount(-1);
    }
    _annotationsFileName = fileName;
    _currentAnnotations = [
      ..._currentAnnotations.where((item) => item.categoryId != categoryId),
      ...incoming,
    ];
  }

  void _pushUndoSnapshot() {
    // Deep-copy current annotations; capped stack size prevents unbounded memory.
    _undoStack.add(_cloneAnnotations(_currentAnnotations));
    if (_undoStack.length > _undoMax) {
      _undoStack.removeAt(0);
    }
    _redoStack.clear();
  }

  List<LabelAnnotation> _cloneAnnotations(List<LabelAnnotation> source) {
    return source
        .map(
          (item) => LabelAnnotation(
            id: item.id,
            categoryId: item.categoryId,
            label: item.label,
            bboxNorm: List<double>.from(item.bboxNorm),
            polygonNorm: List<double>.from(item.polygonNorm),
            polygonParts: item.polygonParts
                .map((part) => List<double>.from(part))
                .toList(),
          ),
        )
        .toList();
  }

  void _flashEditorToast(String message) {
    _editorToastTimer?.cancel();
    _editorToastMessage = message;
    _editorToastTimer = Timer(_editorToastDuration, () {
      if (_editorToastMessage != message) {
        return;
      }
      _editorToastMessage = null;
      notifyListeners();
    });
    notifyListeners();
  }

  Future<void> _syncEngineConfig() async {
    if (!_backendReady) {
      return;
    }
    try {
      await _webSocketService.updateEngineConfig(_engineConfig.toJson());
    } catch (error) {
      _statusMessage = 'Engine config sync failed: $error';
      notifyListeners();
    }
  }

  @override
  void dispose() {
    _editorToastTimer?.cancel();
    brushRadiusLive.dispose();
    _webSocketService.dispose();
    super.dispose();
  }
}

// --- Bootstrap controller: runtime installation and initial backend start ---

class AppBootstrapUpdate {
  const AppBootstrapUpdate({
    required this.message,
    this.progress,
    this.isFirstTimeSetup = false,
  });

  final String message;
  final double? progress;
  final bool isFirstTimeSetup;
}

typedef AppBootstrapUpdateCallback = void Function(AppBootstrapUpdate update);

/// Coordinates runtime installation and the initial backend connection.
class AppBootstrapController {
  const AppBootstrapController({
    required BackendProcessManager processManager,
    required BackendWebSocketService webSocketService,
    required RuntimeBootstrapService runtimeBootstrap,
  })  : _processManager = processManager,
        _webSocketService = webSocketService,
        _runtimeBootstrap = runtimeBootstrap;

  final BackendProcessManager _processManager;
  final BackendWebSocketService _webSocketService;
  final RuntimeBootstrapService _runtimeBootstrap;

  Future<EngineConfig> start({
    required EngineConfig engineConfig,
    required AppBootstrapUpdateCallback onUpdate,
  }) async {
    var result = engineConfig;
    final installRoot = ProjectPaths.projectRoot();
    if (ProjectPaths.isThinReleaseInstall(installRoot)) {
      final manifest = await _runtimeBootstrap.loadManifest();
      final needsRuntimeInstall =
          !(await _runtimeBootstrap.isRuntimeReady(manifest));
      onUpdate(
        AppBootstrapUpdate(
          message: needsRuntimeInstall
              ? 'Setting up AUTOLABEL...'
              : 'Starting backend...',
          isFirstTimeSetup: needsRuntimeInstall,
        ),
      );
      if (needsRuntimeInstall) {
        final installed = await _runtimeBootstrap.ensureRuntime(
          onProgress: ({required message, progress}) {
            onUpdate(
              AppBootstrapUpdate(
                message: message,
                progress: progress,
                isFirstTimeSetup: true,
              ),
            );
          },
        );
        result = result.copyWith(device: installed.device);
      }
    }

    onUpdate(const AppBootstrapUpdate(message: 'Starting backend...'));
    await _processManager.start();
    await _webSocketService.connect();
    return result;
  }

  String failureMessage(Object error) {
    final installRoot = ProjectPaths.projectRoot();
    final logHint = ProjectPaths.userFacingLogHint(installRoot);
    return 'Could not start AUTOLABEL: $error\nSee log: $logHint';
  }
}
