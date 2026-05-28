import 'package:autolabel/core/editor_theme.dart';
import 'package:flutter/material.dart';

class PromptInfoButton extends StatelessWidget {
  const PromptInfoButton({
    super.key,
    required this.expanded,
    required this.onPressed,
    this.enabled = true,
  });

  final bool expanded;
  final VoidCallback? onPressed;
  final bool enabled;

  @override
  Widget build(BuildContext context) {
    return IconButton(
      tooltip: expanded ? 'Hide details' : 'Show details',
      padding: EdgeInsets.zero,
      constraints: const BoxConstraints(
        minWidth: 32,
        minHeight: 32,
      ),
      visualDensity: VisualDensity.compact,
      icon: Icon(
        Icons.info_outline,
        size: 18,
        color: EditorTheme.text.withValues(alpha: 0.75),
      ),
      onPressed: enabled ? onPressed : null,
    );
  }
}
