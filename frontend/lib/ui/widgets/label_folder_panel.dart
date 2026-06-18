import 'package:autolabel/core/editor_theme.dart';
import 'package:autolabel/ui/widgets/info_callout.dart';
import 'package:autolabel/ui/widgets/label_with_info_row.dart';
import 'package:autolabel/ui/widgets/pipeline_prompt_fields.dart';
import 'package:autolabel/ui/widgets/prompt_help_text.dart';
import 'package:autolabel/providers/app_state_provider.dart';
import 'package:autolabel/services/folder_picker_service.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';

class LabelFolderPanel extends StatefulWidget {
  const LabelFolderPanel({super.key});

  @override
  State<LabelFolderPanel> createState() => _LabelFolderPanelState();
}

class _LabelFolderPanelState extends State<LabelFolderPanel> {
  late final TextEditingController _folderController;
  late final TextEditingController _countController;
  late final FocusNode _countFocusNode;
  final _folderPicker = const FolderPickerService();
  bool _showPromptHelp = false;

  @override
  void initState() {
    super.initState();
    _folderController = TextEditingController();
    _countController = TextEditingController();
    _countFocusNode = FocusNode();
  }

  @override
  void dispose() {
    _folderController.dispose();
    _countController.dispose();
    _countFocusNode.dispose();
    super.dispose();
  }

  void _syncCountController(int value) {
    final text = value.toString();
    if (_countController.text != text) {
      _countController.text = text;
    }
  }

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppStateProvider>();
    final running = state.isRunningAgent;

    if (state.inputFolder != null &&
        state.inputFolder!.isNotEmpty &&
        _folderController.text != state.inputFolder) {
      _folderController.text = state.inputFolder!;
    }
    _syncCountController(state.labelFolderMaxImages);

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            LabelWithInfoRow(
              label: 'Label existing folder',
              labelStyle: Theme.of(context).textTheme.titleMedium,
              enabled: !running,
              infoExpanded: _showPromptHelp,
              onInfoPressed: () =>
                  setState(() => _showPromptHelp = !_showPromptHelp),
            ),
            const SizedBox(height: 4),
            AnimatedSize(
              duration: const Duration(milliseconds: 200),
              curve: Curves.easeOut,
              alignment: Alignment.topCenter,
              child: _showPromptHelp
                  ? Padding(
                      padding: const EdgeInsets.only(top: 12, bottom: 14),
                      child: InfoCallout(
                        text: labelFolderHelpText(state),
                        showIcon: false,
                      ),
                    )
                  : const SizedBox.shrink(),
            ),
            if (!_showPromptHelp) const SizedBox(height: 12),
            PipelinePromptFields(enabled: !running),
            const SizedBox(height: 12),
            TextField(
              controller: _folderController,
              decoration: InputDecoration(
                labelText: 'Image folder',
                hintText: r'C:\Users\Miguel\Pictures\mi_carpeta',
                border: const OutlineInputBorder(),
                suffixIcon: IconButton(
                  tooltip: 'Browse folder',
                  onPressed: running ? null : () => _pickFolder(context),
                  icon: const Icon(Icons.folder_open),
                ),
              ),
              onChanged: state.setInputFolder,
            ),
            const SizedBox(height: 8),
            OutlinedButton.icon(
              onPressed: running ? null : () => _pickFolder(context),
              icon: const Icon(Icons.folder_open),
              label: const Text('Browse folder'),
            ),
            const SizedBox(height: 16),
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              title: const Text('Label entire folder'),
              subtitle: Text(
                state.labelFolderAllImages
                    ? 'Every unlabeled image in the folder will be processed'
                    : 'Only the first N unlabeled images (sorted by name)',
              ),
              value: state.labelFolderAllImages,
              onChanged: running
                  ? null
                  : (value) => state.setLabelFolderAllImages(value),
            ),
            if (!state.labelFolderAllImages) ...[
              const SizedBox(height: 8),
              TextField(
                controller: _countController,
                focusNode: _countFocusNode,
                enabled: !running,
                decoration: const InputDecoration(
                  labelText: 'Images to label',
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
                    _syncCountController(state.labelFolderMaxImages);
                  }
                  _countFocusNode.unfocus();
                },
              ),
            ],
            const SizedBox(height: 16),
            Row(
              children: [
                Expanded(
                  child: FilledButton.icon(
                    onPressed:
                        state.backendReady && !running ? state.runLabelFolder : null,
                    icon: running
                        ? const SizedBox(
                            width: 18,
                            height: 18,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : const Icon(Icons.auto_awesome),
                    label: Text(running ? 'Labeling...' : 'Label folder'),
                    style: FilledButton.styleFrom(
                      backgroundColor: EditorTheme.accent,
                      foregroundColor: Colors.white,
                    ),
                  ),
                ),
                if (state.canStopLabeling) ...[
                  const SizedBox(width: 12),
                  OutlinedButton.icon(
                    onPressed:
                        state.agentStopPending ? null : state.stopLabeling,
                    icon: Icon(
                      state.agentStopPending
                          ? Icons.hourglass_top
                          : Icons.stop,
                    ),
                    label: Text(
                      state.agentStopPending ? 'Stopping...' : 'Stop',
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

  Future<void> _pickFolder(BuildContext context) async {
    final path = await _folderPicker.pickDirectory(
      description: 'Select folder with images to label',
    );
    if (path != null && context.mounted) {
      _folderController.text = path;
      context.read<AppStateProvider>().setInputFolder(path);
    }
  }
}
