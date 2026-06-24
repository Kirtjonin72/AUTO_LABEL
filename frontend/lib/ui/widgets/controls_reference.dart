import 'package:autolabel/core/editor_theme.dart';
import 'package:flutter/material.dart';

class ControlsReference extends StatelessWidget {
  const ControlsReference({super.key});

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _SectionCard(
          title: 'Editor shortcuts',
          child: Column(
            children: const [
              _ShortcutItem(
                keys: ['1', '9'],
                range: true,
                action: 'Select class',
              ),
              _ShortcutItem(
                alternatives: [
                  ['←'],
                  ['A'],
                ],
                action: 'Previous image',
              ),
              _ShortcutItem(
                alternatives: [
                  ['→'],
                  ['D'],
                ],
                action: 'Next image',
              ),
              _ShortcutItem(keys: ['E'], action: 'Change between tools'),
              _ShortcutItem(combo: ['Ctrl', 'Z'], action: 'Undo'),
              _ShortcutItem(combo: ['Ctrl', 'Y'], action: 'Redo'),
              _ShortcutItem(
                keys: ['M'],
                action: 'Clear all labels on the current image',
              ),
              _ShortcutItem(keys: ['Del'], action: 'Delete current image'),
              _ShortcutItem(
                alternatives: [
                  ['Enter'],
                  ['Esc'],
                ],
                action: 'Confirm or cancel delete',
              ),
            ],
          ),
        ),
        const SizedBox(height: 12),
        _SectionCard(
          title: 'Editor canvas',
          child: Column(
            children: const [
              _GuideLine(
                label: 'SAM',
                detail: 'Click to segment with the active class.',
              ),
              _ItemDivider(),
              _GuideLine(
                label: 'Brush / eraser',
                detail: 'Drag to paint or erase. Auto-saves on release.',
              ),
              _ItemDivider(),
              _GuideLine(
                label: 'Box',
                detail: 'Drag to draw a bounding box in detection mode.',
              ),
              _ItemDivider(),
              _GuideLine(
                label: 'Mouse wheel',
                detail: 'Zoom in or out.',
              ),
              _ItemDivider(),
              _GuideLine(
                label: 'Right-drag',
                detail: 'Pan the canvas (when zoomed in).',
              ),
            ],
          ),
        ),
      ],
    );
  }

  static TextStyle? _detailStyle(BuildContext context) =>
      Theme.of(context).textTheme.bodySmall?.copyWith(
            color: EditorTheme.muted,
            height: 1.45,
          );
}

class _SectionCard extends StatelessWidget {
  const _SectionCard({
    required this.title,
    required this.child,
  });

  final String title;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    return DecoratedBox(
      decoration: BoxDecoration(
        color: EditorTheme.panelElev.withValues(alpha: 0.35),
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: EditorTheme.border.withValues(alpha: 0.7)),
      ),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(20, 18, 20, 14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(
              title,
              style: Theme.of(context).textTheme.titleSmall?.copyWith(
                    fontWeight: FontWeight.w600,
                  ),
            ),
            const SizedBox(height: 16),
            child,
          ],
        ),
      ),
    );
  }
}

class _GuideLine extends StatelessWidget {
  const _GuideLine({
    required this.label,
    required this.detail,
  });

  final String label;
  final String detail;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 6),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SizedBox(
            width: 108,
            child: Text(
              label,
              style: Theme.of(context).textTheme.bodySmall?.copyWith(
                    fontWeight: FontWeight.w600,
                    height: 1.45,
                  ),
            ),
          ),
          Expanded(
            child: Text(
              detail,
              style: ControlsReference._detailStyle(context),
            ),
          ),
        ],
      ),
    );
  }
}

class _ShortcutItem extends StatelessWidget {
  const _ShortcutItem({
    this.keys,
    this.combo,
    this.alternatives,
    this.range = false,
    required this.action,
  }) : assert(
          (keys != null ? 1 : 0) +
                  (combo != null ? 1 : 0) +
                  (alternatives != null ? 1 : 0) ==
              1,
        );

