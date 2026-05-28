import 'package:autolabel/core/constants.dart';
import 'package:autolabel/models/autolabel_project.dart';
import 'package:flutter/material.dart';

class ActiveProjectBanner extends StatelessWidget {
  const ActiveProjectBanner({super.key, required this.project});

  final AutolabelProject project;

  @override
  Widget build(BuildContext context) {
    final modeLabel = project.isSegmentation
        ? AppConstants.pipelineModeLabel('instance')
        : AppConstants.pipelineModeLabel('detection');

    return Card(
      color: Theme.of(context).colorScheme.primaryContainer.withValues(alpha: 0.35),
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
                    'Active project: ${project.name}',
                    style: Theme.of(context).textTheme.titleSmall,
                  ),
                  const SizedBox(height: 2),
                  Text(
                    project.hasImagesDir
                        ? '$modeLabel · ${project.imagesDir}'
                        : '$modeLabel · add an images folder in the editor first',
                    style: Theme.of(context).textTheme.bodySmall,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}
