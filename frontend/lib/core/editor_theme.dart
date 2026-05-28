import 'package:flutter/material.dart';

/// Visual tokens aligned with EASY_LABEL / Label Studio dark editor.
abstract final class EditorTheme {
  static const pageBg = Color(0xFF0B101B);
  static const stageSurface = Color(0xFF0F1420);
  static const panelBg = Color(0xFF111A26);
  static const panelElev = Color(0xFF151F30);
  static const border = Color(0xFF1E2A3D);
  static const text = Color(0xFFE8EEF7);
  static const textStrong = Color(0xFFF8FAFC);
  static const muted = Color(0xFF8B9CB3);
  static const accent = Color(0xFF818CF8);
  static const accentHover = Color(0xFFA5B4FC);
  static const eraserAccent = Color(0xFFFBBF24);
  static const danger = Color(0xFFF87171);
  static const success = Color(0xFF34D399);
  static const sidebarBg = Color(0xFF090C14);

  static const sidebarWidth = 248.0;
  static const topBarHeight = 56.0;
  static const bottomBarHeight = 52.0;

  static const categoryPalette = [
    Color(0xFF00FFFF),
    Color(0xFFFFA500),
    Color(0xFF00FF00),
    Color(0xFFFF00FF),
    Color(0xFFFFFF00),
    Color(0xFFFF4444),
    Color(0xFF4488FF),
    Color(0xFFAA66FF),
    Color(0xFFFF88AA),
  ];

  static Color colorForCategory(int categoryId) {
    return categoryPalette[(categoryId - 1) % categoryPalette.length];
  }

  /// Opacity for segmentation mask overlay (preview + saved annotations).
  static const maskOverlayAlpha = 0.35;

  static ThemeData materialTheme() {
    const colorScheme = ColorScheme.dark(
      primary: accent,
      onPrimary: textStrong,
      secondary: accentHover,
      onSecondary: textStrong,
      surface: panelBg,
      onSurface: text,
      error: danger,
      onError: textStrong,
      outline: border,
      surfaceContainerHighest: panelElev,
    );

    const titleWeight = FontWeight.w600;

    return ThemeData(
      useMaterial3: true,
      brightness: Brightness.dark,
      colorScheme: colorScheme,
      scaffoldBackgroundColor: pageBg,
      canvasColor: pageBg,
      dividerColor: border,
      splashColor: accent.withValues(alpha: 0.12),
      highlightColor: accent.withValues(alpha: 0.08),
      textTheme: const TextTheme(
        headlineSmall: TextStyle(
          color: textStrong,
          fontWeight: titleWeight,
          fontSize: 22,
        ),
        titleMedium: TextStyle(
          color: textStrong,
          fontWeight: titleWeight,
          fontSize: 16,
        ),
        bodyMedium: TextStyle(color: text, fontSize: 14),
        bodySmall: TextStyle(color: muted, fontSize: 12),
        labelLarge: TextStyle(color: muted, fontSize: 14),
      ),
      appBarTheme: const AppBarTheme(
        backgroundColor: panelBg,
        foregroundColor: textStrong,
        elevation: 0,
        scrolledUnderElevation: 0,
        surfaceTintColor: Colors.transparent,
        titleTextStyle: TextStyle(
          color: textStrong,
          fontSize: 18,
          fontWeight: titleWeight,
        ),
      ),
      navigationRailTheme: NavigationRailThemeData(
        backgroundColor: sidebarBg,
        indicatorColor: accent.withValues(alpha: 0.25),
        selectedIconTheme: const IconThemeData(color: accent),
        unselectedIconTheme: const IconThemeData(color: muted),
        selectedLabelTextStyle: const TextStyle(color: accent, fontSize: 12),
        unselectedLabelTextStyle: const TextStyle(color: muted, fontSize: 12),
      ),
      cardTheme: CardThemeData(
        color: panelBg,
        elevation: 0,
        margin: EdgeInsets.zero,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(8),
          side: const BorderSide(color: border),
        ),
      ),
      listTileTheme: const ListTileThemeData(
        iconColor: muted,
        textColor: text,
      ),
      chipTheme: ChipThemeData(
        backgroundColor: panelElev,
        labelStyle: const TextStyle(color: text, fontSize: 12),
        side: const BorderSide(color: border),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(6)),
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: panelElev,
        labelStyle: const TextStyle(color: muted),
        hintStyle: TextStyle(color: muted.withValues(alpha: 0.7)),
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(8),
          borderSide: const BorderSide(color: border),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(8),
          borderSide: const BorderSide(color: border),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(8),
          borderSide: const BorderSide(color: accent),
        ),
      ),
      dropdownMenuTheme: DropdownMenuThemeData(
        menuStyle: MenuStyle(
          backgroundColor: WidgetStatePropertyAll(panelElev),
          surfaceTintColor: const WidgetStatePropertyAll(Colors.transparent),
        ),
        textStyle: const TextStyle(color: text),
      ),
      progressIndicatorTheme: const ProgressIndicatorThemeData(
        color: accent,
        linearTrackColor: border,
      ),
      filledButtonTheme: FilledButtonThemeData(
        style: FilledButton.styleFrom(
          backgroundColor: accent,
          foregroundColor: textStrong,
          disabledBackgroundColor: panelElev,
          disabledForegroundColor: muted,
        ),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: OutlinedButton.styleFrom(
          foregroundColor: text,
          side: const BorderSide(color: border),
          disabledForegroundColor: muted,
        ),
      ),
      iconButtonTheme: IconButtonThemeData(
        style: IconButton.styleFrom(foregroundColor: muted),
      ),
      dialogTheme: DialogThemeData(
        backgroundColor: panelBg,
        surfaceTintColor: Colors.transparent,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(10),
          side: const BorderSide(color: border),
        ),
        titleTextStyle: const TextStyle(
          color: textStrong,
          fontSize: 18,
          fontWeight: titleWeight,
        ),
        contentTextStyle: const TextStyle(color: text, fontSize: 14),
      ),
      snackBarTheme: SnackBarThemeData(
        backgroundColor: panelElev,
        contentTextStyle: const TextStyle(color: text),
        behavior: SnackBarBehavior.floating,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(8),
          side: const BorderSide(color: border),
        ),
      ),
      tooltipTheme: TooltipThemeData(
        decoration: BoxDecoration(
          color: panelElev,
          borderRadius: BorderRadius.circular(6),
          border: Border.all(color: border),
        ),
        textStyle: const TextStyle(color: text, fontSize: 12),
      ),
      menuTheme: MenuThemeData(
        style: MenuStyle(
          backgroundColor: WidgetStatePropertyAll(panelElev),
          surfaceTintColor: WidgetStatePropertyAll(Colors.transparent),
        ),
      ),
    );
  }
}
