import 'package:autolabel/core/editor_theme.dart';
import 'package:autolabel/models/model_install_status.dart';
import 'package:autolabel/providers/app_state_provider.dart';
import 'package:autolabel/ui/widgets/manage_models_link.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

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
    'sam2': 'Segmentation (SAM 2)',
    'sam3': 'Segmentation (SAM 3)',
    'florence': 'Detection (Florence-2)',
    'clip': 'Web download',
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
        title: Text('Uninstall ${entry.label}?'),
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
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Uninstall'),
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
          Text(
            _errorMessage!,
            style: Theme.of(context).textTheme.bodySmall?.copyWith(
                  color: Theme.of(context).colorScheme.error,
                ),
          ),
          const SizedBox(height: 8),
        ],
        if (entries.isEmpty)
          Text(
            'Loading model status...',
            style: Theme.of(context).textTheme.bodySmall?.copyWith(
                  color: EditorTheme.muted,
                ),
          )
        else
          for (final category in _categoryOrder)
            if (grouped.containsKey(category)) ...[
              Text(
                _categoryLabels[category] ?? category,
                style: Theme.of(context).textTheme.labelMedium?.copyWith(
                      color: EditorTheme.muted,
                      fontWeight: FontWeight.w600,
                    ),
              ),
              const SizedBox(height: 6),
              for (final entry in grouped[category]!)
                _ModelManagerRow(
                  entry: entry,
                  enabled: widget.enabled,
                  onInstall: () => _install(entry.id),
                  onUninstall: () => _uninstall(entry),
                ),
              const SizedBox(height: 12),
            ],
      ],
    );
  }
}

class _ModelManagerRow extends StatelessWidget {
  const _ModelManagerRow({
    required this.entry,
    required this.enabled,
    required this.onInstall,
    required this.onUninstall,
  });

  final ModelInstallStatus entry;
  final bool enabled;
  final VoidCallback onInstall;
  final VoidCallback onUninstall;

  @override
  Widget build(BuildContext context) {
    final showInstall = !entry.installed && !entry.downloading;
    final showUninstall = entry.installed && !entry.downloading;

    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: DecoratedBox(
        decoration: BoxDecoration(
          border: Border.all(color: EditorTheme.border),
          borderRadius: BorderRadius.circular(8),
          color: EditorTheme.panelElev,
        ),
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          entry.label,
                          style: EditorTheme.uiText(
                            fontSize: 14,
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                        if (entry.description.isNotEmpty) ...[
                          const SizedBox(height: 2),
                          Text(
                            entry.description,
                            style: EditorTheme.uiText(
                              color: EditorTheme.muted,
                              fontSize: 12,
                            ),
                          ),
                        ],
                        if (entry.installed && entry.sizeBytes != null) ...[
                          const SizedBox(height: 4),
                          Text(
                            formatModelBytes(entry.sizeBytes!),
                            style: EditorTheme.uiText(
                              color: EditorTheme.muted,
                              fontSize: 11,
                            ),
                          ),
                        ],
                      ],
                    ),
                  ),
                  const SizedBox(width: 8),
                  _StatusBadge(entry: entry),
                  if (showInstall) ...[
                    const SizedBox(width: 8),
                    FilledButton.tonal(
                      onPressed: enabled ? onInstall : null,
                      style: FilledButton.styleFrom(
                        visualDensity: VisualDensity.compact,
                        padding: const EdgeInsets.symmetric(
                          horizontal: 12,
                          vertical: 8,
                        ),
                      ),
                      child: const Text('Install'),
                    ),
                  ],
                  if (showUninstall) ...[
                    const SizedBox(width: 8),
                    OutlinedButton(
                      onPressed: enabled ? onUninstall : null,
                      style: OutlinedButton.styleFrom(
                        visualDensity: VisualDensity.compact,
                        padding: const EdgeInsets.symmetric(
                          horizontal: 12,
                          vertical: 8,
                        ),
                      ),
                      child: const Text('Uninstall'),
                    ),
                  ],
                ],
              ),
              if (entry.downloading) ...[
                const SizedBox(height: 8),
                if (entry.progress != null)
                  LinearProgressIndicator(
                    value: (entry.progress!.clamp(0, 100)) / 100,
                    minHeight: 4,
                    borderRadius: BorderRadius.circular(2),
                  )
                else
                  const LinearProgressIndicator(minHeight: 4),
                if (entry.downloadMessage != null) ...[
                  const SizedBox(height: 4),
                  Text(
                    entry.downloadMessage!,
                    style: EditorTheme.uiText(
                      color: EditorTheme.muted,
                      fontSize: 11,
                    ),
                  ),
                ],
              ],
            ],
          ),
        ),
      ),
    );
  }
}

class _StatusBadge extends StatelessWidget {
  const _StatusBadge({required this.entry});

  final ModelInstallStatus entry;

  @override
  Widget build(BuildContext context) {
    late final Color color;
    late final String label;

    if (entry.downloading) {
      color = EditorTheme.accent;
      label = entry.progress != null
          ? 'Downloading ${entry.progress!.round()}%'
          : 'Downloading...';
    } else if (entry.installed) {
      color = EditorTheme.success;
      label = 'Installed';
    } else {
      color = EditorTheme.muted;
      label = 'Not installed';
    }

    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.15),
        borderRadius: BorderRadius.circular(999),
        border: Border.all(color: color.withValues(alpha: 0.45)),
      ),
      child: Text(
        label,
        style: EditorTheme.uiText(
          color: color,
          fontSize: 11,
          fontWeight: FontWeight.w600,
        ),
      ),
    );
  }
}
