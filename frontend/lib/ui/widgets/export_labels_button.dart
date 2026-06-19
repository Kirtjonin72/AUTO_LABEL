import 'package:autolabel/providers/app_state_provider.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

Future<void> runExportLabels(BuildContext context) async {
  final provider = context.read<AppStateProvider>();
  await provider.syncExportedLabels();
  if (!context.mounted) {
    return;
  }
  final message = provider.statusMessage;
  if (message == null || message.isEmpty) {
    return;
  }
  ScaffoldMessenger.of(context).showSnackBar(
    SnackBar(
      content: Text(message),
      behavior: SnackBarBehavior.floating,
      duration: const Duration(seconds: 4),
    ),
  );
}

class ExportLabelsButton extends StatelessWidget {
  const ExportLabelsButton({
    super.key,
    this.compact = false,
  });

  final bool compact;

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppStateProvider>();
    final running = state.isRunningAgent || state.syncingExports;
    final enabled = state.editorReady && state.canExportLabels && !running;

    return OutlinedButton(
      style: OutlinedButton.styleFrom(
        alignment: Alignment.center,
      ),
      onPressed: enabled ? () => runExportLabels(context) : null,
      child: Row(
        mainAxisSize: MainAxisSize.min,
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          if (state.syncingExports)
            SizedBox(
              width: compact ? 16 : 18,
              height: compact ? 16 : 18,
              child: const CircularProgressIndicator(strokeWidth: 2),
            )
          else
            Icon(
              state.hasExportedLabels ? Icons.sync : Icons.upload,
              size: compact ? 18 : null,
            ),
          const SizedBox(width: 8),
          Text(state.exportLabelsButtonLabel),
        ],
      ),
    );
  }
}
