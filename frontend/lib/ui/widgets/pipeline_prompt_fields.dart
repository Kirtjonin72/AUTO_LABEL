import 'package:autolabel/providers/app_state_provider.dart';
import 'package:autolabel/ui/widgets/prompt_field.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

class PipelinePromptFields extends StatelessWidget {
  const PipelinePromptFields({
    super.key,
    this.showMiningPrompt = false,
    this.enabled = true,
    this.minimal = false,
  });

  final bool showMiningPrompt;
  final bool enabled;
  final bool minimal;

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppStateProvider>();
    final panoptic = state.pipelineMode == 'panoptic';

    if (panoptic) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (showMiningPrompt)
            PromptField(
              enabled: enabled,
              labelText: minimal ? 'Search' : 'Download prompt',
              hintText: 'e.g. street with cars',
              value: state.prompt,
              onChanged: state.setPrompt,
            ),
          PromptField(
            enabled: enabled,
            labelText: minimal ? 'Things' : 'Things prompt (instances)',
            hintText: 'e.g. car, person, bicycle',
            value: state.thingsPrompt,
            onChanged: state.setThingsPrompt,
          ),
          PromptField(
            enabled: enabled,
            labelText: minimal ? 'Stuff' : 'Stuff prompt (semantic)',
            hintText: 'e.g. sky, road, grass, building',
            value: state.stuffPrompt,
            bottomSpacing: 0,
            onChanged: state.setStuffPrompt,
          ),
        ],
      );
    }

    return PromptField(
      enabled: enabled,
      labelText: minimal
          ? (showMiningPrompt ? 'Search' : 'Classes')
          : (showMiningPrompt ? 'Prompt' : 'Prompt / class name'),
      hintText: 'e.g. red sports car',
      value: state.prompt,
      bottomSpacing: 0,
      onChanged: state.setPrompt,
    );
  }
}
