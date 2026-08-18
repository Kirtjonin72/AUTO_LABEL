import 'package:autolabel/models/app_workspace.dart';
import 'package:autolabel/providers/app_state_provider.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

/// Optional suffix for dropdown labels when a model is not installed.
String modelDropdownSuffix(AppStateProvider state, String modelId) {
  if (state.isModelInstalled(modelId)) {
    return '';
  }
  return ' (not installed)';
}

class ManageModelsLink extends StatelessWidget {
  const ManageModelsLink({
    super.key,
    this.enabled = true,
    this.hint,
    this.showFlorenceInstallHint = true,
  });

  final bool enabled;
  final String? hint;
  /// Florence-2 is used in Create/pipeline labeling, not editor point-click SAM.
  final bool showFlorenceInstallHint;

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppStateProvider>();

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (hint != null) ...[
          Text(
            hint!,
            style: Theme.of(context).textTheme.bodySmall?.copyWith(
                  color: Theme.of(context).colorScheme.error,
                ),
          ),
          const SizedBox(height: 4),
        ],
        TextButton.icon(
          onPressed: enabled
              ? () => context
                  .read<AppStateProvider>()
                  .setWorkspace(AppWorkspace.models)
              : null,
          icon: const Icon(Icons.memory_outlined, size: 18),
          label: const Text('Manage models'),
        ),
        if (!state.selectedSegmentationModelInstalled &&
            state.engineConfig.segmentationModel != null &&
            state.engineConfig.segmentationModel != 'none') ...[
          const SizedBox(height: 2),
          Text(
            'The selected segmentation model is not installed. Open the Models tab and tap Install '
            'before labeling.',
            style: Theme.of(context).textTheme.bodySmall?.copyWith(
                  color: Theme.of(context)
                      .colorScheme
                      .onSurface
                      .withValues(alpha: 0.65),
                ),
          ),
        ],
        if (showFlorenceInstallHint &&
            state.showLabelingConfig &&
            state.usesFlorenceForLabeling &&
            !state.selectedDetectionModelInstalled) ...[
          const SizedBox(height: 2),
          Text(
            'The selected Florence-2 model is not installed. Open the Models tab and tap Install '
            'before labeling.',
            style: Theme.of(context).textTheme.bodySmall?.copyWith(
                  color: Theme.of(context)
                      .colorScheme
                      .onSurface
                      .withValues(alpha: 0.65),
                ),
          ),
        ],
      ],
    );
  }
}

String formatModelBytes(int bytes) {
  if (bytes <= 0) {
    return '0 B';
  }
  if (bytes < 1024 * 1024) {
    return '${(bytes / 1024).toStringAsFixed(1)} KB';
  }
  if (bytes < 1024 * 1024 * 1024) {
    return '${(bytes / (1024 * 1024)).toStringAsFixed(1)} MB';
  }
  return '${(bytes / (1024 * 1024 * 1024)).toStringAsFixed(2)} GB';
}
