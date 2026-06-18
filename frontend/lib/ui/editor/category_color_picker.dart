import 'package:autolabel/core/category_colors.dart';
import 'package:autolabel/core/editor_theme.dart';
import 'package:flutter/material.dart';

Future<Color?> showCategoryColorPicker(
  BuildContext context, {
  required Color current,
  required Set<Color> takenColors,
}) {
  return showDialog<Color>(
    context: context,
    builder: (dialogContext) {
      return _CategoryColorPickerDialog(
        current: current,
        takenColors: takenColors,
      );
    },
  );
}

class _CategoryColorPickerDialog extends StatefulWidget {
  const _CategoryColorPickerDialog({
    required this.current,
    required this.takenColors,
  });

  final Color current;
  final Set<Color> takenColors;

  @override
  State<_CategoryColorPickerDialog> createState() =>
      _CategoryColorPickerDialogState();
}

class _CategoryColorPickerDialogState extends State<_CategoryColorPickerDialog> {
  late final ValueNotifier<Color> _selected;
  final GlobalKey<_RgbSlidersSectionState> _rgbKey =
      GlobalKey<_RgbSlidersSectionState>();

  @override
  void initState() {
    super.initState();
    _selected = ValueNotifier(widget.current);
  }

  @override
  void dispose() {
    _selected.dispose();
    super.dispose();
  }

  bool _isTaken(Color color) {
    for (final taken in widget.takenColors) {
      if (CategoryColors.colorsEqual(taken, color)) {
        return true;
      }
    }
    return false;
  }

  bool _selectedIsTaken(Color color) =>
      _isTaken(color) && !CategoryColors.colorsEqual(color, widget.current);

  void _selectPreset(Color color) {
    _selected.value = color;
    _rgbKey.currentState?.applyExternalColor(color);
    setState(() {});
  }

  @override
  Widget build(BuildContext context) {
    final selected = _selected.value;
    return AlertDialog(
      backgroundColor: EditorTheme.panelBg,
      title: const Text(
        'Class color',
        style: TextStyle(color: EditorTheme.textStrong),
      ),
      content: SizedBox(
        width: 320,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            ValueListenableBuilder<Color>(
              valueListenable: _selected,
              builder: (context, color, _) {
                return Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Row(
                      children: [
                        Container(
                          width: 28,
                          height: 28,
                          decoration: BoxDecoration(
                            color: color,
                            shape: BoxShape.circle,
                            border: Border.all(
                              color: EditorTheme.border,
                              width: 2,
                            ),
                          ),
                        ),
                        const SizedBox(width: 10),
                        Expanded(
                          child: Text(
                            CategoryColors.toHex(color),
                            style: const TextStyle(
                              color: EditorTheme.text,
                              fontFeatures: [FontFeature.tabularFigures()],
                            ),
                          ),
                        ),
                      ],
                    ),
                    if (_selectedIsTaken(color)) ...[
                      const SizedBox(height: 10),
                      Text(
                        'This color is already used by another class.',
                        style: TextStyle(
                          color: EditorTheme.danger.withValues(alpha: 0.95),
                          fontSize: 12,
                        ),
                      ),
                    ],
                  ],
                );
              },
            ),
            const SizedBox(height: 16),
            Text(
              'Presets',
              style: Theme.of(context).textTheme.labelLarge?.copyWith(
                    color: EditorTheme.muted,
                  ),
            ),
            const SizedBox(height: 8),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                for (final hex in CategoryColors.presetHexValues)
                  _PresetSwatch(
                    color: CategoryColors.parseHex(hex)!,
                    selected: CategoryColors.colorsEqual(
                      CategoryColors.parseHex(hex)!,
                      selected,
                    ),
                    taken: _isTaken(CategoryColors.parseHex(hex)!),
                    onTap: () =>
                        _selectPreset(CategoryColors.parseHex(hex)!),
                  ),
              ],
            ),
            const SizedBox(height: 16),
            Text(
              'Custom RGB',
              style: Theme.of(context).textTheme.labelLarge?.copyWith(
                    color: EditorTheme.muted,
                  ),
            ),
            const SizedBox(height: 8),
            _RgbSlidersSection(
              key: _rgbKey,
              initial: widget.current,
              onColorChanged: (color) => _selected.value = color,
            ),
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(context).pop(),
          child: const Text('Cancel'),
        ),
        ValueListenableBuilder<Color>(
          valueListenable: _selected,
          builder: (context, color, _) {
            return FilledButton(
              onPressed: _selectedIsTaken(color)
                  ? null
                  : () => Navigator.of(context).pop(color),
              child: const Text('Apply'),
            );
          },
        ),
      ],
    );
  }
}

