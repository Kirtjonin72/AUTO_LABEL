import 'package:autolabel/core/editor_theme.dart';
import 'package:autolabel/models/dataset_image_source.dart';
import 'package:autolabel/ui/widgets/engine_config_panel.dart';
import 'package:autolabel/ui/widgets/export_format_panel.dart';
import 'package:autolabel/ui/widgets/info_callout.dart';
import 'package:autolabel/ui/widgets/label_with_info_row.dart';
import 'package:autolabel/ui/widgets/manage_models_link.dart';
import 'package:autolabel/ui/widgets/pipeline_prompt_fields.dart';
import 'package:autolabel/ui/widgets/prompt_field.dart';
import 'package:autolabel/ui/widgets/prompt_help_text.dart';
import 'package:autolabel/providers/app_state_provider.dart';
import 'package:autolabel/services/folder_picker_service.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';

class DatasetControlPanel extends StatefulWidget {
  const DatasetControlPanel({super.key});

  @override
  State<DatasetControlPanel> createState() => _DatasetControlPanelState();
}

class _DatasetControlPanelState extends State<DatasetControlPanel> {
  late final TextEditingController _countController;
  late final TextEditingController _folderController;
  final _countFocusNode = FocusNode();
  final _folderPicker = const FolderPickerService();
  bool _showPromptHelp = false;

  @override
  void initState() {
    super.initState();
    _countController = TextEditingController();
    _folderController = TextEditingController();
  }

  @override
  void dispose() {
    _countFocusNode.dispose();
    _countController.dispose();
    _folderController.dispose();
    super.dispose();
  }

  String? _datasetFolder(AppStateProvider state) {
    return state.usesLocalFolder ? state.inputFolder : state.outputDir;
  }

  void _syncFolderController(AppStateProvider state) {
    final folder = _datasetFolder(state);
    if (folder != null &&
        folder.isNotEmpty &&
        _folderController.text != folder) {
      _folderController.text = folder;
    }
  }

  void _syncCountController(AppStateProvider state) {
    if (_countFocusNode.hasFocus) {
      return;
    }
    final next = state.usesLocalFolder
        ? '${state.labelFolderMaxImages}'
        : '${state.totalImages}';
    if (_countController.text != next) {
      _countController.text = next;
    }
  }

  void _setDatasetFolder(AppStateProvider state, String? path) {
    if (state.usesLocalFolder) {
      state.setInputFolder(path);
    } else {
      state.setOutputDir(path);
    }
  }

  Future<void> _pickFolder(BuildContext context, AppStateProvider state) async {
    final path = await _folderPicker.pickDirectory(
      description: state.usesLocalFolder
          ? 'Select folder with images to label'
          : 'Select folder for the dataset',
    );
    if (path != null && context.mounted) {
      _folderController.text = path;
      _setDatasetFolder(context.read<AppStateProvider>(), path);
    }
  }

  void _setDownloadEnabled(AppStateProvider state, bool download) {
    if (download == state.usesWebSource) {
      return;
    }
    final previousFolder = _datasetFolder(state);
    state.setDatasetImageSource(
      download ? DatasetImageSource.web : DatasetImageSource.localFolder,
    );
    if (previousFolder != null && previousFolder.isNotEmpty) {
      _setDatasetFolder(state, previousFolder);
      _folderController.text = previousFolder;
    }
  }

  void _runPrimaryAction(AppStateProvider state) {
    if (state.usesLocalFolder) {
      state.runLabelFolder();
    } else {
      state.runAgent();
    }
  }

  String _primaryButtonLabel(AppStateProvider state, bool running) {
    if (running) {
      return state.usesLocalFolder ? 'Labeling…' : 'Running…';
    }
    final download = state.usesWebSource;
    final label = state.labelImagesEnabled;
    if (download && label) {
      return 'Download + label';
    }
    if (download) {
      return 'Download';
    }
    if (label) {
      return 'Label folder';
    }
    return 'Download or label';
  }

  IconData _primaryButtonIcon(AppStateProvider state, bool running) {
    if (running) {
      return Icons.hourglass_top;
    }
    if (state.usesLocalFolder || state.labelImagesEnabled) {
      return Icons.auto_awesome;
    }
    return Icons.download;
  }

