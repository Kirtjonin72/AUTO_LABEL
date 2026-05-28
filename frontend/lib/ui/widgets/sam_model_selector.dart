import 'package:autolabel/core/constants.dart';
import 'package:autolabel/core/editor_theme.dart';
import 'package:flutter/material.dart';

/// Segmentation model picker for the editor sidebar.
class EditorSamModelSelector extends StatelessWidget {
  const EditorSamModelSelector({
    super.key,
    required this.value,
    required this.onChanged,
    this.enabled = true,
  });

  final String value;
  final ValueChanged<String> onChanged;
  final bool enabled;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          'Segmentation model',
          style: Theme.of(context).textTheme.labelLarge?.copyWith(
                color: EditorTheme.muted,
              ),
        ),
        const SizedBox(height: 8),
        DecoratedBox(
          decoration: BoxDecoration(
            color: EditorTheme.panelBg,
            borderRadius: BorderRadius.circular(8),
            border: Border.all(color: EditorTheme.border),
          ),
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 12),
            child: DropdownButtonHideUnderline(
              child: DropdownButton<String>(
                isExpanded: true,
                value: value,
                dropdownColor: EditorTheme.panelElev,
                iconEnabledColor: EditorTheme.muted,
                style: const TextStyle(
                  color: EditorTheme.text,
                  fontSize: 13,
                ),
                items: AppConstants.samSegmentationModels
                    .map(
                      (id) => DropdownMenuItem(
                        value: id,
                        child: Text(
                          AppConstants.segmentationModelLabel(id),
                          overflow: TextOverflow.ellipsis,
                        ),
                      ),
                    )
                    .toList(),
                onChanged: enabled
                    ? (next) {
                        if (next != null) {
                          onChanged(next);
                        }
                      }
                    : null,
              ),
            ),
          ),
        ),
      ],
    );
  }
}
