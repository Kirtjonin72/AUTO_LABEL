import 'dart:math' as math;

import 'package:autolabel/core/editor_theme.dart';
import 'package:flutter/material.dart';

/// Dropdown that always opens downward from the trigger field.
class EditorDropdown extends StatefulWidget {
  const EditorDropdown({
    super.key,
    required this.value,
    required this.items,
    required this.itemLabel,
    required this.onChanged,
    this.enabled = true,
  });

  final String value;
  final List<String> items;
  final String Function(String) itemLabel;
  final ValueChanged<String> onChanged;
  final bool enabled;

  @override
  State<EditorDropdown> createState() => _EditorDropdownState();
}

class _EditorDropdownState extends State<EditorDropdown> {
  final _anchorKey = GlobalKey();
  OverlayEntry? _entry;
  bool _open = false;

  static const _itemHeight = 36.0;
  static const _maxMenuHeight = 240.0;

  @override
  void dispose() {
    _removeOverlay();
    super.dispose();
  }

  void _removeOverlay() {
    _entry?.remove();
    _entry = null;
    _open = false;
  }

  void _close() {
    if (!_open) return;
    _removeOverlay();
    if (mounted) setState(() {});
  }

  void _toggleOverlay() {
    if (!widget.enabled) return;
    if (_open) {
      _close();
      return;
    }

    final anchorContext = _anchorKey.currentContext;
    if (anchorContext == null) return;

    final box = anchorContext.findRenderObject()! as RenderBox;
    final topLeft = box.localToGlobal(Offset.zero);
    final width = box.size.width;
    final menuTop = topLeft.dy + box.size.height + 4;
    final menuHeight = math.min(
      widget.items.length * _itemHeight,
      _maxMenuHeight,
    );

    _entry = OverlayEntry(
      builder: (context) => Stack(
        children: [
          Positioned.fill(
            child: GestureDetector(
              behavior: HitTestBehavior.translucent,
              onTap: _close,
            ),
          ),
          Positioned(
            left: topLeft.dx,
            top: menuTop,
            width: width,
            height: menuHeight,
            child: Material(
              elevation: 8,
              color: EditorTheme.panelElev,
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(8),
                side: const BorderSide(color: EditorTheme.border),
              ),
              clipBehavior: Clip.antiAlias,
              child: ListView(
                padding: EdgeInsets.zero,
                children: [
                  for (final item in widget.items)
                    InkWell(
                      onTap: () {
                        widget.onChanged(item);
                        _close();
                      },
                      child: SizedBox(
                        height: _itemHeight,
                        child: Padding(
                          padding: const EdgeInsets.symmetric(horizontal: 12),
                          child: Align(
                            alignment: Alignment.centerLeft,
                            child: Text(
                              widget.itemLabel(item),
                              style: EditorTheme.uiText(
                                color: item == widget.value
                                    ? EditorTheme.accent
                                    : EditorTheme.text,
                                fontSize: 15,
                                fontWeight: item == widget.value
                                    ? FontWeight.w600
                                    : FontWeight.normal,
                              ),
                              overflow: TextOverflow.ellipsis,
                            ),
                          ),
                        ),
                      ),
                    ),
                ],
              ),
            ),
          ),
        ],
      ),
    );

    Overlay.of(context, rootOverlay: true).insert(_entry!);
    setState(() => _open = true);
  }

  @override
  Widget build(BuildContext context) {
    return DecoratedBox(
      key: _anchorKey,
      decoration: BoxDecoration(
        color: EditorTheme.panelBg,
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: EditorTheme.border),
      ),
      child: Material(
        color: Colors.transparent,
        child: InkWell(
          borderRadius: BorderRadius.circular(8),
          onTap: widget.enabled ? _toggleOverlay : null,
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
            child: Row(
              children: [
                Expanded(
                  child: Text(
                    widget.itemLabel(widget.value),
                    style: EditorTheme.uiText(
                      color: widget.enabled
                          ? EditorTheme.text
                          : EditorTheme.muted,
                      fontSize: 15,
                    ),
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
                Icon(
                  _open ? Icons.arrow_drop_up : Icons.arrow_drop_down,
                  color: EditorTheme.muted,
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
