import 'package:autolabel/core/editor_theme.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

Future<bool> showConfirmDeleteImageDialog(
  BuildContext context,
  String fileName,
) async {
  final confirmed = await showDialog<bool>(
    context: context,
    builder: (dialogContext) {
          return CallbackShortcuts(
            bindings: {
              const SingleActivator(LogicalKeyboardKey.enter): () {
                Navigator.of(dialogContext).pop(true);
              },
              const SingleActivator(LogicalKeyboardKey.escape): () {
                Navigator.of(dialogContext).pop(false);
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
                content: Text(
                  'This permanently removes "$fileName" from the dataset '
                  'and deletes all of its annotations.\n\n'
                  'Press Enter to confirm or Esc to cancel.',
                  style: const TextStyle(color: EditorTheme.text),
                ),
                actions: [
                  TextButton(
                    onPressed: () => Navigator.of(dialogContext).pop(false),
                    child: const Text('Cancel'),
                  ),
                  FilledButton(
                    autofocus: true,
                    style: FilledButton.styleFrom(
                      backgroundColor: EditorTheme.danger,
                    ),
                    onPressed: () => Navigator.of(dialogContext).pop(true),
                    child: const Text('Delete'),
                  ),
                ],
              ),
            ),
          );
        },
      );
  return confirmed ?? false;
}
