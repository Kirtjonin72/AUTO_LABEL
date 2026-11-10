import 'package:autolabel/providers/app_state_provider.dart';

/// Optional suffix for dropdown labels when a model is not installed.
String modelDropdownSuffix(AppStateProvider state, String modelId) {
  if (state.isModelInstalled(modelId)) {
    return '';
  }
  return ' (not installed)';
}

String formatModelBytes(int bytes) {
  if (bytes <= 0) {
    return '0 B';
  }
  if (bytes < 1024 * 1024) {
    return '${(bytes / 1024).toStringAsFixed(1)} KB';
  }
  if (bytes < 1024 * 1024 * 1024) {
    return '${(bytes / (1024 * 1024)).toStringAsFixed(1)} MB';
  }
  return '${(bytes / (1024 * 1024 * 1024)).toStringAsFixed(2)} GB';
}
