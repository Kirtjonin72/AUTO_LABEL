import 'package:autolabel/core/editor_theme.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

class DeleteImageDecision {
  const DeleteImageDecision({required this.updateLabels});

  final bool updateLabels;
}

Future<DeleteImageDecision?> showConfirmDeleteImageDialog(
  BuildContext context,
  String fileName, {
  bool offerLabelUpdate = false,
}) async {
  var updateLabels = offerLabelUpdate;
  final decision = await showDialog<DeleteImageDecision>(
    context: context,
    builder: (dialogContext) {
      return CallbackShortcuts(
        bindings: {
          const SingleActivator(LogicalKeyboardKey.enter): () {
            Navigator.of(dialogContext).pop(
              DeleteImageDecision(updateLabels: updateLabels),
            );
          },
          const SingleActivator(LogicalKeyboardKey.escape): () {
            Navigator.of(dialogContext).pop();
          },
        },
        child: Focus(
          autofocus: true,
          child: AlertDialog(
            backgroundColor: EditorTheme.panelBg,
            title: const Text(
              'Delete image?',
              style: TextStyle(color: EditorTheme.textStrong),
            ),
            content: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'This permanently removes "$fileName" from the dataset '
                  'and deletes all of its annotations.',
                  style: const TextStyle(color: EditorTheme.text),
                ),
                if (offerLabelUpdate) ...[
                  const SizedBox(height: 12),
                  StatefulBuilder(
                    builder: (context, setLocal) {
                      return CheckboxListTile(
                        contentPadding: EdgeInsets.zero,
                        controlAffinity: ListTileControlAffinity.leading,
                        value: updateLabels,
                        onChanged: (value) {
                          setLocal(() => updateLabels = value ?? false);
                        },
                        title: const Text(
                          'Update exported labels',
                          style: TextStyle(color: EditorTheme.text),
                        ),
                      );
                    },
                  ),
                ],
                const SizedBox(height: 8),
                const Text(
                  'Press Enter to confirm or Esc to cancel.',
                  style: TextStyle(color: EditorTheme.muted),
                ),
              ],
            ),
            actions: [
              TextButton(
                onPressed: () => Navigator.of(dialogContext).pop(),
                child: const Text('Cancel'),
              ),
              FilledButton(
                autofocus: true,
                style: FilledButton.styleFrom(
                  backgroundColor: EditorTheme.danger,
                ),
                onPressed: () => Navigator.of(dialogContext).pop(
                  DeleteImageDecision(updateLabels: updateLabels),
                ),
                child: const Text('Delete'),
              ),
            ],
          ),
        ),
      );
    },
  );
  return decision;
}
