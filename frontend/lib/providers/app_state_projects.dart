part of 'app_state_provider.dart';

/// Projects: list, create, update, open, delete.
extension AppStateProjects on AppStateProvider {
  String? get outputDir => _outputDir;
  String? get editorFolder => _editorFolder;
  AutolabelProject? get activeProject => _activeProject;
  List<AutolabelProject> get projects => List.unmodifiable(_projects);
  bool get projectsLoading => _projectsLoading;

  Future<void> refreshProjects({bool background = false}) async {
    if (!_backendReady) {
      return;
    }
    final showBlockingLoader = !background || _projects.isEmpty;
    if (showBlockingLoader) {
      _projectsLoading = true;
      _notify();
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
      // Keep the last known list; the next refresh will retry.
    } finally {
      if (showBlockingLoader) {
        _projectsLoading = false;
      }
      _notify();
    }
  }

  Future<bool> createProject({
    String? name,
    String? imagesDir,
    String? exportDir,
    String? datasetDir,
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
        datasetDir: datasetDir,
        pipelineMode: pipelineMode,
      );
      if (response['type'] == 'error') {
        _setStatus(response['message'] as String? ?? 'Could not create project');
        return false;
      }
      await refreshProjects();
      _setStatus('Project created');
      return true;
    } catch (error) {
      _setStatus('Could not create project: $error');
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
        _setStatus(response['message'] as String? ?? 'Could not update project');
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
      _setStatus('Project updated');
      if (reloadEditorIfActive && _activeProject?.id == projectId) {
        try {
          await _loadEditorDataset(updated.toPayload());
        } catch (error) {
          _setStatus('Project updated, but editor reload failed: $error');
        }
      }
      return updated;
    } catch (error) {
      _setStatus('Could not update project: $error');
      return null;
    }
  }

  Future<bool> openProject(AutolabelProject project) async {
    if (isEditorBlocked) {
      return false;
    }
    _activeProject = project;
    _resetEditorSession();
    _workspace = AppWorkspace.editor;
    _syncCreateFromActiveProject();
    _notify();
    await _loadEditorDataset(project.toPayload());
    return true;
  }

  Future<bool> deleteProject(
    String projectId, {
    bool deleteImages = false,
  }) async {
    if (!_backendReady) {
      return false;
    }
    if (_activeProject?.id == projectId) {
      _activeProject = null;
      _resetEditorSession();
      _workspace = AppWorkspace.projects;
      _notify();
    }
    try {
      final response = await _webSocketService.deleteProject(
        projectId,
        deleteImages: deleteImages,
      );
      if (response['type'] == 'error') {
        _setStatus(response['message'] as String? ?? 'Could not delete project');
        return false;
      }
      _projects.removeWhere((project) => project.id == projectId);
      if (deleteImages && response['images_deleted'] != true) {
        _setStatus(
          'Project deleted. The images were kept because another project uses that folder.',
        );
      }
      _notify();
      await refreshProjects();
      return true;
    } catch (error) {
      _setStatus('Could not delete project: $error');
      return false;
    }
  }

  void _resetEditorSession() {
    _editorFolder = null;
    _editorReady = false;
    _datasetImageSlots = [];
    _datasetTotalCount = 0;
    _currentAnnotations = [];
    _undoStack.clear();
    _redoStack.clear();
  }

  /// Copies editor counts into the project card so the list is current
  /// without a backend round trip.
  void _patchActiveProjectStatsFromEditor() {
    final active = _activeProject;
    if (active == null || _datasetTotalCount <= 0) {
      return;
    }
    final index = _projects.indexWhere((project) => project.id == active.id);
    if (index < 0) {
      return;
    }
    final current = _projects[index];
    final hasLabels = _labeledImageCount > 0;
    if (current.imageCount == _datasetTotalCount &&
        current.hasLabels == hasLabels) {
      return;
    }
    _projects[index] = current.copyWith(
      imageCount: _datasetTotalCount,
      hasLabels: hasLabels,
    );
  }

  /// Re-reads [projectId] from the backend and opens it in the editor.
  Future<void> _reloadProjectInEditor(
    String projectId, {
    String? initialFileName,
  }) async {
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
  }
}
