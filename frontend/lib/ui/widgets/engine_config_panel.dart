import 'package:autolabel/core/constants.dart';
import 'package:autolabel/core/editor_theme.dart';
import 'package:autolabel/providers/app_state_provider.dart';
import 'package:autolabel/ui/widgets/editor_dropdown.dart';
import 'package:autolabel/ui/widgets/manage_models_link.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

class EngineConfigPanel extends StatelessWidget {
  const EngineConfigPanel({super.key});

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppStateProvider>();
    final running = state.isRunningAgent;
    final showSegmentationModel = state.pipelineMode != 'detection';
    final usesFlorence = state.usesFlorenceForLabeling;

    if (!showSegmentationModel && !usesFlorence) {
      return const SizedBox.shrink();
    }

    final children = <Widget>[];

    if (showSegmentationModel) {
      final segmentationModelItems = AppConstants.createSegmentationModels;
      final storedModel = state.engineConfig.segmentationModel;
      final selectedSegmentationModel =
          storedModel != null && segmentationModelItems.contains(storedModel)
              ? storedModel
              : 'sam2-small';

      String segmentationLabel(String id) =>
          '${AppConstants.createSegmentationModelLabel(id)}'
          '${modelDropdownSuffix(state, id)}';

      if (storedModel == null ||
          storedModel == 'none' ||
          !segmentationModelItems.contains(storedModel)) {
        WidgetsBinding.instance.addPostFrameCallback((_) {
          if (context.mounted) {
            context.read<AppStateProvider>().setSegmentationModel('sam2-small');
          }
        });
      }

      children.addAll([
        Text(
          'Segmentation model',
          style: EditorTheme.sectionHeaderStyle(context),
        ),
        const SizedBox(height: 8),
        EditorDropdown(
          value: selectedSegmentationModel,
          items: segmentationModelItems,
          itemLabel: segmentationLabel,
          enabled: !running,
          onChanged: state.setSegmentationModel,
        ),
      ]);
    }

    if (usesFlorence) {
      final detectionModelItems = AppConstants.detectionModels;
      final storedDetection = state.engineConfig.detectionModel;
      final selectedDetectionModel =
          detectionModelItems.contains(storedDetection)
              ? storedDetection
              : 'florence-2-base';

      String detectionLabel(String id) =>
          '${AppConstants.detectionModelLabel(id)}'
          '${modelDropdownSuffix(state, id)}';

      if (!detectionModelItems.contains(storedDetection)) {
        WidgetsBinding.instance.addPostFrameCallback((_) {
          if (context.mounted) {
            context
                .read<AppStateProvider>()
                .setDetectionModel('florence-2-base');
          }
        });
      }

      if (children.isNotEmpty) {
        children.add(const SizedBox(height: 12));
      }
      children.addAll([
        Text(
          'Detection model',
          style: EditorTheme.sectionHeaderStyle(context),
        ),
        const SizedBox(height: 8),
        EditorDropdown(
          value: selectedDetectionModel,
          items: detectionModelItems,
          itemLabel: detectionLabel,
          enabled: !running,
          onChanged: state.setDetectionModel,
        ),
      ]);
    }

    children.addAll([
      const SizedBox(height: 8),
      ManageModelsLink(enabled: !running),
    ]);

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: children,
    );
  }
}
