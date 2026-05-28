import 'package:autolabel/models/agent_progress.dart';
import 'package:autolabel/providers/app_state_provider.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

class ProgressPanel extends StatelessWidget {
  const ProgressPanel({super.key});

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppStateProvider>();
    final progress = state.progress;

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('Status', style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 8),
            Text(state.statusMessage ?? 'Waiting...'),
            if (progress.detail != null && progress.detail!.isNotEmpty) ...[
              const SizedBox(height: 6),
              Text(
                progress.detail!,
                style: Theme.of(context).textTheme.bodySmall,
              ),
            ],
            const SizedBox(height: 12),
            LinearProgressIndicator(
              value: progress.target == 0 ? null : progress.ratio,
            ),
            const SizedBox(height: 8),
            Text(_phaseLabel(progress)),
            if (progress.message != null) ...[
              const SizedBox(height: 8),
              Text(
                progress.message!,
                style: TextStyle(color: Theme.of(context).colorScheme.error),
              ),
            ],
          ],
        ),
      ),
    );
  }

  String _phaseLabel(AgentProgress progress) {
    return switch (progress.phase) {
      AgentPhase.idle => 'Idle',
      AgentPhase.mining => 'Mining ${progress.current}/${progress.target}',
      AgentPhase.labeling when progress.current == 0 && progress.target > 0 =>
        'Preparing labels...',
      AgentPhase.labeling => 'Labeling ${progress.current}/${progress.target}',
      AgentPhase.completed => 'Completed ${progress.target}/${progress.target}',
      AgentPhase.error => 'Error',
    };
  }
}
