import 'package:autolabel/core/editor_theme.dart';
import 'package:autolabel/ui/widgets/info_callout.dart';
import 'package:autolabel/ui/widgets/label_with_info_row.dart';
import 'package:autolabel/ui/widgets/pipeline_prompt_fields.dart';
import 'package:autolabel/ui/widgets/prompt_help_text.dart';
import 'package:autolabel/providers/app_state_provider.dart';
import 'package:autolabel/services/folder_picker_service.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

class LabelFolderPanel extends StatefulWidget {
  const LabelFolderPanel({super.key});

  @override
  State<LabelFolderPanel> createState() => _LabelFolderPanelState();
}

class _LabelFolderPanelState extends State<LabelFolderPanel> {
  late final TextEditingController _folderController;
  final _folderPicker = const FolderPickerService();
  bool _showPromptHelp = false;

  @override
  void initState() {
    super.initState();
    _folderController = TextEditingController();
  }

  @override
  void dispose() {
    _folderController.dispose();
    super.dispose();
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
                        text: promptHelpText(state, showMiningPrompt: false),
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
            FilledButton.icon(
              onPressed: state.backendReady && !running ? state.runLabelFolder : null,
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
