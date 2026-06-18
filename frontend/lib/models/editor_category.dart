import 'package:autolabel/core/editor_theme.dart';
import 'package:flutter/material.dart';

class EditorCategory {
  const EditorCategory({
    required this.id,
    required this.name,
    this.isThing = true,
  });

  final int id;
  final String name;
  final bool isThing;

  Color get color => EditorTheme.colorForCategory(id);

  factory EditorCategory.fromJson(Map<String, dynamic> json) {
    final isthing = json['isthing'];
    final isThing = isthing == null
        ? true
        : isthing is bool
            ? isthing
            : (isthing as num).toInt() != 0;
    return EditorCategory(
      id: (json['id'] as num).toInt(),
      name: json['name'] as String? ?? 'object',
      isThing: isThing,
    );
  }
}
