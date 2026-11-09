// Global application state (Provider).
//
// The state lives in this class; behavior is grouped by domain in the
// `app_state_*.dart` part files as extensions on [AppStateProvider]:
//
// - backend:     bootstrap, reconnect, shutdown, workspace switching
// - models:      Models tab install status and required-model checks
// - create:      prompts, image sources, web agent, folder labeling
// - projects:    project list and CRUD
// - export:      export formats and syncing labels to disk
// - dataset:     editor dataset paging, grid explorer, image deletion
// - editor:      tools, categories, image selection, toasts
// - annotations: create/SAM/brush/eraser, undo/redo, cache and prefetch
//
// See `docs/CODEBASE.md` for a full responsibility map.

import 'dart:async';
import 'dart:collection';
import 'dart:io';
import 'dart:ui';

import 'package:autolabel/core/category_colors.dart';
import 'package:autolabel/core/constants.dart';
import 'package:autolabel/core/prompt_text.dart';
import 'package:autolabel/models/agent_progress.dart';
import 'package:autolabel/models/app_workspace.dart';
import 'package:autolabel/models/autolabel_project.dart';
import 'package:autolabel/models/dataset_image.dart';
import 'package:autolabel/models/dataset_image_source.dart';
import 'package:autolabel/models/editor_category.dart';
import 'package:autolabel/models/engine_config.dart';
import 'package:autolabel/models/grid_explorer_sort.dart';
import 'package:autolabel/models/label_annotation.dart';
import 'package:autolabel/models/model_install_status.dart';
import 'package:autolabel/models/retrieval_source.dart';
import 'package:autolabel/providers/app_bootstrap_controller.dart';
import 'package:autolabel/services/backend_process_manager.dart';
import 'package:autolabel/services/runtime_bootstrap_service.dart';
import 'package:autolabel/services/websocket_service.dart';
import 'package:autolabel/ui/widgets/project_cover_image.dart';
import 'package:autolabel/utils/annotation_hit_test.dart';
import 'package:flutter/foundation.dart';

part 'app_state_annotations.dart';
part 'app_state_backend.dart';
part 'app_state_create.dart';
part 'app_state_dataset.dart';
part 'app_state_editor.dart';
part 'app_state_export.dart';
part 'app_state_models.dart';
part 'app_state_projects.dart';

const _undoMax = 50;
const _annotationCacheMax = 128;
const _prefetchAhead = 10;
const _prefetchBehind = 2;
const _prefetchBatchSize = 8;
const _editorToastDuration = Duration(milliseconds: 3500);

class AppStateProvider extends ChangeNotifier {
  AppStateProvider({
    BackendProcessManager? processManager,
    BackendWebSocketService? webSocketService,
    RuntimeBootstrapService? runtimeBootstrap,
  })  : _processManager = processManager ?? BackendProcessManager(),
        _webSocketService = webSocketService ?? BackendWebSocketService() {
    _bootstrapController = AppBootstrapController(
      processManager: _processManager,
      webSocketService: _webSocketService,
      runtimeBootstrap: runtimeBootstrap ?? RuntimeBootstrapService(),
    );
  }

  final BackendProcessManager _processManager;
  final BackendWebSocketService _webSocketService;
  late final AppBootstrapController _bootstrapController;

  // --- Backend and agent run ---
  bool _initializing = true;
  bool _bootstrapIsFirstTimeSetup = false;
  double? _bootstrapProgress;
  bool _backendReady = false;
  bool _isRunningAgent = false;
  bool _agentStopPending = false;
  String? _statusMessage;
  AgentProgress _progress = const AgentProgress(
    phase: AgentPhase.idle,
    current: 0,
    target: 0,
  );
  AppWorkspace _workspace = AppWorkspace.projects;

  // --- Create tab ---
  EngineConfig _engineConfig = const EngineConfig(
    detectionModel: 'florence-2-base',
    segmentationModel: 'sam2-small',
  );
  String _pipelineMode = 'instance';
  String _prompt = '';
  String _thingsPrompt = '';
  String _stuffPrompt = '';
  int _totalImages = 10;
  bool _labelFolderAllImages = true;
  int _labelFolderMaxImages = 50;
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

  // --- Models tab ---
  final Map<String, ModelInstallStatus> _modelInstallStatus = {};
  final Set<String> _modelDownloadsInFlight = {};
  String? _modelsCheckpointsDir;
  String? _modelsHfCacheDir;
  int _modelsInstalledCount = 0;
  int _modelsTotalSizeBytes = 0;
  String? _modelStatusError;

  // --- Projects ---
  AutolabelProject? _activeProject;
  List<AutolabelProject> _projects = [];
  bool _projectsLoading = false;

  // --- Export ---
  List<String> _exportFormats = const [];
  List<String> _existingExportFormats = [];
  bool _syncingExports = false;
  bool _hasExportedLabels = false;
  int _annotationCount = 0;

  // --- Editor dataset ---
  String? _editorFolder;
  bool _editorReady = false;
  bool _editorDatasetLoading = false;
  List<DatasetImage?> _datasetImageSlots = [];
  int _datasetTotalCount = 0;
  int _labeledImageCount = 0;
  int _selectedImageIndex = 0;
  int _navigationDirection = 1;
  GridExplorerSort _gridExplorerSort = GridExplorerSort.natural;
  List<int> _gridExplorerOrder = [];
  double _gridExplorerScrollOffset = 0;
  final Map<int, Future<void>> _pageLoadFutures = {};
  final List<int> _gridPageQueue = [];
  final Set<int> _gridPageQueueSet = {};
  bool _drainingGridPages = false;
  bool _imageDeleteInFlight = false;

  // --- Editor tools and categories ---
  List<EditorCategory> _editorCategories = const [
    EditorCategory(id: 1, name: 'object'),
  ];
  int _activeCategoryIndex = 0;
  EditorAnnotationMode _editorAnnotationMode = EditorAnnotationMode.bbox;
  EditorInteractionTool _interactionTool = EditorInteractionTool.drawBox;
  int _brushRadius = 18;
  final ValueNotifier<int> brushRadiusLive = ValueNotifier<int>(18);
  String? _editorToastMessage;
  Timer? _editorToastTimer;

  // --- Annotations of the selected image ---
  List<LabelAnnotation> _currentAnnotations = [];
  String? _annotationsFileName;
  bool _annotationsLoading = false;
  int _annotationLoadGeneration = 0;
  int? _queuedAnnotationFetchIndex;
  int? _queuedAnnotationFetchGeneration;
  bool _annotationFetchDraining = false;
  final LinkedHashMap<String, List<LabelAnnotation>> _annotationCache =
      LinkedHashMap<String, List<LabelAnnotation>>();
  final Set<String> _annotationPrefetchInFlight = {};
  Timer? _annotationPrefetchTimer;
  bool _annotationPrefetchRunning = false;
  bool _samProcessing = false;
  Offset? _pendingSamPoint;
  bool _strokeSessionActive = false;

  /// One undo snapshot per eraser stroke session (first delete in session).
  bool _strokeSessionUndoPushed = false;

  /// Blocks concurrent undo/redo while a restore is in flight.
  bool _editorBusy = false;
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

  /// [notifyListeners] is protected, so the part-file extensions go through this.
  void _notify() => notifyListeners();

  void _setStatus(String? message) {
    _statusMessage = message;
    notifyListeners();
  }

  @override
  void dispose() {
    _editorToastTimer?.cancel();
    _annotationPrefetchTimer?.cancel();
    brushRadiusLive.dispose();
    _webSocketService.dispose();
    super.dispose();
  }
}