  Widget _switchRow({
    required String label,
    required bool value,
    required bool enabled,
    required ValueChanged<bool> onChanged,
  }) {
    return InputDecorator(
      decoration: const InputDecoration(
        contentPadding: EdgeInsets.fromLTRB(12, 0, 4, 0),
        border: OutlineInputBorder(),
      ),
      child: Row(
        children: [
          Expanded(
            child: Text(
              label,
              style: EditorTheme.uiText(
                color: EditorTheme.muted,
                fontSize: 15,
              ),
            ),
          ),
          Switch(
            value: value,
            materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
            onChanged: enabled ? onChanged : null,
          ),
        ],
      ),
    );
  }

  Widget _sectionHeader(BuildContext context, String title) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 10),
      child: Text(
        title,
        style: EditorTheme.sectionHeaderStyle(context),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppStateProvider>();
    final running = state.isRunningAgent;
    final local = state.usesLocalFolder;
    final labelAfterDownload = state.labelImagesEnabled;

    _syncFolderController(state);
    _syncCountController(state);

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            LabelWithInfoRow(
              label: 'Create dataset',
              labelStyle: Theme.of(context).textTheme.titleMedium,
              enabled: !running,
              infoExpanded: _showPromptHelp,
              onInfoPressed: () =>
                  setState(() => _showPromptHelp = !_showPromptHelp),
            ),
            AnimatedSize(
              duration: const Duration(milliseconds: 200),
              curve: Curves.easeOut,
              alignment: Alignment.topCenter,
              child: _showPromptHelp
                  ? Padding(
                      padding: const EdgeInsets.only(top: 12, bottom: 8),
                      child: InfoCallout(
                        text: datasetHelpText(state),
                        showIcon: false,
                      ),
                    )
                  : const SizedBox.shrink(),
            ),
            const SizedBox(height: 12),
            _switchRow(
              label: 'Download images',
              value: !local,
              enabled: !running,
              onChanged: (download) => _setDownloadEnabled(state, download),
            ),
            const SizedBox(height: 8),
            _switchRow(
              label: 'Label images',
              value: labelAfterDownload,
              enabled: !running,
              onChanged: state.setLabelImagesEnabled,
            ),
            const SizedBox(height: 12),
            TextField(
              controller: _folderController,
              readOnly: !local,
              enabled: !running,
              decoration: InputDecoration(
                labelText: local ? 'Images folder' : 'Save to',
                hintText: r'C:\Datasets\mi_proyecto',
                border: const OutlineInputBorder(),
                suffixIcon: IconButton(
                  tooltip: 'Browse',
                  onPressed: running ? null : () => _pickFolder(context, state),
                  icon: const Icon(Icons.folder_open),
                ),
              ),
              onChanged: local ? state.setInputFolder : null,
            ),
            if (!local) ...[
              const SizedBox(height: 20),
              _switchRow(
                label: 'Filter downloads with CLIP',
                value: !state.miningTurboEnabled,
                enabled: !running,
                onChanged: (clipOn) => state.setMiningTurboEnabled(!clipOn),
              ),
              _SoftReveal(
                visible: !state.showLabelingConfig,
                child: Padding(
                  padding: const EdgeInsets.only(top: 8),
                  child: ManageModelsLink(
                    enabled: !running,
                    hint: state.needsClipInstallHint
                        ? 'CLIP filtering is enabled but CLIP is not installed.'
                        : null,
                  ),
                ),
              ),
              const SizedBox(height: 12),
              TextField(
                controller: _countController,
                focusNode: _countFocusNode,
                enabled: !running,
                decoration: const InputDecoration(
                  labelText: 'Count',
                  hintText: '10',
                  border: OutlineInputBorder(),
                ),
                keyboardType: TextInputType.number,
                inputFormatters: [FilteringTextInputFormatter.digitsOnly],
                onChanged: (value) {
                  final parsed = int.tryParse(value);
                  if (parsed != null) {
                    state.setTotalImages(parsed);
                  }
                },
                onEditingComplete: () {
                  final parsed = int.tryParse(_countController.text);
                  if (parsed != null) {
                    state.setTotalImages(parsed);
                  } else {
                    _syncCountController(state);
                  }
                  _countFocusNode.unfocus();
                },
              ),
            ],
            _SoftReveal(
              visible: local && labelAfterDownload,
              child: Padding(
                padding: const EdgeInsets.only(top: 20),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    _switchRow(
                      label: 'Entire folder',
                      value: state.labelFolderAllImages,
                      enabled: !running,
                      onChanged: state.setLabelFolderAllImages,
                    ),
                    if (local && !state.labelFolderAllImages) ...[
                      const SizedBox(height: 8),
                      TextField(
                        controller: _countController,
                        focusNode: _countFocusNode,
                        enabled: !running,
                        decoration: const InputDecoration(
                          labelText: 'Count',
                          hintText: '50',
                          border: OutlineInputBorder(),
                        ),
                        keyboardType: TextInputType.number,
                        inputFormatters: [
                          FilteringTextInputFormatter.digitsOnly,
                        ],
                        onChanged: (value) {
                          final parsed = int.tryParse(value);
                          if (parsed != null) {
                            state.setLabelFolderMaxImages(parsed);
                          }
                        },
                        onEditingComplete: () {
                          final parsed = int.tryParse(_countController.text);
                          if (parsed != null) {
                            state.setLabelFolderMaxImages(parsed);
                          } else {
                            _syncCountController(state);
                          }
                          _countFocusNode.unfocus();
                        },
                      ),
                    ],
                  ],
                ),
              ),
            ),
            _SoftReveal(
              visible: !local && !labelAfterDownload,
              child: Padding(
                padding: const EdgeInsets.only(top: 12),
                child: PromptField(
                  enabled: !running,
                  labelText: 'Search',
                  hintText: 'e.g. red sports car',
                  value: state.prompt,
                  bottomSpacing: 0,
                  onChanged: state.setPrompt,
                ),
              ),
            ),
            _SoftReveal(
              visible: state.showLabelingConfig,
              child: Padding(
                padding: const EdgeInsets.only(top: 20),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    _sectionHeader(context, 'Labeling'),
                    PipelinePromptFields(
                      showMiningPrompt:
                          !local && state.pipelineMode == 'panoptic',
                      enabled: !running,
                      minimal: true,
                    ),
                    const SizedBox(height: 12),
                    const EngineConfigPanel(),
                    const SizedBox(height: 12),
                    const ExportFormatPanel(embedded: true),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 20),
            Row(
              children: [
                Expanded(
                  child: FilledButton(
                    onPressed:
                        _canRun(state) ? () => _runPrimaryAction(state) : null,
                    style: FilledButton.styleFrom(
                      backgroundColor: EditorTheme.accent,
                      foregroundColor: Colors.white,
                      padding: const EdgeInsets.symmetric(vertical: 14),
                    ),
                    child: AnimatedSwitcher(
                      duration: const Duration(milliseconds: 280),
                      switchInCurve: Curves.easeOutCubic,
                      switchOutCurve: Curves.easeInCubic,
                      child: Row(
                        key: ValueKey(_primaryButtonLabel(state, running)),
                        mainAxisAlignment: MainAxisAlignment.center,
                        children: [
                          if (running)
                            const SizedBox(
                              width: 18,
                              height: 18,
                              child: CircularProgressIndicator(strokeWidth: 2),
                            )
                          else
                            Icon(_primaryButtonIcon(state, running), size: 18),
                          const SizedBox(width: 8),
                          Text(_primaryButtonLabel(state, running)),
                        ],
                      ),
                    ),
                  ),
                ),
                if (state.canStopAgentDownload || state.canStopLabeling) ...[
                  const SizedBox(width: 12),
                  Tooltip(
                    message: state.canStopLabeling
                        ? 'Stop labeling after the current image'
                        : labelAfterDownload
                            ? 'Stop downloading and label downloaded images'
                            : 'Stop downloading images',
                    child: OutlinedButton.icon(
                      onPressed: state.agentStopPending
                          ? null
                          : state.canStopLabeling
                              ? state.stopLabeling
                              : state.stopAgentDownload,
                      icon: Icon(
                        state.agentStopPending
                            ? Icons.hourglass_top
                            : Icons.stop,
                      ),
                      label: Text(
                        state.agentStopPending ? 'Stopping...' : 'Stop',
                      ),
                    ),
                  ),
                ],
              ],
            ),
          ],
        ),
      ),
    );
  }

  bool _canRun(AppStateProvider state) {
    final hasAction = state.usesWebSource || state.labelImagesEnabled;
    return state.backendReady && !state.isRunningAgent && hasAction;
  }
}

class _SoftReveal extends StatelessWidget {
  const _SoftReveal({required this.visible, required this.child});

  final bool visible;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    return ClipRect(
      child: AnimatedAlign(
        duration: const Duration(milliseconds: 420),
        curve: Curves.easeInOutCubic,
        alignment: Alignment.topCenter,
        heightFactor: visible ? 1 : 0,
        child: AnimatedOpacity(
          duration: const Duration(milliseconds: 320),
          curve: Curves.easeInOut,
          opacity: visible ? 1 : 0,
          child: child,
        ),
      ),
    );
  }
}
