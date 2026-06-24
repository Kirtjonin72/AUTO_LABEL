import 'package:autolabel/core/editor_theme.dart';
import 'package:autolabel/models/app_workspace.dart';
import 'package:autolabel/models/agent_progress.dart';
import 'package:autolabel/providers/app_state_provider.dart';
import 'package:autolabel/ui/editor/easy_label_editor.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

class EditorWorkspace extends StatelessWidget {
  const EditorWorkspace({super.key});

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppStateProvider>();

    return Stack(
      fit: StackFit.expand,
      children: [
        const EasyLabelEditor(),
        if (state.isEditorBlocked) const _EditorBlockedOverlay(),
      ],
    );
  }
}

class _EditorBlockedOverlay extends StatelessWidget {
  const _EditorBlockedOverlay();

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppStateProvider>();
    final progress = state.progress;
    final detail = progress.detail?.trim();
    final showProgress = progress.target > 0 &&
        (progress.phase == AgentPhase.labeling ||
            progress.phase == AgentPhase.mining);

    return Material(
      color: EditorTheme.pageBg.withValues(alpha: 0.92),
      child: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 420),
          child: Padding(
            padding: const EdgeInsets.all(32),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                const CircularProgressIndicator(color: EditorTheme.accent),
                const SizedBox(height: 24),
                Text(
                  'Editor locked',
                  style: Theme.of(context).textTheme.titleLarge?.copyWith(
                        color: EditorTheme.text,
                      ),
                  textAlign: TextAlign.center,
                ),
                const SizedBox(height: 12),
                Text(
                  'Automatic labeling is running. The editor will unlock when '
                  'labeling finishes or you stop it from Create.',
                  style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                        color: EditorTheme.muted,
                        height: 1.45,
                      ),
                  textAlign: TextAlign.center,
                ),
                if (detail != null && detail.isNotEmpty) ...[
                  const SizedBox(height: 16),
                  Text(
                    detail,
                    style: Theme.of(context).textTheme.bodySmall?.copyWith(
                          color: EditorTheme.muted,
                        ),
                    textAlign: TextAlign.center,
                  ),
                ],
                if (showProgress) ...[
                  const SizedBox(height: 20),
                  LinearProgressIndicator(
                    value: progress.ratio,
                    color: EditorTheme.accent,
                  ),
                  const SizedBox(height: 8),
                  Text(
                    progress.phase == AgentPhase.mining
                        ? 'Downloading ${progress.current}/${progress.target}'
                        : progress.current == 0
                            ? 'Preparing labels...'
                            : 'Labeling ${progress.current}/${progress.target}',
                    style: Theme.of(context).textTheme.bodySmall?.copyWith(
                          color: EditorTheme.muted,
                        ),
                  ),
                ],
                const SizedBox(height: 24),
                FilledButton.icon(
                  onPressed: () {
                    context.read<AppStateProvider>().setWorkspace(
                          AppWorkspace.createDataset,
                        );
                  },
                  icon: const Icon(Icons.auto_awesome),
                  label: const Text('Go to Create'),
                  style: FilledButton.styleFrom(
                    backgroundColor: EditorTheme.accent,
                    foregroundColor: Colors.white,
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
