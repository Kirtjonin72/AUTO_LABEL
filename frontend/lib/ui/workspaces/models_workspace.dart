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

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppStateProvider>();
    final totalModels = state.modelInstallEntries.length;
    final installed = state.modelsInstalledCount;
    final checkpointsDir = state.modelsCheckpointsDir;

    return ListView(
      padding: const EdgeInsets.all(24),
      children: [
        Text(
          'AI Models',
          style: Theme.of(context).textTheme.headlineSmall,
        ),
        const SizedBox(height: 8),
        Text(
          'Install or remove segmentation, detection, and download-filter models.',
          style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                color: Theme.of(context).colorScheme.onSurface
                    .withValues(alpha: 0.72),
              ),
        ),
        if (checkpointsDir != null) ...[
          const SizedBox(height: 8),
          Text(
            'Checkpoints: $checkpointsDir',
            style: Theme.of(context).textTheme.bodySmall?.copyWith(
                  color: Theme.of(context).colorScheme.onSurface
                      .withValues(alpha: 0.55),
                ),
          ),
        ],
        const SizedBox(height: 12),
        Text(
          totalModels == 0
              ? 'Loading...'
              : '$installed of $totalModels installed · '
                  '${formatModelBytes(state.modelsTotalSizeBytes)} on disk',
          style: Theme.of(context).textTheme.titleSmall,
        ),
        if (state.isRunningAgent) ...[
          const SizedBox(height: 12),
          Text(
            'Labeling or downloading is in progress. Model management is '
            'disabled until it finishes.',
            style: Theme.of(context).textTheme.bodySmall?.copyWith(
                  color: Theme.of(context).colorScheme.error,
                ),
          ),
        ],
        const SizedBox(height: 20),
        ModelManagerList(enabled: state.canManageModels),
      ],
    );
  }
}
