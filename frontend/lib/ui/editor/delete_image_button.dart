import 'package:autolabel/core/editor_theme.dart';
import 'package:flutter/material.dart';

class EditorOverlayIconButton extends StatelessWidget {
  const EditorOverlayIconButton({
    super.key,
    required this.icon,
    required this.onPressed,
    this.enabled = true,
    this.tooltip,
    this.size = 28,
    this.iconSize = 16,
    this.iconColor = EditorTheme.text,
  });

  final IconData icon;
  final VoidCallback? onPressed;
  final bool enabled;
  final String? tooltip;
  final double size;
  final double iconSize;
  final Color iconColor;

  @override
  Widget build(BuildContext context) {
    final button = GestureDetector(
      onTap: enabled ? onPressed : null,
      behavior: HitTestBehavior.opaque,
      child: Material(
        color: Colors.black.withValues(alpha: 0.62),
        shape: const CircleBorder(),
        clipBehavior: Clip.antiAlias,
        child: SizedBox(
          width: size,
          height: size,
          child: Icon(
            icon,
            size: iconSize,
            color: enabled ? iconColor : iconColor.withValues(alpha: 0.38),
          ),
        ),
      ),
    );

    if (tooltip == null) {
      return button;
    }

    return Tooltip(message: tooltip!, child: button);
  }
}

class DeleteImageIconButton extends StatelessWidget {
  const DeleteImageIconButton({
    super.key,
    required this.onPressed,
    this.enabled = true,
    this.tooltip,
    this.size = 28,
    this.iconSize = 16,
  });

  final VoidCallback? onPressed;
  final bool enabled;
  final String? tooltip;
  final double size;
  final double iconSize;

  @override
  Widget build(BuildContext context) {
    return EditorOverlayIconButton(
      icon: Icons.delete_outline,
      iconColor: EditorTheme.danger,
      onPressed: onPressed,
      enabled: enabled,
      tooltip: tooltip,
      size: size,
      iconSize: iconSize,
    );
  }
}
