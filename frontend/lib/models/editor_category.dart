import 'package:autolabel/core/editor_theme.dart';
import 'package:flutter/material.dart';

class EditorCategory {
  const EditorCategory({
    required this.id,
    required this.name,
  });

  final int id;
  final String name;

  Color get color => EditorTheme.colorForCategory(id);

  factory EditorCategory.fromJson(Map<String, dynamic> json) {
    return EditorCategory(
      id: (json['id'] as num).toInt(),
      name: json['name'] as String? ?? 'object',
    );
  }
}
