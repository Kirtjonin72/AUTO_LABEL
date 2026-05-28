import 'package:autolabel/providers/app_state_provider.dart';

const wikimediaCommonsDisclaimerText =
    'This application facilitates automated downloading of files hosted on '
    'Wikimedia Commons through its public API. Downloaded images are subject '
    'to their respective free licenses on Wikimedia. You are responsible for '
    'verifying terms of use and attribution requirements if you use the images '
    'outside a private scope.';

String promptHelpText(
  AppStateProvider state, {
  required bool showMiningPrompt,
}) {
  if (state.pipelineMode == 'panoptic') {
    final parts = <String>[];
    if (showMiningPrompt) {
      parts.add('Download prompt: used to search and filter downloaded images.');
    }
    parts.add('Things prompt: SAM 3.1 uses your text prompts directly for segmentation.');
    parts.add(
      'Stuff prompt: background and materials — all pixels of the same class share one label.',
    );
    return parts.join('\n\n');
  }
  return wikimediaCommonsDisclaimerText;
}
