/// Root widget for AUTOLABEL.
///
/// Creates the global [AppStateProvider] (state + backend), applies the dark
/// editor theme, and shows [HomeScreen]. Shuts down the backend on dispose.
import 'dart:async';
import 'dart:io';

import 'package:autolabel/core/editor_theme.dart';
import 'package:autolabel/providers/app_state_provider.dart';
import 'package:autolabel/ui/screens/home_screen.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

class AutolabelApp extends StatefulWidget {
  const AutolabelApp({super.key});

  @override
  State<AutolabelApp> createState() => _AutolabelAppState();
}

class _AutolabelAppState extends State<AutolabelApp> {
  late final AppStateProvider _provider;

  @override
  void initState() {
    super.initState();
    _provider = AppStateProvider();
  }

  @override
  void dispose() {
    if (Platform.isWindows) {
      _provider.shutdownSync();
    } else {
      unawaited(_provider.shutdown());
    }
    _provider.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return ChangeNotifierProvider.value(
      value: _provider,
      child: MaterialApp(
        title: 'AUTOLABEL',
        theme: EditorTheme.materialTheme(),
        darkTheme: EditorTheme.materialTheme(),
        themeMode: ThemeMode.dark,
        home: const HomeScreen(),
      ),    );
  }
}
