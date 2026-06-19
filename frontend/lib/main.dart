/// Flutter app entry point.
/// Initializes the widget binding and runs [AutolabelApp].
import 'package:autolabel/app.dart';
import 'package:flutter/material.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const AutolabelApp());
}
