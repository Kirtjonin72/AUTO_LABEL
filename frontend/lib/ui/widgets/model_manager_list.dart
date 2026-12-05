import 'dart:io';

import 'package:autolabel/core/editor_theme.dart';
import 'package:autolabel/models/model_install_status.dart';
import 'package:autolabel/providers/app_state_provider.dart';
import 'package:autolabel/ui/widgets/manage_models_link.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

const _sam3WeightsUrl = 'https://huggingface.co/facebook/sam3.1';
const _sam3CheckpointName = 'sam3.1_multiplex.pt';

class ModelManagerList extends StatefulWidget {
  const ModelManagerList({
    super.key,
    this.enabled = true,
  });

  final bool enabled;

  @override
  State<ModelManagerList> createState() => _ModelManagerListState();
}

class _ModelManagerListState extends State<ModelManagerList> {
  String? _errorMessage;

  static const _categoryOrder = ['sam2', 'sam3', 'florence', 'clip'];
  static const _categoryLabels = {
    'sam2': 'SAM 2',
    'sam3': 'SAM 3',
    'florence': 'Florence-2',
    'clip': 'CLIP',
  };

  Map<String, List<ModelInstallStatus>> _groupedEntries(
    List<ModelInstallStatus> entries,
  ) {
    final grouped = <String, List<ModelInstallStatus>>{};
    for (final entry in entries) {
      grouped.putIfAbsent(entry.category, () => []).add(entry);
    }
    return grouped;
  }

  Future<void> _openExternal(String target, {required bool folder}) async {
    try {
      if (Platform.isWindows) {
        if (folder) {
          await Process.start('explorer', [target]);
        } else {
          await Process.start('cmd', ['/c', 'start', '', target]);
        }
        return;
      }
      if (Platform.isMacOS) {
        await Process.start('open', [target]);
        return;
      }
      await Process.start('xdg-open', [target]);
    } catch (error) {
      if (!mounted) {
        return;
      }
      setState(() => _errorMessage = 'Could not open $target: $error');
    }
  }

  Future<void> _openSam3Page() {
    return _openExternal(_sam3WeightsUrl, folder: false);
  }

  Future<void> _openCheckpointsFolder() async {
    final folder = context.read<AppStateProvider>().modelsCheckpointsDir;
    if (folder == null || folder.isEmpty) {
      setState(() => _errorMessage = 'Checkpoints folder is not available yet.');
      return;
    }
    await Directory(folder).create(recursive: true);
    await _openExternal(folder, folder: true);
    if (!mounted) {
      return;
    }
    await context.read<AppStateProvider>().refreshModelStatus();
  }

  Future<void> _install(String modelId) async {
    setState(() => _errorMessage = null);
    final error = await context.read<AppStateProvider>().installModel(modelId);
    if (!mounted) {
      return;
    }
    if (error != null) {
      setState(() => _errorMessage = error);
    }
  }

  Future<void> _uninstall(ModelInstallStatus entry) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        backgroundColor: EditorTheme.panelElev,
        title: Text('Remove ${entry.label}?'),
        content: Text(
          entry.sizeBytes != null
              ? 'This will free about ${formatModelBytes(entry.sizeBytes!)} '
                  'from disk.'
              : 'This will remove the downloaded model files from disk.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Cancel'),
          ),
          TextButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text(
              'Remove',
              style: TextStyle(color: EditorTheme.danger),
            ),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) {
      return;
    }

    setState(() => _errorMessage = null);
    final error =
        await context.read<AppStateProvider>().uninstallModel(entry.id);
    if (!mounted) {
      return;
    }
    if (error != null) {
      setState(() => _errorMessage = error);
    }
  }

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppStateProvider>();
    final entries = state.modelInstallEntries;
    final grouped = _groupedEntries(entries);

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (_errorMessage != null) ...[
          Padding(
            padding: const EdgeInsets.only(bottom: 12),
            child: Text(
              _errorMessage!,
              style: EditorTheme.uiText(
                color: EditorTheme.danger,
                fontSize: 12,
              ),
            ),
          ),
        ],
        if (entries.isEmpty && state.modelStatusError != null)
          _LoadFailure(
            message: state.modelStatusError!,
            onRetry: state.initializing
                ? null
                : () {
                    if (state.backendReady) {
                      state.refreshModelStatus();
                    } else {
                      state.bootstrap();
                    }
                  },
          )
        else if (entries.isEmpty)
          Text(
            'Loading model status...',
            style: EditorTheme.uiText(color: EditorTheme.muted, fontSize: 13),
          )
        else
          for (final category in _categoryOrder)
            if (grouped[category] != null)
              _CategorySection(
                title: _categoryLabels[category] ?? category,
                note: _categoryNote(category),
                entries: grouped[category]!,
                enabled: widget.enabled,
                onInstall: _install,
                onOpenSam3Page: _openSam3Page,
                onOpenCheckpointsFolder: _openCheckpointsFolder,
                onUninstall: _uninstall,
              ),
      ],
    );
  }

  String? _categoryNote(String category) {
    if (category == 'sam3') {
      return 'Sign in on Hugging Face and copy $_sam3CheckpointName into the checkpoints folder.';
    }
    return null;
  }
}

class _LoadFailure extends StatelessWidget {
  const _LoadFailure({required this.message, required this.onRetry});

