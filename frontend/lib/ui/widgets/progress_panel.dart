import 'package:autolabel/core/editor_theme.dart';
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
    final error = progress.message?.trim();
    final detail = progress.detail?.trim();
    final isActive =
        progress.phase == AgentPhase.mining || progress.phase == AgentPhase.labeling;
    final isCompleted = progress.phase == AgentPhase.completed;

    final Widget statusLine;
    if (error != null && error.isNotEmpty) {
      statusLine = Text(
        error,
        style: TextStyle(color: Theme.of(context).colorScheme.error),
      );
    } else if ((isActive || isCompleted) &&
        detail != null &&
        detail.isNotEmpty) {
      statusLine = Text(
        detail,
        style: Theme.of(context).textTheme.bodySmall?.copyWith(
              color: EditorTheme.muted,
            ),
      );
    } else {
      final idle = state.statusMessage?.trim();
      statusLine = Text(idle?.isNotEmpty == true ? idle! : 'Waiting...');
    }

    final showProgressBar = isActive && progress.target > 0;

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('Status', style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 8),
            statusLine,
            if (showProgressBar) ...[
              const SizedBox(height: 12),
              LinearProgressIndicator(
                value: progress.target == 0 ? null : progress.ratio,
              ),
              const SizedBox(height: 8),
              Text(_phaseLabel(progress)),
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
