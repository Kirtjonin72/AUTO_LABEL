import 'package:autolabel/core/editor_theme.dart';
import 'package:autolabel/models/dataset_image_source.dart';
import 'package:autolabel/ui/widgets/controls_reference.dart';
import 'package:autolabel/ui/widgets/engine_config_panel.dart';
import 'package:autolabel/ui/widgets/export_format_panel.dart';
import 'package:autolabel/ui/widgets/info_callout.dart';
import 'package:autolabel/ui/widgets/label_with_info_row.dart';
import 'package:autolabel/ui/widgets/mining_contact_field.dart';
import 'package:autolabel/ui/widgets/pipeline_prompt_fields.dart';
import 'package:autolabel/ui/widgets/prompt_field.dart';
import 'package:autolabel/ui/widgets/prompt_help_text.dart';
import 'package:autolabel/ui/widgets/retrieval_source_selector.dart';
import 'package:autolabel/providers/app_state_provider.dart';
import 'package:autolabel/services/folder_picker_service.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';

enum _WebAction { downloadOnly, downloadAndLabel }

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
  bool _showControlsHelp = false;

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
    if (folder != null && folder.isNotEmpty && _folderController.text != folder) {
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

  void _onSourceChanged(AppStateProvider state, DatasetImageSource source) {
    if (source == state.datasetImageSource) {
      return;
    }
    final previousFolder = _datasetFolder(state);
    state.setDatasetImageSource(source);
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
    if (state.usesLocalFolder) {
      return 'Label folder';
    }
    return state.labelImagesEnabled ? 'Download + label' : 'Download';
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
            const SizedBox(height: 4),
            _sectionHeader(context, 'Images'),
            SegmentedButton<DatasetImageSource>(
              segments: const [
                ButtonSegment(
                  value: DatasetImageSource.web,
                  label: Text('Web'),
                  icon: Icon(Icons.cloud_download, size: 18),
                ),
                ButtonSegment(
                  value: DatasetImageSource.localFolder,
                  label: Text('Folder'),
                  icon: Icon(Icons.folder, size: 18),
                ),
              ],
              selected: {state.datasetImageSource},
              onSelectionChanged: running
                  ? null
                  : (selection) {
                      if (selection.isNotEmpty) {
                        _onSourceChanged(state, selection.first);
                      }
                    },
            ),
            if (!local) ...[
              const SizedBox(height: 12),
              SegmentedButton<_WebAction>(
                segments: const [
                  ButtonSegment(
                    value: _WebAction.downloadOnly,
                    label: Text('Download'),
                    icon: Icon(Icons.download, size: 18),
                  ),
                  ButtonSegment(
                    value: _WebAction.downloadAndLabel,
                    label: Text('Download + label'),
                    icon: Icon(Icons.auto_awesome, size: 18),
                  ),
                ],
                selected: {
                  labelAfterDownload
                      ? _WebAction.downloadAndLabel
                      : _WebAction.downloadOnly,
                },
                onSelectionChanged: running
                    ? null
                    : (selection) {
                        if (selection.isEmpty) {
                          return;
                        }
                        state.setLabelImagesEnabled(
                          selection.first == _WebAction.downloadAndLabel,
                        );
                      },
              ),
            ],
            const SizedBox(height: 12),
            TextField(
              controller: _folderController,
              readOnly: !local,
              enabled: !running,
              decoration: InputDecoration(
                labelText: 'Folder',
                hintText: r'C:\Users\Miguel\Desktop\mi_dataset',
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
              ControlsSectionHeader(
                enabled: !running,
                infoExpanded: _showControlsHelp,
                onInfoPressed: () =>
                    setState(() => _showControlsHelp = !_showControlsHelp),
              ),
              AnimatedSize(
                duration: const Duration(milliseconds: 200),
                curve: Curves.easeOut,
                alignment: Alignment.topCenter,
                child: _showControlsHelp
                    ? Padding(
                        padding: const EdgeInsets.only(top: 8, bottom: 12),
                        child: ControlsReference.compact(state: state),
                      )
                    : const SizedBox.shrink(),
              ),
              MiningContactField(enabled: !running),
              const SizedBox(height: 12),
              RetrievalSourceSelector(enabled: !running, minimal: true),
              const SizedBox(height: 12),
              InputDecorator(
                decoration: const InputDecoration(
                  contentPadding: EdgeInsets.fromLTRB(12, 0, 4, 0),
                  border: OutlineInputBorder(),
                ),
                child: Row(
                  children: [
                    Expanded(
                      child: Text(
                        'Filter downloads with CLIP',
                        style: EditorTheme.uiText(
                          color: EditorTheme.muted,
                          fontSize: 15,
                        ),
                      ),
                    ),
                    Switch(
                      value: !state.miningTurboEnabled,
                      materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
                      onChanged: running
                          ? null
                          : (clipOn) =>
                              state.setMiningTurboEnabled(!clipOn),
                    ),
                  ],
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
            if (local) ...[
              const SizedBox(height: 20),
              ControlsSectionHeader(
                enabled: !running,
                infoExpanded: _showControlsHelp,
                onInfoPressed: () =>
                    setState(() => _showControlsHelp = !_showControlsHelp),
              ),
              AnimatedSize(
                duration: const Duration(milliseconds: 200),
                curve: Curves.easeOut,
                alignment: Alignment.topCenter,
                child: _showControlsHelp
                    ? Padding(
                        padding: const EdgeInsets.only(top: 8, bottom: 12),
                        child: ControlsReference.compact(state: state),
                      )
                    : const SizedBox.shrink(),
              ),
              InputDecorator(
                decoration: const InputDecoration(
                  contentPadding: EdgeInsets.fromLTRB(12, 0, 4, 0),
                  border: OutlineInputBorder(),
                ),
                child: Row(
                  children: [
                    Expanded(
                      child: Text(
                        'Entire folder',
                        style: EditorTheme.uiText(
                          color: EditorTheme.muted,
                          fontSize: 15,
                        ),
                      ),
                    ),
                    Switch(
                      value: state.labelFolderAllImages,
                      materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
                      onChanged: running
                          ? null
                          : (value) => state.setLabelFolderAllImages(value),
                    ),
                  ],
                ),
              ),
              if (!state.labelFolderAllImages) ...[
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
                  inputFormatters: [FilteringTextInputFormatter.digitsOnly],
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
            if (!local && !labelAfterDownload) ...[
              const SizedBox(height: 12),
              PromptField(
                enabled: !running,
                labelText: 'Search',
                hintText: 'e.g. red sports car',
                value: state.prompt,
                bottomSpacing: 0,
                onChanged: state.setPrompt,
              ),
            ],
            if (state.showLabelingConfig) ...[
              const SizedBox(height: 20),
              _sectionHeader(context, 'Labeling'),
              PipelinePromptFields(
                showMiningPrompt: !local && state.pipelineMode == 'panoptic',
                enabled: !running,
                minimal: true,
              ),
              if (state.pipelineMode != 'detection') ...[
                const SizedBox(height: 12),
                const EngineConfigPanel(embedded: true),
              ],
              const SizedBox(height: 12),
              const ExportFormatPanel(embedded: true),
            ],
            const SizedBox(height: 20),
            Row(
              children: [
                Expanded(
                  child: FilledButton.icon(
                    onPressed: _canRun(state)
                        ? () => _runPrimaryAction(state)
                        : null,
                    icon: running
                        ? const SizedBox(
                            width: 18,
                            height: 18,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : Icon(_primaryButtonIcon(state, running)),
                    label: Text(_primaryButtonLabel(state, running)),
                    style: FilledButton.styleFrom(
                      backgroundColor: EditorTheme.accent,
                      foregroundColor: Colors.white,
                      padding: const EdgeInsets.symmetric(vertical: 14),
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
    if (!state.backendReady || state.isRunningAgent) {
      return false;
    }
    if (state.usesLocalFolder) {
      return true;
    }
    if (state.needsMiningContactEmail && !state.miningContactConfigured) {
      return false;
    }
    return state.retrievalSources.isEmpty ||
        state.selectedRetrievalSourceIds.isNotEmpty;
  }
}
