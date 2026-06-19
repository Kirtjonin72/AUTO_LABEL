import 'package:autolabel/providers/app_state_provider.dart';

String webDownloadControlsText(AppStateProvider state) {
  final parts = <String>[
    'Web download controls\n\n'
        'Contact email — Required before downloading. Stored locally as '
        'APP_CONTACT_EMAIL and sent in the HTTP User-Agent for Wikimedia.\n'
        'Sources — Choose and reorder web image sources (left = higher priority).\n'
        'Filter downloads with CLIP — ON keeps images that match your search '
        'prompt; OFF skips CLIP for faster downloads (roughly 2 min vs 3.5 min '
        'per 100 images).\n'
        'Count — Number of images to download.',
  ];

  if (state.labelImagesEnabled) {
    parts.add(
      'Download + label also uses the Labeling section (prompts, model, export format). '
      'CLIP only filters what gets saved during download—it is not part of the labeling model stack.',
    );
  }

  return parts.join('\n\n');
}

const localFolderControlsText =
    'Local folder controls\n\n'
    'Folder — Path to images to label.\n'
    'Entire folder — ON labels every unlabeled image; OFF limits how many to process.\n'
    'Count — Max unlabeled images when Entire folder is OFF (sorted by filename; '
    'already labeled images are skipped first).';

String createDatasetControlsHelpText(AppStateProvider state) {
  if (state.usesLocalFolder) {
    return localFolderControlsText;
  }
  return webDownloadControlsText(state);
}
