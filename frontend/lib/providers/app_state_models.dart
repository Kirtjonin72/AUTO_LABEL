part of 'app_state_provider.dart';

const _clipModelId = 'clip-retrieval';
const _modelsTabHint = 'Open the Models tab and tap Install.';

/// Models tab: install status, downloads, required-model checks.
extension AppStateModels on AppStateProvider {
  List<ModelInstallStatus> get modelInstallEntries =>
      List.unmodifiable(_modelInstallStatus.values);

  /// Why the Models tab has nothing to show: a failed listing, or a backend
  /// that never came up.
  String? get modelStatusError {
    if (_modelStatusError != null) {
      return _modelStatusError;
    }
    if (!_backendReady && !_initializing) {
      return _statusMessage;
    }
    return null;
  }

  bool isModelInstalled(String modelId) =>
      _modelInstallStatus[modelId]?.installed ?? false;

  bool get selectedSegmentationModelInstalled {
    final model = _engineConfig.segmentationModel;
    return _isNoModel(model) || isModelInstalled(model!);
  }

  bool get selectedDetectionModelInstalled =>
      isModelInstalled(_engineConfig.detectionModel);

  bool get usesFlorenceForLabeling {
    if (_pipelineMode == 'detection') {
      return true;
    }
    final model = _engineConfig.segmentationModel;
    return !_isNoModel(model) && !model!.startsWith('sam3');
  }

  bool get clipModelInstalled => isModelInstalled(_clipModelId);
  bool get needsClipInstallHint =>
      usesWebSource && !_miningTurboEnabled && !clipModelInstalled;
  String? get modelsCheckpointsDir => _modelsCheckpointsDir;
  String? get modelsHfCacheDir => _modelsHfCacheDir;
  int get modelsInstalledCount => _modelsInstalledCount;
  int get modelsTotalSizeBytes => _modelsTotalSizeBytes;
  bool get canManageModels => _backendReady && !_isRunningAgent;

  /// Mirrors backend `required_models_for_labeling`: SAM 3 detects by itself,
  /// SAM 2 needs Florence boxes.
  List<String> get _requiredLabelingModels {
    final detection = _engineConfig.detectionModel;
    if (_pipelineMode == 'detection') {
      return [detection];
    }
    final segmentation = _engineConfig.segmentationModel;
    if (_isNoModel(segmentation)) {
      return const [];
    }
    return segmentation!.startsWith('sam3')
        ? [segmentation]
        : [segmentation, detection];
  }

  String? validateRequiredModelsForLabeling() =>
      _firstMissingModelMessage(_requiredLabelingModels);

  String? validateRequiredModelsForWebDownload({
    required bool labelAfterDownload,
  }) {
    return _firstMissingModelMessage([
      if (!_miningTurboEnabled) _clipModelId,
      if (labelAfterDownload) ..._requiredLabelingModels,
    ]);
  }

  String? _firstMissingModelMessage(List<String> modelIds) {
    for (final modelId in modelIds) {
      if (!isModelInstalled(modelId)) {
        final label = _modelInstallStatus[modelId]?.label ?? modelId;
        if (modelId.startsWith('sam3')) {
          return '$label is not installed. Open the Models tab, download it '
              'from Hugging Face, and put sam3.1_multiplex.pt in the checkpoints folder.';
        }
        return '$label is not installed. $_modelsTabHint';
      }
    }
    return null;
  }

  Future<void> refreshModelStatus() async {
    if (!_backendReady) {
      return;
    }
    try {
      final response = await _webSocketService.listModels();
      if (response['type'] != 'models_status') {
        _modelStatusError =
            response['message'] as String? ?? 'Could not load model status';
        return;
      }
      _modelStatusError = null;
      _modelsCheckpointsDir = response['checkpoints_dir'] as String?;
      _modelsHfCacheDir = response['hf_cache_dir'] as String?;
      _modelsInstalledCount = response['installed_count'] as int? ?? 0;
      _modelsTotalSizeBytes = response['total_size_bytes'] as int? ?? 0;
      for (final item in response['models'] as List<dynamic>? ?? const []) {
        final parsed =
            ModelInstallStatus.fromJson(item as Map<String, dynamic>);
        if (parsed.id.isEmpty) {
          continue;
        }
        // Keep live download progress; the listing only knows what is on disk.
        final previous = _modelInstallStatus[parsed.id];
        final downloading = _modelDownloadsInFlight.contains(parsed.id) ||
            (previous?.downloading ?? false);
        _modelInstallStatus[parsed.id] = parsed.copyWith(
          downloading: downloading,
          progress: downloading ? previous?.progress : null,
          downloadMessage: downloading ? previous?.downloadMessage : null,
        );
      }
    } catch (error) {
      debugPrint('Could not load model status: $error');
      _modelStatusError = 'Could not load model status: $error';
    } finally {
      _notify();
    }
  }

  Future<String?> installModel(String modelId) async {
    if (!_backendReady) {
      return 'Backend is not ready';
    }
    if (!_modelDownloadsInFlight.add(modelId)) {
      return null;
    }

    _setModelDownloadProgress(modelId, message: 'Starting download...');
    String? error;
    try {
      await for (final event in _webSocketService.downloadModel(modelId)) {
        final type = event['type'] as String?;
        if (type == 'model_download_progress') {
          _setModelDownloadProgress(
            modelId,
            percent: (event['percent'] as num?)?.toDouble(),
            message: event['message'] as String?,
          );
        } else if (type == 'error') {
          error = event['message'] as String? ?? 'Download failed';
          break;
        } else if (type == 'model_download_complete') {
          break;
        }
      }
    } catch (exception) {
      error = 'Download failed: $exception';
    } finally {
      _modelDownloadsInFlight.remove(modelId);
      final current = _modelInstallStatus[modelId];
      if (current != null) {
        _modelInstallStatus[modelId] = current.copyWith(
          downloading: false,
          clearProgress: true,
          clearDownloadMessage: true,
        );
      }
      _notify();
    }

    if (error == null) {
      await refreshModelStatus();
    }
    return error;
  }

  void _setModelDownloadProgress(
    String modelId, {
    double? percent,
    String? message,
  }) {
    final existing = _modelInstallStatus[modelId] ??
        ModelInstallStatus(
          id: modelId,
          category: '',
          label: modelId,
          description: '',
          installed: false,
        );
    _modelInstallStatus[modelId] = existing.copyWith(
      downloading: true,
      progress: percent,
      downloadMessage: message,
    );
    _notify();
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
}

bool _isNoModel(String? modelId) => modelId == null || modelId == 'none';
