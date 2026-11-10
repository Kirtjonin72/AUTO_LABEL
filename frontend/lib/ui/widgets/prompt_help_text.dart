import 'package:autolabel/providers/app_state_provider.dart';

const thingsPromptHelpText =
    'Objects you can count, like a car, a person, or a bicycle. '
    'Each one gets its own id.';

const stuffPromptHelpText =
    'Areas you do not count one by one, like sky, road, grass, or a building. '
    'Pixels of the same class share one label.';

const _panopticPromptHelpLines =
    'Things: objects you can count, like a car or a person. Each one gets its own id.\n\n'
    'Stuff: areas like sky, road, or grass. Pixels of the same class share one label.';

const webDownloadDisclaimerText =
    'Download searches Bing for photos that match your prompt, then opens those '
    'pages and saves more photos of the same subject. Duplicates are dropped. '
    'Photos are saved as JPEG. With CLIP on, photos that do not match the prompt '
    'are dropped. Each image gets a .source.json file in the project sources folder, '
    'with the page it came from.\n\n'
    'These photos keep their original copyright. Check the license before you '
    'publish them or use them commercially.';

String promptHelpText(
  AppStateProvider state, {
  required bool showMiningPrompt,
}) {
  if (state.pipelineMode == 'panoptic') {
    final parts = <String>[];

    if (showMiningPrompt) {
      parts.add(
        'Download prompt: words used to search for images and to drop ones that do not match.',
      );
    }

    parts.add(_panopticPromptHelpLines);

    return parts.join('\n\n');
  }

  return webDownloadDisclaimerText;
}

String datasetHelpText(AppStateProvider state) {
  if (state.usesLocalFolder && !state.labelImagesEnabled) {
    return 'Turn on Download to get images from the web, or Label to '
        'mark images already in the folder.';
  }

  if (state.usesLocalFolder) {
    return labelFolderHelpText(state);
  }

  if (state.labelImagesEnabled) {
    return promptHelpText(
      state,
      showMiningPrompt: state.pipelineMode == 'panoptic',
    );
  }

  return webDownloadDisclaimerText;
}

String labelFolderHelpText(AppStateProvider state) {
  const limitNote =
      'Label every unlabeled image, or set a count. Images are taken in '
      'filename order. Images that already have labels are skipped.';

  switch (state.pipelineMode) {
    case 'detection':
      return 'Draws a box on each object named in the prompt.\n\n$limitNote';

    case 'semantic':
      return 'Marks the pixels that belong to the class named in the prompt.\n\n'
          '$limitNote';

    case 'panoptic':
      return 'Gives each countable object its own mask, and paints areas like '
          'sky or road as one class.\n\n'
          '$_panopticPromptHelpLines\n\n'
          '$limitNote';

    default:
      return 'Draws a mask around each object named in the prompt.\n\n'
          '$limitNote';
  }
}
