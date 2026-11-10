// Root widget for AUTOLABEL.
//
// Creates the global AppStateProvider (state + backend), applies the dark
// editor theme, and shows HomeScreen. Shuts down the backend on dispose.
import 'dart:async';
import 'dart:io';

import 'package:autolabel/core/editor_theme.dart';
import 'package:autolabel/core/terms_acceptance.dart';
import 'package:autolabel/providers/app_state_provider.dart';
import 'package:autolabel/ui/screens/home_screen.dart';
import 'package:autolabel/ui/screens/terms_screen.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

class AutolabelApp extends StatefulWidget {
  const AutolabelApp({super.key});

  @override
  State<AutolabelApp> createState() => _AutolabelAppState();
}

class _AutolabelAppState extends State<AutolabelApp>
    with WidgetsBindingObserver {
  late final AppStateProvider _provider;
  bool _shutdownStarted = false;
  bool _termsAccepted = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _termsAccepted = TermsAcceptance.isAccepted;
    _provider = AppStateProvider();
  }

  void _shutdownBackend() {
    if (_shutdownStarted) {
      return;
    }
    _shutdownStarted = true;
    if (Platform.isWindows) {
      _provider.shutdownSync();
    } else {
      unawaited(_provider.shutdown());
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.detached) {
      _shutdownBackend();
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _shutdownBackend();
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
        home: _termsAccepted
            ? const HomeScreen()
            : TermsScreen(
                onAccepted: () => setState(() => _termsAccepted = true),
              ),
      ),
    );
  }
}
