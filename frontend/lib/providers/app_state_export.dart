part of 'app_state_provider.dart';

/// Export: selected formats and syncing labels to disk.
extension AppStateExport on AppStateProvider {
  List<String> get exportFormats => List.unmodifiable(_exportFormats);

  bool get syncingExports => _syncingExports;
  bool get hasExportedLabels => _hasExportedLabels;
  List<String> get existingExportFormats =>
      List.unmodifiable(_existingExportFormats);
  bool get canExportLabels =>
      _activeExportDir != null &&
      hasSelectedExportFormats &&
      (_annotationCount > 0 || _hasExportedLabels);

  bool get hasSelectedExportFormats => _activeExportFormats().isNotEmpty;

  String get exportLabelsButtonLabel {
    if (_annotationCount <= 0 && !_hasExportedLabels) {
      return 'No labels to export';
    }
    if (!hasSelectedExportFormats) {
      return 'Select formats';
    }
    return _hasExportedLabels ? 'Update labels' : 'Export labels';
  }

  List<String> get _allowedExportFormats =>
      AppConstants.exportFormatsForPipelineMode(_pipelineMode);

  void toggleExportFormat(String format, bool enabled) {
    if (!_allowedExportFormats.contains(format)) {
      return;
    }
    if (enabled) {
      if (!_exportFormats.contains(format)) {
        _exportFormats = [..._exportFormats, format];
      }
    } else {
      _exportFormats = _exportFormats.where((item) => item != format).toList();
    }
    _notify();
  }

  /// Records which formats already exist on disk; in the editor they are also
  /// pre-selected so "Update labels" rewrites them.
  void _applyExistingExportFormats(List<String> formats) {
    final allowed = _allowedExportFormats;
    _existingExportFormats =
        formats.where(allowed.contains).toList(growable: false);
    if (_workspace == AppWorkspace.editor &&
        _existingExportFormats.isNotEmpty) {
      _exportFormats = {..._exportFormats, ..._existingExportFormats}
          .where(allowed.contains)
          .toList(growable: false);
    }
  }

  Future<void> syncExportedLabels() async {
    final exportDir = _activeExportDir;
    final selected = _activeExportFormats();
    final formats = selected.isNotEmpty
        ? selected
        : List<String>.from(_existingExportFormats);
    final blocker = !_backendReady || _syncingExports
        ? 'Backend is not ready yet'
        : exportDir == null
            ? 'Set an export folder first'
        : _annotationCount <= 0 && !_hasExportedLabels
            ? 'No labels to export. Create annotations in the editor first.'
                : formats.isEmpty
                    ? 'Select at least one export format'
                    : null;
    if (blocker != null) {
      _flashEditorToast(blocker);
      return;
    }

    _syncingExports = true;
    final wasUpdate = _hasExportedLabels;
    _setStatus(
        wasUpdate ? 'Updating exported labels...' : 'Exporting labels...');

    try {
      final response = await _webSocketService.syncExports(
        datasetPayload: _datasetPayload(),
        exportFormats: formats,
      );
      if (response['type'] == 'error') {
        _reportExport(response['message'] as String? ?? 'Export failed');
        return;
      }
      final exported = _stringList(response['export_formats']);
      if (exported.isNotEmpty) {
        _exportFormats = exported;
      }
      _applyExistingExportFormats(
        response['existing_export_formats'] == null
            ? exported
            : _stringList(response['existing_export_formats']),
      );
      _applyAnnotationCountFromResponse(response);
      _hasExportedLabels = response['has_exports'] == true;
      final targetDir = response['export_dir'] as String? ?? exportDir;
      _reportExport(wasUpdate
          ? 'Exported labels updated in $targetDir'
          : 'Labels exported to $targetDir');
    } catch (error) {
      _reportExport('Export failed: $error');
    } finally {
      _syncingExports = false;
      _notify();
    }
  }

  Future<void> removeExportedFormat(String format) async {
    final blocker = !_backendReady || _syncingExports
        ? 'Backend is not ready yet'
        : _activeExportDir == null
            ? 'Set an export folder first'
            : null;
    if (blocker != null) {
      _flashEditorToast(blocker);
      return;
    }

    _syncingExports = true;
    _notify();

    try {
      final response = await _webSocketService.removeExportFormat(
        datasetPayload: _datasetPayload(),
        format: format,
      );
      if (response['type'] == 'error') {
        _reportExport(response['message'] as String? ?? 'Remove failed');
        return;
      }

      _exportFormats = _stringList(response['export_formats']);
      _applyExistingExportFormats(
        _stringList(response['existing_export_formats']),
      );
      _exportFormats = _exportFormats
          .where((item) => item != format)
          .toList(growable: false);
      _hasExportedLabels = response['has_exports'] == true;
      _reportExport(
        'Removed ${AppConstants.exportFormatShortLabel(format)} from export folder',
      );
    } catch (error) {
      _reportExport('Remove failed: $error');
    } finally {
      _syncingExports = false;
      _notify();
    }
  }

  List<String> _activeExportFormats() =>
      _exportFormats.where(_allowedExportFormats.contains).toList();

  /// Export results go to both the status line and the editor toast.
  void _reportExport(String message) {
    _statusMessage = message;
    _flashEditorToast(message);
  }
}

List<String> _stringList(Object? raw) => [
      for (final item in raw as List<dynamic>? ?? const []) item.toString(),
    ];
