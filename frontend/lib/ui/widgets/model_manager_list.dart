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
          LayoutBuilder(
            builder: (context, constraints) {
              final sections = <Widget>[];
              var sectionIndex = 0;
              for (final category in _categoryOrder) {
                final categoryEntries = grouped[category];
                if (categoryEntries == null) {
                  continue;
                }
                if (sectionIndex > 0) {
                  sections.add(
                    const Divider(height: 1, color: EditorTheme.border),
                  );
                }
                sections.add(
                  _CategorySection(
                    title: _categoryLabels[category] ?? category,
                    note: _categoryNote(category),
                    entries: categoryEntries,
                    maxWidth: constraints.maxWidth,
                    enabled: widget.enabled,
                    onInstall: _install,
                    onUninstall: _uninstall,
                  ),
                );
                sectionIndex++;
              }

              return DecoratedBox(
                decoration: BoxDecoration(
                  color: EditorTheme.panelElev,
                  borderRadius: BorderRadius.circular(10),
                  border: Border.all(color: EditorTheme.border),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: sections,
                ),
              );
            },
          ),
      ],
    );
  }

  String? _categoryNote(String category) {
    if (category == 'sam3') {
      // Gated repo: users must request access on Hugging Face and set HF_TOKEN.
      return 'Requires Hugging Face access (gated model)';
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

/// Column count that avoids orphan gaps (e.g. 4 models → 4 or 2+2, not 3+1).
int _columnCount(int itemCount, double maxWidth) {
  if (itemCount <= 1) {
    return 1;
  }
  if (maxWidth >= 560 && itemCount <= 4) {
    return itemCount;
  }
  if (itemCount.isEven) {
    return 2;
  }
  if (itemCount == 3) {
    return 3;
  }
  return 2;
}

class _CategorySection extends StatelessWidget {
  const _CategorySection({
    required this.title,
    this.note,
    required this.entries,
    required this.maxWidth,
    required this.enabled,
    required this.onInstall,
    required this.onUninstall,
  });

  final String title;
  final String? note;
  final List<ModelInstallStatus> entries;
  final double maxWidth;
  final bool enabled;
  final Future<void> Function(String modelId) onInstall;
  final Future<void> Function(ModelInstallStatus entry) onUninstall;

  @override
  Widget build(BuildContext context) {
    final columns = _columnCount(entries.length, maxWidth);
    const gap = 12.0;
    final rows = <Widget>[];

    for (var i = 0; i < entries.length; i += columns) {
      final rowEntries = entries.sublist(
        i,
        i + columns > entries.length ? entries.length : i + columns,
      );
      rows.add(
        Padding(
          padding: EdgeInsets.only(
            left: 16,
            right: 16,
            top: i == 0 ? 12 : 0,
            bottom: gap,
          ),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              for (var j = 0; j < rowEntries.length; j++) ...[
                if (j > 0) const SizedBox(width: gap),
                Expanded(
                  child: _ModelTile(
                    entry: rowEntries[j],
                    enabled: enabled,
                    onInstall: () => onInstall(rowEntries[j].id),
                    onUninstall: () => onUninstall(rowEntries[j]),
                  ),
                ),
              ],
            ],
          ),
        ),
      );
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 16, 16, 6),
          child: Row(
            children: [
              Text(
                title,
                style: EditorTheme.uiText(
                  fontSize: 14,
                  fontWeight: FontWeight.w600,
                  color: EditorTheme.muted,
                ),
              ),
              if (note != null) ...[
                Text(
                  '  ·  $note',
                  style: EditorTheme.uiText(
                    fontSize: 13,
                    color: EditorTheme.muted.withValues(alpha: 0.8),
                  ),
                ),
              ],
            ],
          ),
        ),
        ...rows,
        const SizedBox(height: 8),
      ],
    );
  }
}

class _ModelTile extends StatelessWidget {
  const _ModelTile({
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
    final showRemove = entry.installed && !entry.downloading;

    return DecoratedBox(
      decoration: BoxDecoration(
        color: EditorTheme.panelBg,
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: EditorTheme.border),
      ),
      child: Padding(
        padding: const EdgeInsets.all(16),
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
                          fontSize: 15,
                          fontWeight: FontWeight.w600,
                        ),
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                      ),
                      const SizedBox(height: 6),
                      Text(
                        _metaLine(entry),
                        style: EditorTheme.uiText(
                          color: EditorTheme.muted,
                          fontSize: 13,
                        ),
                      ),
                    ],
                  ),
                ),
                if (showInstall)
                  TextButton(
                    onPressed: enabled ? onInstall : null,
                    style: TextButton.styleFrom(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 14,
                        vertical: 8,
                      ),
                    ),
                    child: Text(
                      'Install',
                      style: EditorTheme.uiText(
                        fontSize: 14,
                        fontWeight: FontWeight.w500,
                      ),
                    ),
                  )
                else if (showRemove)
                  IconButton(
                    onPressed: enabled ? onUninstall : null,
                    padding: EdgeInsets.zero,
                    constraints: const BoxConstraints(
                      minWidth: 36,
                      minHeight: 36,
                    ),
                    icon: Icon(
                      Icons.delete_outline,
                      size: 20,
                      color: enabled ? EditorTheme.muted : EditorTheme.border,
                    ),
                    tooltip: 'Remove',
                  ),
              ],
            ),
            const SizedBox(height: 12),
            _StatusLine(entry: entry),
            if (entry.downloading) ...[
              const SizedBox(height: 12),
              LinearProgressIndicator(
                value: entry.progress != null && entry.progress! > 0
                    ? (entry.progress!.clamp(0, 100)) / 100
                    : null,
                minHeight: 3,
                backgroundColor: EditorTheme.border,
                color: EditorTheme.muted,
              ),
              if (entry.downloadMessage != null) ...[
                const SizedBox(height: 4),
                Text(
                  entry.downloadMessage!,
                  style: EditorTheme.uiText(
                    color: EditorTheme.muted,
                    fontSize: 10,
                  ),
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                ),
              ],
            ],
          ],
        ),
      ),
    );
  }

  String _metaLine(ModelInstallStatus entry) {
    if (entry.installed && entry.sizeBytes != null) {
      return formatModelBytes(entry.sizeBytes!);
    }
    if (entry.downloading) {
      return 'Downloading';
    }
    return 'Not on disk';
  }
}

class _StatusLine extends StatelessWidget {
  const _StatusLine({required this.entry});

  final ModelInstallStatus entry;

  @override
  Widget build(BuildContext context) {
    late final Color dot;
    late final String label;

    if (entry.downloading) {
      dot = EditorTheme.muted;
      label = entry.progress != null && entry.progress! > 0
          ? '${entry.progress!.round()}%'
          : 'In progress';
    } else if (entry.installed) {
      dot = EditorTheme.success;
      label = 'Installed';
    } else {
      dot = EditorTheme.border;
      label = 'Not installed';
    }

    return Row(
      children: [
        Container(
          width: 7,
          height: 7,
          decoration: BoxDecoration(shape: BoxShape.circle, color: dot),
        ),
        const SizedBox(width: 8),
        Text(
          label,
          style: EditorTheme.uiText(
            color: EditorTheme.muted,
            fontSize: 13,
          ),
        ),
      ],
    );
  }
}