  final String message;
  final VoidCallback? onRetry;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        SelectableText(
          message,
          style: EditorTheme.uiText(color: EditorTheme.danger, fontSize: 13),
        ),
        const SizedBox(height: 8),
        TextButton(
          onPressed: onRetry,
          child: Text(
            'Retry',
            style: EditorTheme.uiText(fontSize: 14, fontWeight: FontWeight.w500),
          ),
        ),
      ],
    );
  }
}

class _CategorySection extends StatelessWidget {
  const _CategorySection({
    required this.title,
    this.note,
    required this.entries,
    required this.enabled,
    required this.onInstall,
    required this.onOpenSam3Page,
    required this.onOpenCheckpointsFolder,
    required this.onUninstall,
  });

  final String title;
  final String? note;
  final List<ModelInstallStatus> entries;
  final bool enabled;
  final Future<void> Function(String modelId) onInstall;
  final Future<void> Function() onOpenSam3Page;
  final Future<void> Function() onOpenCheckpointsFolder;
  final Future<void> Function(ModelInstallStatus entry) onUninstall;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 16),
      child: DecoratedBox(
        decoration: BoxDecoration(
          color: EditorTheme.panelBg,
          borderRadius: BorderRadius.circular(10),
          border: Border.all(color: EditorTheme.border),
        ),
        child: Padding(
          padding: const EdgeInsets.fromLTRB(12, 16, 12, 12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(4, 0, 4, 10),
          child: Text.rich(
            TextSpan(
              text: title,
              style: EditorTheme.uiText(
                fontSize: 18,
                fontWeight: FontWeight.w600,
                color: EditorTheme.muted,
              ),
              children: [
                if (note != null)
                  TextSpan(
                    text: '  ·  $note',
                    style: EditorTheme.uiText(
                      fontSize: 14,
                      color: EditorTheme.muted.withValues(alpha: 0.8),
                    ),
                  ),
              ],
            ),
          ),
        ),
        for (final entry in entries)
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: DecoratedBox(
              decoration: BoxDecoration(
                color: EditorTheme.panelElev,
                borderRadius: BorderRadius.circular(8),
                border: Border.all(color: EditorTheme.border),
              ),
              child: _ModelRow(
                entry: entry,
                enabled: enabled,
                onInstall: () => onInstall(entry.id),
                onOpenSam3Page: onOpenSam3Page,
                onOpenCheckpointsFolder: onOpenCheckpointsFolder,
                onUninstall: () => onUninstall(entry),
              ),
            ),
          ),
            ],
          ),
        ),
      ),
    );
  }
}

class _ModelRow extends StatelessWidget {
  const _ModelRow({
    required this.entry,
    required this.enabled,
    required this.onInstall,
    required this.onOpenSam3Page,
    required this.onOpenCheckpointsFolder,
    required this.onUninstall,
  });

  final ModelInstallStatus entry;
  final bool enabled;
  final VoidCallback onInstall;
  final VoidCallback onOpenSam3Page;
  final VoidCallback onOpenCheckpointsFolder;
  final VoidCallback onUninstall;

  bool get _manualSam3 => entry.category == 'sam3';

  @override
  Widget build(BuildContext context) {
    final size = entry.installed && entry.sizeBytes != null
        ? formatModelBytes(entry.sizeBytes!)
        : null;

    return Padding(
      padding: const EdgeInsets.fromLTRB(14, 8, 6, 8),
      child: Row(
        children: [
          Text(entry.label, style: EditorTheme.uiText(fontSize: 16)),
          if (size != null) ...[
            const SizedBox(width: 12),
            Text(
              size,
              style: EditorTheme.uiText(color: EditorTheme.muted, fontSize: 15),
            ),
          ],
          const Spacer(),
          if (entry.downloading)
            Text(
              entry.progress != null && entry.progress! > 0
                  ? '${entry.progress!.round()}%'
                  : 'Downloading',
              style: EditorTheme.uiText(color: EditorTheme.muted, fontSize: 15),
            )
          else if (entry.installed) ...[
            Text(
              'Installed',
              style: EditorTheme.uiText(color: EditorTheme.success, fontSize: 15),
            ),
            IconButton(
              tooltip: 'Remove',
              visualDensity: VisualDensity.compact,
              onPressed: enabled ? onUninstall : null,
              icon: Icon(
                Icons.delete_outline,
                size: 20,
                color: enabled ? EditorTheme.muted : EditorTheme.border,
              ),
            ),
          ] else if (_manualSam3) ...[
            TextButton(
              onPressed: enabled ? onOpenSam3Page : null,
              style: TextButton.styleFrom(
                visualDensity: VisualDensity.compact,
                padding: const EdgeInsets.symmetric(horizontal: 8),
              ),
              child: const Text('Hugging Face'),
            ),
            TextButton(
              onPressed: enabled ? onOpenCheckpointsFolder : null,
              style: TextButton.styleFrom(
                visualDensity: VisualDensity.compact,
                padding: const EdgeInsets.symmetric(horizontal: 8),
              ),
              child: const Text('Open folder'),
            ),
          ] else
            TextButton(
              onPressed: enabled ? onInstall : null,
              style: TextButton.styleFrom(
                visualDensity: VisualDensity.compact,
                padding: const EdgeInsets.symmetric(horizontal: 8),
              ),
              child: const Text('Install'),
            ),
        ],
      ),
    );
  }
}
