import 'package:autolabel/providers/app_state_provider.dart';
import 'package:autolabel/ui/widgets/prompt_field.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

class PipelinePromptFields extends StatelessWidget {
  const PipelinePromptFields({
    super.key,
    this.showMiningPrompt = false,
    this.enabled = true,
  });

  final bool showMiningPrompt;
  final bool enabled;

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
              labelText: 'Download prompt',
              hintText: 'e.g. street with cars',
              onChanged: state.setPrompt,
            ),
          PromptField(
            enabled: enabled,
            labelText: 'Things prompt (instances)',
            hintText: 'e.g. car, person, bicycle',
            onChanged: state.setThingsPrompt,
          ),
          PromptField(
            enabled: enabled,
            labelText: 'Stuff prompt (semantic)',
            hintText: 'e.g. sky, road, grass, building',
            bottomSpacing: 0,
            onChanged: state.setStuffPrompt,
          ),
        ],
      );
    }

    return PromptField(
      enabled: enabled,
      labelText: showMiningPrompt ? 'Prompt' : 'Prompt / class name',
      hintText: 'e.g. red sports car',
      bottomSpacing: 0,
      onChanged: state.setPrompt,
    );
  }
}
