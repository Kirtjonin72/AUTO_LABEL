import 'dart:io';

import 'package:autolabel/core/editor_theme.dart';
import 'package:autolabel/providers/app_state_provider.dart';
import 'package:autolabel/ui/widgets/manage_models_link.dart';
import 'package:autolabel/ui/widgets/model_manager_list.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

class ModelsWorkspace extends StatefulWidget {
  const ModelsWorkspace({super.key});

  @override
  State<ModelsWorkspace> createState() => _ModelsWorkspaceState();
}

class _ModelsWorkspaceState extends State<ModelsWorkspace> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) {
        return;
      }
      context.read<AppStateProvider>().refreshModelStatus();
    });
  }

  void _showStorageLocations(
    String? checkpointsDir,
    String? hfCacheDir,
  ) {
    showDialog<void>(
      context: context,
      builder: (context) => AlertDialog(
        backgroundColor: EditorTheme.panelElev,
        title: Text(
          'Storage locations',
          style: EditorTheme.uiText(fontWeight: FontWeight.w600),
        ),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            if (checkpointsDir != null) ...[
              _StorageLocationRow(label: 'SAM checkpoints', path: checkpointsDir),
              const SizedBox(height: 12),
            ],
            if (hfCacheDir != null)
              _StorageLocationRow(
                label: 'Florence & CLIP cache',
                path: hfCacheDir,
              ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Close'),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppStateProvider>();
    final totalModels = state.modelInstallEntries.length;
    final installed = state.modelsInstalledCount;
    final checkpointsDir = state.modelsCheckpointsDir;
    final hfCacheDir = state.modelsHfCacheDir;
    final hasPaths = checkpointsDir != null || hfCacheDir != null;

    return ListView(
      padding: const EdgeInsets.fromLTRB(32, 28, 32, 40),
      children: [
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Text(
                        'AI Model Manager',
                        style: Theme.of(context)
                            .textTheme
                            .headlineMedium
                            ?.copyWith(
                              fontWeight: FontWeight.w700,
                              letterSpacing: -0.3,
                            ),
                      ),
                      if (hasPaths) ...[
                        const SizedBox(width: 10),
                        _StorageChip(
                          onTap: () => _showStorageLocations(
                            checkpointsDir,
                            hfCacheDir,
                          ),
                        ),
                      ],
                    ],
                  ),
                  const SizedBox(height: 6),
                  Text(
                    'Install or remove model weights.',
                    style: EditorTheme.uiText(
                      color: EditorTheme.muted,
                      fontSize: 15,
                    ),
                  ),
                ],
              ),
            ),
            if (totalModels > 0) ...[
              const SizedBox(width: 16),
              _SummaryBadge(
                installed: installed,
                total: totalModels,
                sizeBytes: state.modelsTotalSizeBytes,
              ),
            ],
          ],
        ),
        if (state.isRunningAgent) ...[
          const SizedBox(height: 12),
          Text(
            'Model changes are disabled while labeling or downloading runs.',
            style: EditorTheme.uiText(
              color: EditorTheme.danger,
              fontSize: 12,
            ),
          ),
        ],
        const SizedBox(height: 28),
        ModelManagerList(enabled: state.canManageModels),
      ],
    );
  }
}

class _StorageChip extends StatelessWidget {
  const _StorageChip({required this.onTap});

  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return Material(
      color: EditorTheme.panelElev,
      borderRadius: BorderRadius.circular(6),
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(6),
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(6),
            border: Border.all(color: EditorTheme.border),
          ),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Icon(
                Icons.folder_outlined,
                size: 14,
                color: EditorTheme.muted,
              ),
              const SizedBox(width: 4),
              Text(
                'Storage',
                style: EditorTheme.uiText(
                  color: EditorTheme.muted,
                  fontSize: 13,
                  fontWeight: FontWeight.w500,
                ),
              ),
              const Icon(
                Icons.expand_more,
                size: 14,
                color: EditorTheme.muted,
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _SummaryBadge extends StatelessWidget {
  const _SummaryBadge({
    required this.installed,
    required this.total,
    required this.sizeBytes,
  });

  final int installed;
  final int total;
  final int sizeBytes;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
      decoration: BoxDecoration(
        color: EditorTheme.panelElev,
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: EditorTheme.border),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          const Icon(
            Icons.sd_storage_outlined,
            size: 15,
            color: EditorTheme.muted,
          ),
          const SizedBox(width: 8),
          Text(
            '$installed/$total Models  ·  ${formatModelBytes(sizeBytes)}',
            style: EditorTheme.uiText(
              fontSize: 14,
              color: EditorTheme.muted,
            ),
          ),
        ],
      ),
    );
  }
}

class _StorageLocationRow extends StatelessWidget {
  const _StorageLocationRow({required this.label, required this.path});

  final String label;
  final String path;

  Future<void> _openFolder(BuildContext context) async {
    try {
      await Directory(path).create(recursive: true);
      await Process.run('explorer.exe', [path]);
    } catch (error) {
      if (context.mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Could not open folder: $error')),
        );
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          label,
          style: EditorTheme.uiText(
            color: EditorTheme.muted,
            fontSize: 11,
            fontWeight: FontWeight.w600,
          ),
        ),
        const SizedBox(height: 4),
        Row(
          children: [
            Expanded(
              child: SelectableText(
                path,
                style: EditorTheme.uiText(fontSize: 12),
              ),
            ),
            const SizedBox(width: 8),
            IconButton(
              tooltip: 'Open in Explorer',
              visualDensity: VisualDensity.compact,
              icon: const Icon(Icons.folder_open, size: 18),
              onPressed: () => _openFolder(context),
            ),
          ],
        ),
      ],
    );
  }
}
