import 'dart:io';

import 'package:flutter/material.dart';

/// Bust Flutter's in-memory cache for project cover files (always cover.jpg).
Future<void> refreshProjectCoverCache(String? path) async {
  if (path == null || path.isEmpty) {
    return;
  }
  final file = File(path);
  if (!file.existsSync()) {
    return;
  }
  PaintingBinding.instance.imageCache.evict(FileImage(file));
}

int? projectCoverRevisionToken(String? path, {int? coverRevision}) {
  if (coverRevision != null && coverRevision > 0) {
    return coverRevision;
  }
  if (path == null || path.isEmpty) {
    return null;
  }
  final file = File(path);
  if (!file.existsSync()) {
    return null;
  }
  return file.lastModifiedSync().millisecondsSinceEpoch;
}

class ProjectCoverImage extends StatelessWidget {
  const ProjectCoverImage({
    super.key,
    required this.path,
    this.coverRevision,
    this.fit = BoxFit.cover,
    this.placeholder,
  });

  final String? path;
  final int? coverRevision;
  final BoxFit fit;
  final Widget? placeholder;

  @override
  Widget build(BuildContext context) {
    final resolvedPath = path;
    if (resolvedPath == null ||
        resolvedPath.isEmpty ||
        !File(resolvedPath).existsSync()) {
      return placeholder ??
          Container(
            color: Theme.of(context).colorScheme.surfaceContainerHighest,
            child: const Icon(Icons.image_outlined, size: 48),
          );
    }

    final revision = projectCoverRevisionToken(
      resolvedPath,
      coverRevision: coverRevision,
    );

    return Image.file(
      File(resolvedPath),
      key: ValueKey('$resolvedPath-$revision'),
      fit: fit,
      gaplessPlayback: false,
      filterQuality: FilterQuality.medium,
    );
  }
}
