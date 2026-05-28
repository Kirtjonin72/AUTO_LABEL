import 'package:autolabel/core/constants.dart';
import 'package:autolabel/core/editor_theme.dart';
import 'package:autolabel/providers/app_state_provider.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

class EngineConfigPanel extends StatelessWidget {
  const EngineConfigPanel({super.key});

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppStateProvider>();
    final running = state.isRunningAgent;
    final pipelineModes = state.availablePipelineModes;
    final showSegmentationModel = pipelineModes.any((mode) => mode != 'detection');
    final segmentationModelItems = AppConstants.createSegmentationModels;
    final storedModel = state.engineConfig.segmentationModel;
    final selectedSegmentationModel =
        storedModel != null && segmentationModelItems.contains(storedModel)
            ? storedModel
            : 'sam2-small';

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

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(
              'Segmentation & pipeline',
              style: Theme.of(context).textTheme.titleMedium,
            ),
            if (showSegmentationModel) ...[
              const SizedBox(height: 16),
              _DropdownField(
                label: 'Segmentation model',
                value: selectedSegmentationModel,
                items: segmentationModelItems,
                itemLabel: AppConstants.segmentationModelLabel,
                enabled: !running,
                onChanged: state.setSegmentationModel,
              ),
            ],
            const SizedBox(height: 12),
            _DropdownField(
              label: 'Pipeline mode',
              value: pipelineModes.contains(state.pipelineMode)
                  ? state.pipelineMode
                  : pipelineModes.first,
              items: pipelineModes,
              itemLabel: AppConstants.pipelineModeLabel,
              enabled: !running && pipelineModes.length > 1,
              onChanged: state.setPipelineMode,
            ),
          ],
        ),
      ),
    );
  }
}

class _DropdownField extends StatelessWidget {
  const _DropdownField({
    required this.label,
    required this.value,
    required this.items,
    required this.itemLabel,
    required this.onChanged,
    this.enabled = true,
  });

  final String label;
  final String value;
  final List<String> items;
  final String Function(String) itemLabel;
  final ValueChanged<String> onChanged;
  final bool enabled;

  static const _labelWidth = 132.0;

  @override
  Widget build(BuildContext context) {
    return Row(
      crossAxisAlignment: CrossAxisAlignment.center,
      children: [
        SizedBox(
          width: _labelWidth,
          child: Text(
            label,
            style: Theme.of(context).textTheme.labelLarge?.copyWith(
                  color: EditorTheme.muted,
                ),
          ),
        ),
        const SizedBox(width: 16),
        Expanded(
          child: DecoratedBox(
            decoration: BoxDecoration(
              color: EditorTheme.panelBg,
              borderRadius: BorderRadius.circular(8),
              border: Border.all(color: EditorTheme.border),
            ),
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 12),
              child: DropdownButtonHideUnderline(
                child: DropdownButton<String>(
                  isExpanded: true,
                  value: value,
                  dropdownColor: EditorTheme.panelElev,
                  iconEnabledColor: EditorTheme.muted,
                  style: const TextStyle(
                    color: EditorTheme.text,
                    fontSize: 13,
                  ),
                  items: items
                      .map(
                        (item) => DropdownMenuItem(
                          value: item,
                          child: Text(
                            itemLabel(item),
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                      )
                      .toList(),
                  onChanged: enabled
                      ? (next) {
                          if (next != null) {
                            onChanged(next);
                          }
                        }
                      : null,
                ),
              ),
            ),
          ),
        ),
      ],
    );
  }
}
