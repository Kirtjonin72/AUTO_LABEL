import 'package:autolabel/core/editor_theme.dart';
import 'package:autolabel/models/app_workspace.dart';
import 'package:flutter/material.dart';

class EditorToolRail extends StatelessWidget {
  const EditorToolRail({
    super.key,
    required this.mode,
    required this.activeTool,
    required this.onSelectSam,
    required this.onSelectBrush,
    required this.onSelectDrawBox,
    required this.onSelectEraser,
  });

  final EditorAnnotationMode mode;
  final EditorInteractionTool activeTool;
  final VoidCallback onSelectSam;
  final VoidCallback onSelectBrush;
  final VoidCallback onSelectDrawBox;
  final VoidCallback onSelectEraser;

  static const _eraserAsset = 'assets/icons/eraser.png';

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          'Tools',
          style: Theme.of(context).textTheme.labelLarge?.copyWith(
                color: EditorTheme.muted,
              ),
        ),
        const SizedBox(height: 8),
        DecoratedBox(
          decoration: BoxDecoration(
            color: EditorTheme.panelBg,
            borderRadius: BorderRadius.circular(10),
            border: Border.all(color: EditorTheme.border),
          ),
          child: Padding(
            padding: const EdgeInsets.all(6),
            child: mode == EditorAnnotationMode.segmentation
                ? Row(
                    children: [
                      Expanded(
                        child: _ToolIconTile(
                          icon: Icons.ads_click_rounded,
                          label: 'SAM',
                          active: activeTool == EditorInteractionTool.sam,
                          activeColor: EditorTheme.samAccent,
                          idleIconColor:
                              EditorTheme.samAccent.withValues(alpha: 0.62),
                          onTap: onSelectSam,
                        ),
                      ),
                      const SizedBox(width: 6),
                      Expanded(
                        child: _ToolIconTile(
                          icon: Icons.brush_rounded,
                          label: 'Brush',
                          active: activeTool == EditorInteractionTool.brush,
                          activeColor: EditorTheme.accent,
                          onTap: onSelectBrush,
                        ),
                      ),
                      const SizedBox(width: 6),
                      Expanded(child: _eraserTile()),
                    ],
                  )
                : Row(
                    children: [
                      Expanded(
                        child: _ToolIconTile(
                          icon: Icons.crop_square_rounded,
                          label: 'Box',
                          active: activeTool == EditorInteractionTool.drawBox,
                          activeColor: EditorTheme.accent,
                          onTap: onSelectDrawBox,
                        ),
                      ),
                      const SizedBox(width: 6),
                      Expanded(child: _eraserTile()),
                    ],
                  ),
          ),
        ),
      ],
    );
  }

  Widget _eraserTile() {
    return _ToolIconTile(
      asset: _eraserAsset,
      label: 'Eraser',
      active: activeTool == EditorInteractionTool.eraser,
      activeColor: EditorTheme.eraserAccent,
      onTap: onSelectEraser,
    );
  }
}

class EditorDatasetActions extends StatelessWidget {
  const EditorDatasetActions({
    super.key,
    required this.enabled,
    required this.onBrowse,
    required this.onDelete,
  });

  final bool enabled;
  final VoidCallback onBrowse;
  final VoidCallback onDelete;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const SizedBox(height: 20),
        Text(
          'Images',
          style: Theme.of(context).textTheme.labelLarge?.copyWith(
                color: EditorTheme.muted,
              ),
        ),
        const SizedBox(height: 8),
        DecoratedBox(
          decoration: BoxDecoration(
            color: EditorTheme.panelBg,
            borderRadius: BorderRadius.circular(10),
            border: Border.all(color: EditorTheme.border),
          ),
          child: Padding(
            padding: const EdgeInsets.all(6),
            child: Row(
              children: [
                Expanded(
                  child: _ToolIconTile(
                    icon: Icons.grid_view_rounded,
                    label: 'Browse',
                    active: false,
                    activeColor: EditorTheme.accentHover,
                    idleIconColor: EditorTheme.accentHover,
                    enabled: enabled,
                    onTap: onBrowse,
                  ),
                ),
                const SizedBox(width: 6),
                Expanded(
                  child: _ToolIconTile(
                    icon: Icons.delete_outline,
                    label: 'Delete',
                    active: false,
                    activeColor: EditorTheme.danger,
                    idleIconColor: EditorTheme.danger,
                    enabled: enabled,
                    onTap: onDelete,
                  ),
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }
}

class _ToolIconTile extends StatelessWidget {
  const _ToolIconTile({
    this.icon,
    this.asset,
    required this.label,
    required this.onTap,
    required this.active,
    required this.activeColor,
    this.idleIconColor,
    this.enabled = true,
  }) : assert(icon != null || asset != null);

  final IconData? icon;
  final String? asset;
  final String label;
  final VoidCallback onTap;
  final bool active;
  final Color activeColor;
  final Color? idleIconColor;
  final bool enabled;

  @override
  Widget build(BuildContext context) {
    final bg = !enabled
        ? Colors.transparent
        : active
            ? activeColor.withValues(alpha: 0.16)
            : Colors.transparent;
    final border = !enabled
        ? EditorTheme.border.withValues(alpha: 0.5)
        : active
            ? activeColor
            : EditorTheme.border;
    final fg = !enabled
        ? EditorTheme.muted.withValues(alpha: 0.38)
        : active
            ? activeColor
            : (idleIconColor ?? EditorTheme.muted);

    return Material(
      color: bg,
      borderRadius: BorderRadius.circular(8),
      child: InkWell(
        borderRadius: BorderRadius.circular(8),
        onTap: enabled ? onTap : null,
        child: Container(
          padding: const EdgeInsets.symmetric(vertical: 10),
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(8),
            border: Border.all(color: border, width: active ? 1.5 : 1),
          ),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              if (icon != null)
                Icon(icon, color: fg, size: 22)
              else
                Image.asset(
                  asset!,
                  width: 22,
                  height: 22,
                  color: fg,
                  colorBlendMode: BlendMode.srcIn,
                ),
              const SizedBox(height: 4),
              Text(
                label,
                style: TextStyle(
                  color: fg,
                  fontSize: 14,
                  fontWeight: active ? FontWeight.w600 : FontWeight.w500,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
