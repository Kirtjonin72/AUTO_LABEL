import 'package:autolabel/core/constants.dart';
import 'package:autolabel/core/editor_theme.dart';
import 'package:autolabel/providers/app_state_provider.dart';
import 'package:autolabel/ui/widgets/editor_dropdown.dart';
import 'package:autolabel/ui/widgets/manage_models_link.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

/// Segmentation model picker for the editor sidebar.
class EditorSamModelSelector extends StatelessWidget {
  const EditorSamModelSelector({
    super.key,
    required this.value,
    required this.onChanged,
    this.enabled = true,
  });

  final String value;
  final ValueChanged<String> onChanged;
  final bool enabled;

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppStateProvider>();

    String modelLabel(String id) => '${AppConstants.segmentationModelLabel(id)}'
        '${modelDropdownSuffix(state, id)}';

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          'Model',
          style: Theme.of(context).textTheme.labelLarge?.copyWith(
                color: EditorTheme.muted,
              ),
        ),
        const SizedBox(height: 8),
        EditorDropdown(
          value: value,
          items: AppConstants.samSegmentationModels,
          itemLabel: modelLabel,
          enabled: enabled,
          onChanged: onChanged,
        ),
        const SizedBox(height: 8),
        ManageModelsLink(enabled: enabled, showFlorenceInstallHint: false),
      ],
    );
  }
}
