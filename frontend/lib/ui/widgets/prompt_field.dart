import 'package:flutter/material.dart';

class PromptField extends StatefulWidget {
  const PromptField({
    super.key,
    required this.labelText,
    required this.hintText,
    required this.value,
    required this.onChanged,
    this.enabled = true,
    this.bottomSpacing = 12,
  });

  final String labelText;
  final String hintText;
  final String value;
  final ValueChanged<String> onChanged;
  final bool enabled;
  final double bottomSpacing;

  @override
  State<PromptField> createState() => _PromptFieldState();
}

class _PromptFieldState extends State<PromptField> {
  late TextEditingController _controller;

  @override
  void initState() {
    super.initState();
    _controller = TextEditingController(text: widget.value);
  }

  @override
  void didUpdateWidget(PromptField oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.value != _controller.text) {
      _controller.value = TextEditingValue(
        text: widget.value,
        selection: TextSelection.collapsed(offset: widget.value.length),
      );
    }
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        TextField(
          controller: _controller,
          enabled: widget.enabled,
          decoration: InputDecoration(
            labelText: widget.labelText,
            hintText: widget.hintText,
            border: const OutlineInputBorder(),
          ),
          onChanged: widget.onChanged,
        ),
        SizedBox(height: widget.bottomSpacing),
      ],
    );
  }
}
