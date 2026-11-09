part of 'app_state_provider.dart';

/// Create tab: prompts, image sources, web agent and folder labeling.
extension AppStateCreate on AppStateProvider {
  /// SAM 2 variant used for editor point clicks (SAM 3.1 is Create-only).
  String get editorSegmentationModel {
    final model = _engineConfig.segmentationModel;
    return model != null && model.startsWith('sam2') ? model : 'sam2-small';
  }

  Map<String, dynamic> get _editorEngineConfigJson => _engineConfig
      .copyWith(segmentationModel: editorSegmentationModel)
      .toJson();

  List<String> get availablePipelineModes {
    final project = _activeProject;
    return project != null
        ? [project.pipelineMode]
        : List<String>.from(AppConstants.pipelineModes);
  }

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

  /// Wikimedia requires a contact email; unknown sources are assumed to.
  bool get needsMiningContactEmail =>
      usesWebSource &&
      (_retrievalSources.isEmpty ||
          orderedSelectedRetrievalSourceIds.contains('wikimedia'));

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
    } catch (_) {
      _miningContactConfigured = false;
      _miningContactEmail = '';
    }
    _notify();
  }

  /// Returns an error message, or null when the email was saved.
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
      _notify();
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
    _notify();
  }

  // --- Retrieval sources ---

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
              (item) =>
                  RetrievalSourceOption.fromJson(item as Map<String, dynamic>),
            )
            .toList(),
      );
      _retrievalSourcesMessage = response['message'] as String?;

      final ids = _retrievalSources.map((source) => source.id).toSet();
      if (ids.length != 1) {
        _selectedRetrievalSourceIds.removeWhere((id) => !ids.contains(id));
      }
      if (ids.length == 1 || _selectedRetrievalSourceIds.isEmpty) {
        _selectedRetrievalSourceIds
          ..clear()
          ..addAll(ids);
      }
    } catch (error) {
      _retrievalSources = [];
      _retrievalSourcesMessage = 'Could not load retrieval sources: $error';
    }
    _notify();
  }

  bool get _canPickRetrievalSources => _retrievalSources.length > 1;

  void toggleRetrievalSource(String sourceId) {
    if (!_canPickRetrievalSources) {
      return;
    }
    if (!_selectedRetrievalSourceIds.contains(sourceId)) {
      _selectedRetrievalSourceIds.add(sourceId);
    } else if (_selectedRetrievalSourceIds.length > 1) {
      _selectedRetrievalSourceIds.remove(sourceId);
    } else {
      return;
    }
    _notify();
  }

  void selectAllRetrievalSources() {
    if (!_canPickRetrievalSources) {
      return;
    }
    _selectedRetrievalSourceIds
      ..clear()
      ..addAll(_retrievalSources.map((source) => source.id));
    _notify();
  }

  void clearRetrievalSources() {
    if (!_canPickRetrievalSources) {
      return;
    }
    _selectedRetrievalSourceIds.clear();
    _notify();
  }

  /// [newIndex] follows `ReorderableListView` semantics (pre-removal index).
  void reorderRetrievalSources(int oldIndex, int newIndex) {
    if (!_canPickRetrievalSources) {
      return;
    }
    final updated = List<RetrievalSourceOption>.from(_retrievalSources);
    final item = updated.removeAt(oldIndex);
    updated.insert(oldIndex < newIndex ? newIndex - 1 : newIndex, item);
    _retrievalSources = updated;
    _notify();
  }

  /// Keeps the user's ordering for known sources; new ones go last.
  List<RetrievalSourceOption> _mergeRetrievalSourceOrder(
    List<RetrievalSourceOption> incoming,
  ) {
    if (_retrievalSources.isEmpty || incoming.isEmpty) {
      return incoming;
    }
    final byId = {for (final source in incoming) source.id: source};
    return [
      for (final existing in _retrievalSources)
        if (byId.remove(existing.id) case final source?) source,
      ...byId.values,
    ];
  }

  // --- Settings ---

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
    if (allowed.isEmpty || allowed.contains(_pipelineMode)) {
      return;
    }
    _pipelineMode = allowed.first;
    _exportFormats =
        AppConstants.defaultExportFormatsForPipelineMode(_pipelineMode);
  }

  void setSegmentationModel(String value) {
    _engineConfig = _engineConfig.copyWith(
      segmentationModel: value == 'none' ? null : value,
    );
    _syncEngineConfig();
    if (!_isRunningAgent && _editorReady && _segmentationMode) {
      unawaited(_preloadSamModel());
    }
    _notify();
  }

  void setDetectionModel(String value) {
    if (!AppConstants.detectionModels.contains(value)) {
      return;
    }
    _engineConfig = _engineConfig.copyWith(detectionModel: value);
    _syncEngineConfig();
    _notify();
  }

  void setPrompt(String value) {
    _prompt = value;
    _notify();
  }

  void setThingsPrompt(String value) {
    _thingsPrompt = value;
    _notify();
  }

  void setStuffPrompt(String value) {
    _stuffPrompt = value;
    _notify();
  }

  void setTotalImages(int value) {
    _totalImages = value.clamp(1, 9999);
    _notify();
  }

  void setLabelFolderAllImages(bool value) {
    _labelFolderAllImages = value;
    _notify();
  }

  void setLabelFolderMaxImages(int value) {
    _labelFolderMaxImages = value.clamp(1, 99999);
    _notify();
  }

  void setOutputDir(String? value) {
    _outputDir = value;
    _notify();
  }

  void setLabelImagesEnabled(bool value) {
    _labelImagesEnabled = value;
    _notify();
  }

  void setDatasetImageSource(DatasetImageSource value) {
    _datasetImageSource = value;
    _notify();
  }

  void setInputFolder(String? value) {
    _inputFolder = value;
    _notify();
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

  /// Labeling settings shared by the web agent and folder pipeline. In
  /// panoptic mode the things prompt doubles as the main prompt.
  Map<String, dynamic> _pipelinePayloadExtras() {
    final panoptic = _pipelineMode == 'panoptic';
    return {
      'pipeline_mode': _pipelineMode,
      'engine_config': _engineConfig.toJson(),
      'export_formats': _exportFormats,
      if (panoptic) ...{
        'things_prompt': _thingsPrompt.trim(),
        'stuff_prompt': _stuffPrompt.trim(),
      },
      'prompt': (panoptic ? _thingsPrompt : _prompt).trim(),
    };
  }

  // --- Create: web agent and folder labeling ---

  String? _runAgentBlocker() {
    if (_prompt.trim().isEmpty) {
      return 'Enter a dataset prompt';
    }
    if (_labelImagesEnabled && _pipelineMode == 'panoptic') {
      final panopticError = _validatePanopticPrompts();
      if (panopticError != null) {
        return panopticError;
      }
    }
    if (_outputDir == null || _outputDir!.isEmpty) {
      return 'Select an output folder';
    }
    if (_retrievalSources.isNotEmpty && _selectedRetrievalSourceIds.isEmpty) {
      return 'Select at least one image source';
    }
    if (needsMiningContactEmail && !_miningContactConfigured) {
      return 'Save your contact email before downloading from the web';
    }
    return validateRequiredModelsForWebDownload(
      labelAfterDownload: _labelImagesEnabled,
    );
  }

  Future<void> runAgent() async {
    if (_isRunningAgent || !await _ensureBackendHealthy()) {
      return;
    }
    final blocker = _runAgentBlocker();
    if (blocker != null) {
      _setStatus(blocker);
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
    _notify();

    try {
      final backends = orderedSelectedRetrievalSourceIds;
      final payload = <String, dynamic>{
        'prompt': _prompt.trim(),
        'total_images': _totalImages,
        'output_dir': _outputDir,
        'label_images': _labelImagesEnabled,
        'engine_config': <String, dynamic>{},
        if (backends.isNotEmpty) 'search_backends': backends,
        if (_miningTurboEnabled) 'mining_turbo': true,
        if (_labelImagesEnabled) ..._pipelinePayloadExtras(),
        ...?_activeProject?.toPayload(),
      };

      await for (final event in _webSocketService.runAgent(payload)) {
        _handleAgentEvent(event);
        _notify();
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
      _notify();
    }
  }

  Future<void> stopAgentDownload() async {
    if (!canStopAgentDownload) {
      return;
    }
    // The agent stream keeps running until the backend stops mining.
    await _requestAgentStop('Stopping downloads...');
  }

  Future<void> stopLabeling() async {
    if (!canStopLabeling) {
      return;
    }
    // The pipeline keeps running until the backend finishes the current image.
    await _requestAgentStop('Stopping labeling...');
  }

  Future<void> _requestAgentStop(String status) async {
    if (_agentStopPending) {
      return;
    }
    _agentStopPending = true;
    _setStatus(status);
    try {
      await _webSocketService.stopAgent();
    } catch (_) {
      // The running stream reports the final state either way.
    }
  }

  String? _labelFolderBlocker() {
    if (_inputFolder == null || _inputFolder!.trim().isEmpty) {
      return 'Enter a folder path with images';
    }
    if (_pipelineMode == 'panoptic') {
      final panopticError = _validatePanopticPrompts();
      if (panopticError != null) {
        return panopticError;
      }
    } else if (_prompt.trim().isEmpty) {
      return 'Enter a prompt describing what to label';
    }
    if (_pipelineMode != 'detection' &&
        _isNoModel(_engineConfig.segmentationModel)) {
      return 'Select a segmentation model for $_pipelineMode';
    }
    return validateRequiredModelsForLabeling();
  }

  Future<void> runLabelFolder() async {
    if (!_backendReady || _isRunningAgent) {
      return;
    }
    final blocker = _labelFolderBlocker();
    if (blocker != null) {
      _setStatus(blocker);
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
    _notify();

    try {
      final folder = _inputFolder!.trim();
      final project = _activeProject;
      final payload = <String, dynamic>{
        'folder_path': folder,
        ..._pipelinePayloadExtras(),
        if (project != null) ...project.toPayload() else 'output_dir': folder,
        if (!_labelFolderAllImages) 'max_images': _labelFolderMaxImages,
      };

      var sawPipelineResult = false;
      await for (final event in _webSocketService.runPipeline(payload)) {
        sawPipelineResult |= event['type'] == 'pipeline_result';
        _handlePipelineEvent(event);
        _notify();
      }

      // The socket can drop right after the last image, before the result
      // message arrives; treat a fully processed run as completed.
      if (!sawPipelineResult &&
          _progress.target > 0 &&
          _progress.current >= _progress.target &&
          _progress.phase == AgentPhase.error &&
          _progress.message == 'Backend connection closed') {
        _handlePipelineEvent({
          'type': 'pipeline_result',
          'status': 'completed',
          'images_processed': _progress.current,
          'images_skipped': 0,
          if (_activeProject != null) 'project_id': _activeProject!.id,
        });
        _notify();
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
      _notify();
    }
  }

  void _handleAgentEvent(Map<String, dynamic> event) {
    switch (event['type'] as String?) {
      case 'error':
        _progress = AgentProgress(
          phase: AgentPhase.error,
          current: _progress.current,
          target: _totalImages,
          message: event['message'] as String?,
        );
        _statusMessage = null;
      case 'agent_progress':
        _progress = AgentProgress(
          phase: event['phase'] == 'labeling'
              ? AgentPhase.labeling
              : AgentPhase.mining,
          current: (event['current'] as num?)?.toInt() ?? 0,
          target: (event['target'] as num?)?.toInt() ?? _totalImages,
          detail: _progressDetail(event),
        );
        _statusMessage = null;
      case 'agent_result' when event['status'] == 'cancelled':
        final message = event['message'] as String?;
        _progress = AgentProgress(
          phase: AgentPhase.completed,
          current: _progress.current,
          target: _progress.target,
          detail: message ?? 'Labeling stopped',
        );
        _statusMessage = message ?? 'Labeling stopped before completion';
        _agentStopPending = false;
      case 'agent_result':
        _progress = AgentProgress(
          phase: AgentPhase.completed,
          current: _totalImages,
          target: _totalImages,
        );
        final verified =
            (event['verified_images'] as num?)?.toInt() ?? _progress.current;
        _statusMessage = event['warning'] as String? ??
            (_labelImagesEnabled
                ? 'Dataset ready in $_outputDir'
                : 'Downloaded $verified images to $_outputDir');
        unawaited(_openEditorAfterAgent(event));
    }
  }

  Future<void> _openEditorAfterAgent(Map<String, dynamic> event) async {
    final initialFileName = event['first_labeled_file_name'] as String?;
    try {
      final projectId = event['project_id'] as String?;
      if (projectId != null && _activeProject?.id == projectId) {
        _workspace = AppWorkspace.editor;
        _statusMessage = null;
        await _reloadProjectInEditor(
          projectId,
          initialFileName: initialFileName,
        );
        return;
      }
      final outputDir = _outputDir;
      if (outputDir != null) {
        final nestedImages = '$outputDir/images';
        _editorFolder = outputDir;
        _workspace = AppWorkspace.editor;
        await _loadEditorDataset(
          {
            'output_dir': outputDir,
            if (Directory(nestedImages).existsSync()) 'images_dir': nestedImages,
          },
          initialFileName: initialFileName,
        );
      }
    } catch (error) {
      _statusMessage = 'Dataset saved, but opening the editor failed: $error';
    } finally {
      _notify();
    }
  }

  void _handlePipelineEvent(Map<String, dynamic> event) {
    switch (event['type'] as String?) {
      case 'error':
        _progress = AgentProgress(
          phase: AgentPhase.error,
          current: _progress.current,
          target: _progress.target,
          message: event['message'] as String?,
        );
        _statusMessage = null;
      case 'pipeline_progress':
        _progress = AgentProgress(
          phase: AgentPhase.labeling,
          current: (event['current'] as num?)?.toInt() ?? 0,
          target: (event['target'] as num?)?.toInt() ?? 0,
          detail: _progressDetail(event),
        );
        _statusMessage = null;
      case 'pipeline_result':
        _applyPipelineResult(event);
    }
  }

  void _applyPipelineResult(Map<String, dynamic> event) {
    final total =
        (event['images_processed'] as num?)?.toInt() ?? _progress.target;
    final skipped = (event['images_skipped'] as num?)?.toInt() ?? 0;
    final resultMessage = event['message'] as String?;

    if (event['status'] == 'cancelled') {
      _progress = AgentProgress(
        phase: AgentPhase.completed,
        current: total,
        target: _progress.target,
        detail: resultMessage ?? 'Labeling stopped',
      );
      _statusMessage = resultMessage ??
          (total > 0 ? 'Labeling stopped after $total images' : 'Labeling stopped');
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
    final skippedMessage = skipped > 0
        ? 'Labeled $total images ($skipped already had labels)'
        : null;
    final projectId = event['project_id'] as String?;
    final project = _activeProject;
    if (projectId != null && project?.id == projectId) {
      _statusMessage = resultMessage ??
          skippedMessage ??
          'Labels saved to project ${project!.name}';
    } else if (_inputFolder != null) {
      _statusMessage =
          resultMessage ?? skippedMessage ?? 'Labels created in $_inputFolder';
      if (total > 0) {
        _editorFolder = _inputFolder;
      }
    } else {
      return;
    }
    if (total > 0) {
      _workspace = AppWorkspace.editor;
      unawaited(_syncEditorAfterPipeline(event));
    }
  }

  Future<void> _syncEditorAfterPipeline(Map<String, dynamic> event) async {
    final processed = event['images_processed'] ?? event['current'];
    if (processed is! num || processed.toInt() <= 0) {
      return;
    }

    final initialFileName = event['first_labeled_file_name'] as String?;
    try {
      final projectId = event['project_id'] as String?;
      if (projectId != null && _activeProject?.id == projectId) {
        await _reloadProjectInEditor(
          projectId,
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
      _setStatus('Labels saved, but editor reload failed: $error');
    }
  }
}

/// Prefers the backend's human-readable detail, falling back to the file.
String? _progressDetail(Map<String, dynamic> event) {
  final detail = event['detail'] as String?;
  return detail != null && detail.trim().isNotEmpty
      ? detail
      : event['file_name'] as String?;
}