class _PresetSwatch extends StatelessWidget {
  const _PresetSwatch({
    required this.color,
    required this.selected,
    required this.taken,
    required this.onTap,
  });

  final Color color;
  final bool selected;
  final bool taken;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return Tooltip(
      message: taken ? 'Already used' : 'Select color',
      child: Material(
        color: Colors.transparent,
        child: InkWell(
          customBorder: const CircleBorder(),
          onTap: taken ? null : onTap,
          child: Container(
            width: 28,
            height: 28,
            decoration: BoxDecoration(
              color: taken ? color.withValues(alpha: 0.25) : color,
              shape: BoxShape.circle,
              border: Border.all(
                color: selected ? EditorTheme.accent : EditorTheme.border,
                width: selected ? 2.5 : 1.5,
              ),
            ),
            child: taken
                ? Icon(
                    Icons.block,
                    size: 14,
                    color: EditorTheme.text.withValues(alpha: 0.85),
                  )
                : null,
          ),
        ),
      ),
    );
  }
}

class _RgbSlidersSection extends StatefulWidget {
  const _RgbSlidersSection({
    super.key,
    required this.initial,
    required this.onColorChanged,
  });

  final Color initial;
  final ValueChanged<Color> onColorChanged;

  @override
  State<_RgbSlidersSection> createState() => _RgbSlidersSectionState();
}

class _RgbSlidersSectionState extends State<_RgbSlidersSection> {
  late int _red;
  late int _green;
  late int _blue;

  @override
  void initState() {
    super.initState();
    _syncFromColor(widget.initial);
  }

  void _syncFromColor(Color color) {
    _red = (color.r * 255.0).round().clamp(0, 255);
    _green = (color.g * 255.0).round().clamp(0, 255);
    _blue = (color.b * 255.0).round().clamp(0, 255);
  }

  void applyExternalColor(Color color) {
    _syncFromColor(color);
    setState(() {});
  }

  void _emitColor() {
    widget.onColorChanged(Color.fromARGB(255, _red, _green, _blue));
  }

  void _setChannel(String channel, int value) {
    switch (channel) {
      case 'R':
        _red = value;
      case 'G':
        _green = value;
      case 'B':
        _blue = value;
    }
    _emitColor();
    setState(() {});
  }

  @override
  Widget build(BuildContext context) {
    return Column(
      children: [
        _RgbSlider(
          label: 'R',
          value: _red,
          activeColor: Colors.red.shade400,
          onChanged: (value) => _setChannel('R', value),
        ),
        _RgbSlider(
          label: 'G',
          value: _green,
          activeColor: Colors.green.shade400,
          onChanged: (value) => _setChannel('G', value),
        ),
        _RgbSlider(
          label: 'B',
          value: _blue,
          activeColor: Colors.blue.shade400,
          onChanged: (value) => _setChannel('B', value),
        ),
      ],
    );
  }
}

class _RgbSlider extends StatelessWidget {
  const _RgbSlider({
    required this.label,
    required this.value,
    required this.activeColor,
    required this.onChanged,
  });

  final String label;
  final int value;
  final Color activeColor;
  final ValueChanged<int> onChanged;

  @override
  Widget build(BuildContext context) {
    return Row(
      children: [
        SizedBox(
          width: 16,
          child: Text(
            label,
            style: const TextStyle(color: EditorTheme.muted, fontSize: 12),
          ),
        ),
        Expanded(
          child: SliderTheme(
            data: SliderTheme.of(context).copyWith(
              overlayShape: const RoundSliderOverlayShape(overlayRadius: 12),
            ),
            child: Slider(
              value: value.toDouble(),
              min: 0,
              max: 255,
              activeColor: activeColor,
              onChanged: (next) => onChanged(next.round()),
            ),
          ),
        ),
        SizedBox(
          width: 32,
          child: Text(
            '$value',
            textAlign: TextAlign.end,
            style: const TextStyle(
              color: EditorTheme.text,
              fontSize: 12,
              fontFeatures: [FontFeature.tabularFigures()],
            ),
          ),
        ),
      ],
    );
  }
}
