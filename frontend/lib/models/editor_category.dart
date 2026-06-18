import 'package:autolabel/core/category_colors.dart';
import 'package:flutter/material.dart';

class EditorCategory {
  const EditorCategory({
    required this.id,
    required this.name,
    this.isThing = true,
    this.colorHex,
  });

  final int id;
  final String name;
  final bool isThing;
  final String? colorHex;

  Color get color => CategoryColors.resolve(id: id, hex: colorHex);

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
      colorHex: CategoryColors.normalizeHex(json['color'] as String?),
    );
  }
}
