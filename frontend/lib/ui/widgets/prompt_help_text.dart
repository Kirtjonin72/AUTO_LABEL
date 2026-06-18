import 'package:autolabel/providers/app_state_provider.dart';

const thingsPromptHelpText =
    'Countable object instances (e.g. car, person, bicycle). '
    'Each detected instance gets its own segment ID.';

const stuffPromptHelpText =
    'Amorphous regions and background (e.g. sky, road, grass, building). '
    'All pixels of the same class share one label.';

const _panopticPromptHelpLines =
    'Things prompt: text query for countable instances.\n\n'
    'Stuff prompt: text query for amorphous regions—one label per class.';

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
    parts.add(_panopticPromptHelpLines);
    return parts.join('\n\n');
  }
  return wikimediaCommonsDisclaimerText;
}

String labelFolderHelpText(AppStateProvider state) {
  const limitNote =
      'You can label the whole folder or cap how many unlabeled images to process '
      '(sorted by filename). Already labeled images are skipped first.';
  switch (state.pipelineMode) {
    case 'detection':
      return 'Annotates images in a local folder with axis-aligned bounding '
          'boxes for the object class named in the prompt.\n\n$limitNote';
    case 'semantic':
      return 'Annotates images in a local folder with a per-pixel semantic '
          'mask for the class named in the prompt.\n\n$limitNote';
    case 'panoptic':
      return 'Annotates images in a local folder with panoptic labels '
          '(thing instances + stuff regions).\n\n'
          '$_panopticPromptHelpLines\n\n'
          '$limitNote';
    default:
      return 'Annotates images in a local folder with an instance '
          'segmentation mask per object matching the prompt / class name.\n\n'
          '$limitNote';
  }
}