  final List<String>? keys;
  final List<String>? combo;
  final List<List<String>>? alternatives;
  final bool range;
  final String action;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 7),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.center,
        children: [
          _ShortcutKeys(
            keys: keys,
            combo: combo,
            alternatives: alternatives,
            range: range,
          ),
          const SizedBox(width: 20),
          Expanded(
            child: Text(
              action,
              style: ControlsReference._detailStyle(context),
            ),
          ),
        ],
      ),
    );
  }
}

class _ShortcutKeys extends StatelessWidget {
  const _ShortcutKeys({
    this.keys,
    this.combo,
    this.alternatives,
    this.range = false,
  });

  final List<String>? keys;
  final List<String>? combo;
  final List<List<String>>? alternatives;
  final bool range;

  @override
  Widget build(BuildContext context) {
    if (keys != null) {
      if (range && keys!.length == 2) {
        return Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            _KeyCap(label: keys![0]),
            const _ShortcutSeparator(text: '–'),
            _KeyCap(label: keys![1]),
          ],
        );
      }
      return Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          for (var i = 0; i < keys!.length; i++) ...[
            if (i > 0) const SizedBox(width: 4),
            _KeyCap(label: keys![i]),
          ],
        ],
      );
    }

    if (combo != null) {
      return Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          for (var i = 0; i < combo!.length; i++) ...[
            if (i > 0) const _ShortcutSeparator(text: '+'),
            _KeyCap(label: combo![i]),
          ],
        ],
      );
    }

    final groups = alternatives!;
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        for (var i = 0; i < groups.length; i++) ...[
          if (i > 0) const _ShortcutSeparator(text: '/'),
          if (groups[i].length == 1)
            _KeyCap(label: groups[i].first)
          else
            Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                for (var j = 0; j < groups[i].length; j++) ...[
                  if (j > 0) const _ShortcutSeparator(text: '+'),
                  _KeyCap(label: groups[i][j]),
                ],
              ],
            ),
        ],
      ],
    );
  }
}

class _ShortcutSeparator extends StatelessWidget {
  const _ShortcutSeparator({required this.text});

  final String text;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 4),
      child: Text(
        text,
        style: Theme.of(context).textTheme.labelSmall?.copyWith(
              color: EditorTheme.muted.withValues(alpha: 0.55),
            ),
      ),
    );
  }
}

class _KeyCap extends StatelessWidget {
  const _KeyCap({required this.label});

  final String label;

  static const _size = 28.0;

  bool get _square => label.length == 1;

  @override
  Widget build(BuildContext context) {
    final textStyle = Theme.of(context).textTheme.labelSmall?.copyWith(
          fontWeight: FontWeight.w600,
          height: 1,
          fontSize: 11.5,
        );

    if (_square) {
      return SizedBox(
        width: _size,
        height: _size,
        child: DecoratedBox(
          decoration: BoxDecoration(
            color: EditorTheme.panelBg,
            borderRadius: BorderRadius.circular(6),
            border: Border.all(color: EditorTheme.border),
          ),
          child: Center(child: Text(label, style: textStyle)),
        ),
      );
    }

    return Container(
      height: _size,
      padding: const EdgeInsets.symmetric(horizontal: 8),
      decoration: BoxDecoration(
        color: EditorTheme.panelBg,
        borderRadius: BorderRadius.circular(6),
        border: Border.all(color: EditorTheme.border),
      ),
      alignment: Alignment.center,
      child: Text(label, style: textStyle),
    );
  }
}

class _ItemDivider extends StatelessWidget {
  const _ItemDivider();

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 2),
      child: Divider(
        height: 1,
        thickness: 1,
        color: EditorTheme.border.withValues(alpha: 0.45),
      ),
    );
  }
}
