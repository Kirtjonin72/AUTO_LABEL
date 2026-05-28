import 'package:autolabel/core/editor_theme.dart';
import 'package:flutter/material.dart';

/// Bordered info box used for disclaimers and expandable help text.
class InfoCallout extends StatelessWidget {
  const InfoCallout({
    super.key,
    required this.text,
    this.compact = false,
    this.showIcon = true,
  });

  final String text;
  final bool compact;
  final bool showIcon;

  @override
  Widget build(BuildContext context) {
    final textStyle = Theme.of(context).textTheme.bodySmall?.copyWith(
          color: EditorTheme.text.withValues(alpha: 0.85),
          height: 1.45,
          fontSize: compact ? 11 : null,
        );

    return Container(
      width: double.infinity,
      padding: EdgeInsets.symmetric(
        horizontal: compact ? 12 : 16,
        vertical: compact ? 12 : 14,
      ),
      decoration: BoxDecoration(
        color: EditorTheme.panelElev,
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: EditorTheme.border),
      ),
      child: showIcon
          ? Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Icon(
                  Icons.info_outline,
                  size: compact ? 16 : 18,
                  color: EditorTheme.text.withValues(alpha: 0.75),
                ),
                SizedBox(width: compact ? 8 : 10),
                Expanded(child: Text(text, style: textStyle)),
              ],
            )
          : Text(text, style: textStyle),
    );
  }
}
