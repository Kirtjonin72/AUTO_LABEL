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



const wikimediaDisclaimerText =
    'Web download uses the official Wikimedia Commons MediaWiki API.\n\n'
    'You must provide your contact email before downloading. It is stored '
    'locally as APP_CONTACT_EMAIL and included in the HTTP User-Agent so '
    'Wikimedia can reach you about automated access. Rate limits apply to '
    'your internet connection (your IP), not a shared OAuth key.\n\n'
    'Image licenses vary (CC-BY, public domain, etc.). You are responsible '
    'for complying with each image license before publishing or commercial use.';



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

  return wikimediaDisclaimerText;

}



String datasetHelpText(AppStateProvider state) {

  if (state.usesLocalFolder) {

    return labelFolderHelpText(state);

  }

  if (state.labelImagesEnabled) {

    return promptHelpText(

      state,

      showMiningPrompt: state.pipelineMode == 'panoptic',

    );

  }

  return wikimediaDisclaimerText;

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


