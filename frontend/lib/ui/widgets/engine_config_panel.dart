import 'package:autolabel/core/constants.dart';
import 'package:autolabel/core/editor_theme.dart';
import 'package:autolabel/providers/app_state_provider.dart';
import 'package:autolabel/ui/widgets/editor_dropdown.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

class EngineConfigPanel extends StatelessWidget {
  const EngineConfigPanel({super.key, this.embedded = false});

  final bool embedded;

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppStateProvider>();
    final running = state.isRunningAgent;
    final showSegmentationModel = state.pipelineMode != 'detection';
    final segmentationModelItems = AppConstants.createSegmentationModels;
    final storedModel = state.engineConfig.segmentationModel;
    final selectedSegmentationModel =
        storedModel != null && segmentationModelItems.contains(storedModel)
            ? storedModel
            : 'sam2-small';
    String modelLabel(String id) => AppConstants.createSegmentationModelLabel(id);

    if (showSegmentationModel &&
        (storedModel == null ||
            storedModel == 'none' ||
            !segmentationModelItems.contains(storedModel))) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (context.mounted) {
          context.read<AppStateProvider>().setSegmentationModel('sam2-small');
        }
      });
    }

    if (!showSegmentationModel) {
      return const SizedBox.shrink();
    }

    final content = Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (embedded) ...[
          Text(
            'Model',
            style: EditorTheme.sectionHeaderStyle(context),
          ),
          const SizedBox(height: 8),
          EditorDropdown(
            value: selectedSegmentationModel,
            items: segmentationModelItems,
            itemLabel: modelLabel,
            enabled: !running,
            onChanged: state.setSegmentationModel,
          ),
        ] else ...[
          Text(
            'Model',
            style: Theme.of(context).textTheme.titleMedium,
          ),
          const SizedBox(height: 16),
          Row(
            crossAxisAlignment: CrossAxisAlignment.center,
            children: [
              SizedBox(
                width: 132,
                child: Text(
                  'Model',
                  style: Theme.of(context).textTheme.labelLarge?.copyWith(
                        color: EditorTheme.muted,
                      ),
                ),
              ),
              const SizedBox(width: 16),
              Expanded(
                child: EditorDropdown(
                  value: selectedSegmentationModel,
                  items: segmentationModelItems,
                  itemLabel: modelLabel,
                  enabled: !running,
                  onChanged: state.setSegmentationModel,
                ),
              ),
            ],
          ),
        ],
      ],
    );

    if (embedded) {
      return content;
    }

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: content,
      ),
    );
  }
}
