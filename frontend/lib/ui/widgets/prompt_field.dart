import 'package:flutter/material.dart';

class PromptField extends StatelessWidget {
  const PromptField({
    super.key,
    required this.labelText,
    required this.hintText,
    required this.onChanged,
    this.enabled = true,
    this.bottomSpacing = 12,
  });

  final String labelText;
  final String hintText;
  final ValueChanged<String> onChanged;
  final bool enabled;
  final double bottomSpacing;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        TextField(
          enabled: enabled,
          decoration: InputDecoration(
            labelText: labelText,
            hintText: hintText,
            border: const OutlineInputBorder(),
          ),
          onChanged: onChanged,
        ),
        SizedBox(height: bottomSpacing),
      ],
    );
  }
}
