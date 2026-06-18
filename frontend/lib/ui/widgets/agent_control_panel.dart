import 'package:autolabel/core/editor_theme.dart';
import 'package:autolabel/ui/widgets/info_callout.dart';
import 'package:autolabel/ui/widgets/label_with_info_row.dart';
import 'package:autolabel/ui/widgets/pipeline_prompt_fields.dart';
import 'package:autolabel/ui/widgets/prompt_field.dart';
import 'package:autolabel/ui/widgets/prompt_help_text.dart';
import 'package:autolabel/ui/widgets/retrieval_source_selector.dart';
import 'package:autolabel/providers/app_state_provider.dart';
import 'package:autolabel/services/folder_picker_service.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';

class AgentControlPanel extends StatefulWidget {
  const AgentControlPanel({super.key});

  @override
  State<AgentControlPanel> createState() => _AgentControlPanelState();
}

class _AgentControlPanelState extends State<AgentControlPanel> {
  late final TextEditingController _countController;
  late final TextEditingController _outputController;
  final _countFocusNode = FocusNode();
  final _folderPicker = const FolderPickerService();
  bool _showPromptHelp = false;

  @override
  void initState() {
    super.initState();
    _countController = TextEditingController();
    _outputController = TextEditingController();
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final state = context.read<AppStateProvider>();
    _syncCountController(state.totalImages);
    _syncOutputController(state.outputDir);
  }

  void _syncCountController(int totalImages) {
    if (_countFocusNode.hasFocus) {
      return;
    }
    final next = '$totalImages';
    if (_countController.text == next) {
      return;
    }
    _countController.value = TextEditingValue(
      text: next,
      selection: TextSelection.collapsed(offset: next.length),
    );
  }

  void _syncOutputController(String? outputDir) {
    if (outputDir == null || outputDir.isEmpty) {
      return;
    }
    if (_outputController.text == outputDir) {
      return;
    }
    _outputController.text = outputDir;
  }

  @override
  void dispose() {
    _countFocusNode.dispose();
    _countController.dispose();
    _outputController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppStateProvider>();
    final running = state.isRunningAgent;

    _syncCountController(state.totalImages);
    _syncOutputController(state.outputDir);

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text('Dataset Agent', style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 20),
            LabelWithInfoRow(
              label: 'Auto labeling',
              horizontalPadding: 8,
              enabled: !running,
              infoExpanded: _showPromptHelp,
              onInfoPressed: () =>
                  setState(() => _showPromptHelp = !_showPromptHelp),
              trailing: Switch(
                value: state.labelImagesEnabled,
                activeTrackColor: EditorTheme.accent.withValues(alpha: 0.35),
                activeThumbColor: EditorTheme.accent,
                onChanged: running ? null : state.setLabelImagesEnabled,
              ),
            ),
            const SizedBox(height: 4),
            AnimatedSize(
              duration: const Duration(milliseconds: 200),
              curve: Curves.easeOut,
              alignment: Alignment.topCenter,
              child: _showPromptHelp
                  ? Padding(
                      padding: const EdgeInsets.only(
                        left: 8,
                        right: 8,
                        top: 12,
                        bottom: 14,
                      ),
                      child: InfoCallout(
                        text: state.labelImagesEnabled
                            ? promptHelpText(
                                state,
                                showMiningPrompt:
                                    state.pipelineMode == 'panoptic',
                              )
                            : wikimediaCommonsDisclaimerText,
                        showIcon: false,
                      ),
                    )
                  : const SizedBox.shrink(),
            ),
            if (!_showPromptHelp) const SizedBox(height: 12),
            if (state.labelImagesEnabled)
              PipelinePromptFields(
                showMiningPrompt: state.pipelineMode == 'panoptic',
                enabled: !running,
              )
            else
              PromptField(
                enabled: !running,
                labelText: 'Search prompt',
                hintText: 'e.g. red sports car',
                value: state.prompt,
                bottomSpacing: 0,
                onChanged: state.setPrompt,
              ),
            const SizedBox(height: 12),
            RetrievalSourceSelector(enabled: !running),
            const SizedBox(height: 16),
            Row(
              crossAxisAlignment: CrossAxisAlignment.center,
              children: [
                Text(
                  'Image count',
                  style: Theme.of(context).textTheme.labelLarge?.copyWith(
                        color: EditorTheme.muted,
                      ),
                ),
                const SizedBox(width: 16),
                SizedBox(
                  width: 96,
                  child: TextField(
                    controller: _countController,
                    focusNode: _countFocusNode,
                    textAlign: TextAlign.center,
                    decoration: const InputDecoration(
                      hintText: '10',
                      border: OutlineInputBorder(),
                      isDense: true,
                      contentPadding: EdgeInsets.symmetric(
                        horizontal: 12,
                        vertical: 12,
                      ),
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
                        _syncCountController(state.totalImages);
                      }
                      _countFocusNode.unfocus();
                    },
                  ),
                ),
              ],
            ),
            const SizedBox(height: 12),
            Row(
              crossAxisAlignment: CrossAxisAlignment.center,
              children: [
                Text(
                  'Output folder',
                  style: Theme.of(context).textTheme.labelLarge?.copyWith(
                        color: EditorTheme.muted,
                      ),
                ),
                const SizedBox(width: 16),
                Expanded(
                  child: TextField(
                    controller: _outputController,
                    readOnly: true,
                    decoration: InputDecoration(
                      hintText: r'C:\Users\Miguel\Desktop\mi_dataset',
                      border: const OutlineInputBorder(),
                      isDense: true,
                      contentPadding: const EdgeInsets.symmetric(
                        horizontal: 12,
                        vertical: 12,
                      ),
                      suffixIcon: IconButton(
                        tooltip: 'Browse folder',
                        onPressed:
                            running ? null : () => _pickOutputDir(context),
                        icon: const Icon(Icons.folder_open),
                      ),
                    ),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 8),
            OutlinedButton.icon(
              onPressed: running ? null : () => _pickOutputDir(context),
              icon: const Icon(Icons.folder_open),
              label: const Text('Browse output folder'),
            ),
            const SizedBox(height: 16),
            Row(
              children: [
                Expanded(
                  child: FilledButton.icon(
                    onPressed: state.backendReady &&
                            !running &&
                            (state.retrievalSources.isEmpty ||
                                state.selectedRetrievalSourceIds.isNotEmpty)
                        ? state.runAgent
                        : null,
                    icon: running
                        ? const SizedBox(
                            width: 18,
                            height: 18,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : Icon(
                            state.labelImagesEnabled
                                ? Icons.auto_awesome
                                : Icons.download,
                          ),
                    label: Text(
                      running
                          ? 'Running...'
                          : state.labelImagesEnabled
                              ? 'Download and label'
                              : 'Download images',
                    ),
                  ),
                ),
                if (state.canStopAgentDownload) ...[
                  const SizedBox(width: 12),
                  Tooltip(
                    message: state.labelImagesEnabled
                        ? 'Stop downloading and label downloaded images'
                        : 'Stop downloading images',
                    child: OutlinedButton.icon(
                      onPressed: state.agentStopPending
                          ? null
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

  Future<void> _pickOutputDir(BuildContext context) async {
    final path = await _folderPicker.pickDirectory();
    if (path != null && context.mounted) {
      _outputController.text = path;
      context.read<AppStateProvider>().setOutputDir(path);
    }
  }
}
