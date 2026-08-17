import 'package:autolabel/core/constants.dart';
import 'package:autolabel/models/autolabel_project.dart';
import 'package:flutter/material.dart';

class ActiveProjectBanner extends StatelessWidget {
  const ActiveProjectBanner({super.key, required this.project});

  final AutolabelProject project;

  @override
  Widget build(BuildContext context) {
    final modeLabel = AppConstants.pipelineModeLabel(project.pipelineMode);

    return Card(
      color: Theme.of(context)
          .colorScheme
          .primaryContainer
          .withValues(alpha: 0.35),
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
        child: Row(
          children: [
            Icon(
              Icons.folder_special,
              color: Theme.of(context).colorScheme.primary,
            ),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    project.name,
                    style: Theme.of(context).textTheme.titleSmall,
                  ),
                  if (project.hasImagesDir) ...[
                    const SizedBox(height: 2),
                    Text(
                      '$modeLabel · ${project.imagesDir}',
                      style: Theme.of(context).textTheme.bodySmall,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                    ),
                  ] else ...[
                    const SizedBox(height: 2),
                    Text(
                      modeLabel,
                      style: Theme.of(context).textTheme.bodySmall,
                    ),
                  ],
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}
