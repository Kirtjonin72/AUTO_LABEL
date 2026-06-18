import 'package:autolabel/core/editor_theme.dart';
import 'package:flutter/material.dart';

/// Category color helpers (palette + custom #RRGGBB stored in annotations.json).
abstract final class CategoryColors {
  CategoryColors._();

  static const presetHexValues = [
    '#00FFFF',
    '#FF4444',
    '#00FF00',
    '#FFA500',
    '#FF00FF',
    '#FFFF00',
    '#4488FF',
    '#AA66FF',
    '#FF88AA',
    '#34D399',
    '#FBBF24',
    '#818CF8',
    '#F472B6',
    '#2DD4BF',
    '#FB923C',
    '#A3E635',
    '#E879F9',
    '#38BDF8',
    '#F87171',
    '#4ADE80',
  ];

  static Color resolve({required int id, String? hex}) {
    final parsed = parseHex(hex);
    if (parsed != null) {
      return parsed;
    }
    return EditorTheme.colorForCategory(id);
  }

  static String? normalizeHex(String? raw) {
    if (raw == null) {
      return null;
    }
    var text = raw.trim().toUpperCase();
    if (text.startsWith('#')) {
      text = text.substring(1);
    }
    if (text.length != 6 || int.tryParse(text, radix: 16) == null) {
      return null;
    }
    return '#$text';
  }

  static Color? parseHex(String? raw) {
    final normalized = normalizeHex(raw);
    if (normalized == null) {
      return null;
    }
    final value = int.parse(normalized.substring(1), radix: 16);
    return Color(0xFF000000 | value);
  }

  static String toHex(Color color) {
    final rgb = color.toARGB32() & 0xFFFFFF;
    return '#${rgb.toRadixString(16).padLeft(6, '0').toUpperCase()}';
  }

  static bool colorsEqual(Color a, Color b) =>
      (a.toARGB32() & 0xFFFFFF) == (b.toARGB32() & 0xFFFFFF);
}
