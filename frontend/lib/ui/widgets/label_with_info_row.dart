import 'package:autolabel/ui/widgets/prompt_info_button.dart';
import 'package:flutter/material.dart';

/// Label + info icon row aligned like export format tiles (YOLO TXT, etc.).
class LabelWithInfoRow extends StatelessWidget {
  const LabelWithInfoRow({
    super.key,
    required this.label,
    required this.infoExpanded,
    required this.onInfoPressed,
    this.enabled = true,
    this.labelStyle,
    this.trailing,
    this.rowHeight = 48,
    this.horizontalPadding = 0,
  });

  final String label;
  final TextStyle? labelStyle;
  final bool infoExpanded;
  final VoidCallback? onInfoPressed;
  final bool enabled;
  final Widget? trailing;
  final double rowHeight;
  final double horizontalPadding;

  @override
  Widget build(BuildContext context) {
    final style = labelStyle ?? Theme.of(context).textTheme.bodyLarge;

    return Padding(
      padding: EdgeInsets.symmetric(horizontal: horizontalPadding),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.center,
        children: [
          SizedBox(
            height: rowHeight,
            child: Row(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.center,
              children: [
                Text(label, style: style),
                PromptInfoButton(
                  enabled: enabled,
                  expanded: infoExpanded,
                  onPressed: onInfoPressed,
                ),
              ],
            ),
          ),
          if (trailing != null) ...[
            const Spacer(),
            trailing!,
          ],
        ],
      ),
    );
  }
}
