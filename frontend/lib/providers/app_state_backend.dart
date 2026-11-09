part of 'app_state_provider.dart';

/// Backend lifecycle: bootstrap, reconnect, shutdown, workspace switching.
extension AppStateBackend on AppStateProvider {
  Future<void> bootstrap() async {
    if (_backendReady) {
      return;
    }

    _initializing = true;
    _bootstrapIsFirstTimeSetup = false;
    _bootstrapProgress = null;
    _setStatus('Loading...');

    try {
      _engineConfig = await _bootstrapController.start(
        engineConfig: _engineConfig,
        onUpdate: (update) {
          _bootstrapProgress = update.progress;
          _bootstrapIsFirstTimeSetup = update.isFirstTimeSetup;
          _setStatus(update.message);
        },
      );
      _backendReady = true;
      _statusMessage = 'Loading your workspace...';
    } catch (error) {
      _statusMessage = _bootstrapController.failureMessage(error);
    } finally {
      _initializing = false;
      _bootstrapIsFirstTimeSetup = false;
      _bootstrapProgress = null;
      _notify();
    }

    if (_backendReady) {
      await refreshProjects();
      unawaited(_syncEngineConfig());
      unawaited(refreshModelStatus());
    }
  }

  Future<bool> _ensureBackendHealthy() async {
    if (await _processManager.isHealthy()) {
      return true;
    }

    _backendReady = false;
    _setStatus('Reconnecting...');

    try {
      await _processManager.stop();
      await _processManager.start();
      await _webSocketService.disconnect();
      await _webSocketService.connect();
      _backendReady = true;
      _setStatus('Back online');
      return true;
    } catch (error) {
      _setStatus('Could not reconnect: $error');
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
    _notify();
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
    if (workspace == AppWorkspace.createDataset) {
      _syncCreateFromActiveProject();
    }

    if (_backendReady) {
      switch (workspace) {
        case AppWorkspace.projects:
          unawaited(refreshProjects(background: true));
        case AppWorkspace.createDataset:
          unawaited(refreshRetrievalSources());
          unawaited(refreshMiningContact());
          unawaited(refreshModelStatus());
          unawaited(_syncEngineConfig());
        case AppWorkspace.editor:
          unawaited(refreshModelStatus());
          if (_editorReady &&
              _editorCategories.isEmpty &&
              _annotationCount > 0) {
            unawaited(_refreshEditorCategories());
          }
        case AppWorkspace.models:
          unawaited(refreshModelStatus());
        default:
          break;
      }
    }
    _notify();
  }

  void _redirectEditorIfBlocked() {
    // Auto-labeling runs on Create; keep user out of Editor until it finishes.
    if (isEditorBlocked && _workspace == AppWorkspace.editor) {
      _workspace = AppWorkspace.createDataset;
    }
  }

  Future<void> _syncEngineConfig() async {
    if (!_backendReady) {
      return;
    }
    try {
      await _webSocketService.updateEngineConfig(_engineConfig.toJson());
    } catch (error) {
      _setStatus('Engine config sync failed: $error');
    }
  }
}
