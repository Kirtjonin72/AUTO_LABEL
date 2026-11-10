import 'package:autolabel/core/constants.dart';
import 'package:autolabel/core/editor_theme.dart';
import 'package:autolabel/models/autolabel_project.dart';
import 'package:autolabel/providers/app_state_provider.dart';
import 'package:autolabel/services/folder_picker_service.dart';
import 'package:autolabel/ui/widgets/editor_dropdown.dart';
import 'package:autolabel/ui/widgets/project_settings_dialog.dart';
import 'package:autolabel/ui/widgets/project_cover_image.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

class CreateProjectDialog extends StatefulWidget {
  const CreateProjectDialog({super.key});

  @override
  State<CreateProjectDialog> createState() => _CreateProjectDialogState();
}

class _CreateProjectDialogState extends State<CreateProjectDialog> {
  final _nameController = TextEditingController();
  final _datasetController = TextEditingController();
  final _imagesController = TextEditingController();
  final _exportController = TextEditingController();
  final _picker = const FolderPickerService();
  bool _creating = false;
  bool _showAdvanced = false;
  String _pipelineMode = 'detection';

  @override
  void dispose() {
    _nameController.dispose();
    _datasetController.dispose();
    _imagesController.dispose();
    _exportController.dispose();
    super.dispose();
  }

  Future<void> _pickDataset() async {
    final path = await _picker.pickDirectory(
      description: 'Select an existing dataset folder',
    );
    if (path == null) {
      return;
    }
    _datasetController.text = path;
    if (_nameController.text.trim().isEmpty) {
      _nameController.text = _nameFromDatasetFolder(path);
    }
    setState(() {});
  }

  String _nameFromDatasetFolder(String path) {
    final parts = path.split(RegExp(r'[\\/]')).where((part) => part.isNotEmpty);
    final names = parts.toList();
    if (names.isEmpty) {
      return '';
    }
    if (names.last.toLowerCase() == 'images' && names.length > 1) {
      return names[names.length - 2];
    }
    return names.last;
  }

  Future<void> _pickImages() async {
    final path =
        await _picker.pickDirectory(description: 'Select images folder');
    if (path != null) {
      _imagesController.text = path;
    }
  }

  Future<void> _pickExport() async {
    final path = await _picker.pickDirectory(
        description: 'Select export folder for labels');
    if (path != null) {
      _exportController.text = path;
    }
  }

  Future<void> _submit() async {
    if (_creating) {
      return;
    }
    setState(() => _creating = true);
    final created = await context.read<AppStateProvider>().createProject(
          name:
              _nameController.text.trim().isEmpty ? null : _nameController.text,
          imagesDir: _imagesController.text.trim().isEmpty
              ? null
              : _imagesController.text,
          exportDir: _exportController.text.trim().isEmpty
              ? null
              : _exportController.text,
          datasetDir: _datasetController.text.trim().isEmpty
              ? null
              : _datasetController.text,
          pipelineMode: _pipelineMode,
        );
    if (!mounted) {
      return;
    }
    setState(() => _creating = false);
    if (created) {
      Navigator.of(context).pop(true);
    }
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      scrollable: true,
      title: const Text('Create project'),
      content: SizedBox(
        width: 480,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            TextField(
              controller: _nameController,
              autofocus: true,
              decoration: const InputDecoration(
                labelText: 'Project name',
                hintText: 'New Project #1',
                border: OutlineInputBorder(),
              ),
              onSubmitted: (_) => _submit(),
            ),
            const SizedBox(height: 16),
            Text('Type', style: Theme.of(context).textTheme.titleSmall),
            const SizedBox(height: 12),
            EditorDropdown(
              value: _pipelineMode,
              items: AppConstants.pipelineModes,
              itemLabel: AppConstants.pipelineModeLabel,
              enabled: !_creating,
              onChanged: (mode) => setState(() => _pipelineMode = mode),
            ),
            const SizedBox(height: 16),
            TextField(
              controller: _imagesController,
              enabled: !_creating,
              decoration: InputDecoration(
                labelText: 'Images folder',
                border: const OutlineInputBorder(),
                suffixIcon: IconButton(
                  tooltip: 'Browse',
                  onPressed: _creating ? null : _pickImages,
                  icon: const Icon(Icons.folder_open),
                ),
              ),
            ),
            const SizedBox(height: 12),
            TextField(
              controller: _exportController,
              enabled: !_creating,
              decoration: InputDecoration(
                labelText: 'Export folder',
                border: const OutlineInputBorder(),
                suffixIcon: IconButton(
                  tooltip: 'Browse',
                  onPressed: _creating ? null : _pickExport,
                  icon: const Icon(Icons.folder_open),
                ),
              ),
            ),
            const SizedBox(height: 4),
            TextButton.icon(
              onPressed: _creating
                  ? null
                  : () => setState(() => _showAdvanced = !_showAdvanced),
              icon: Icon(_showAdvanced ? Icons.expand_less : Icons.expand_more),
              label: Text(
                _showAdvanced ? 'Hide existing dataset' : 'Existing dataset',
              ),
            ),
            if (_showAdvanced) ...[
              const SizedBox(height: 4),
              TextField(
                controller: _datasetController,
                enabled: !_creating,
                decoration: InputDecoration(
                  labelText: 'Existing dataset',
                  hintText: 'Folder that already has images and labels',
                  border: const OutlineInputBorder(),
                  suffixIcon: IconButton(
                    tooltip: 'Browse',
                    onPressed: _creating ? null : _pickDataset,
                    icon: const Icon(Icons.folder_open),
                  ),
                ),
              ),
              const SizedBox(height: 8),
              Text(
                'Use this to open a dataset that already has images and labels.',
                style: Theme.of(context).textTheme.bodySmall,
              ),
            ],
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: _creating ? null : () => Navigator.of(context).pop(false),
          child: const Text('Cancel'),
        ),
        FilledButton(
          onPressed: _creating ? null : _submit,
          child: _creating
              ? const SizedBox(
                  width: 18,
                  height: 18,
                  child: CircularProgressIndicator(strokeWidth: 2),
                )
              : const Text('Create'),
        ),
      ],
    );
  }
}

class NewProjectCard extends StatelessWidget {
  const NewProjectCard({
    super.key,
    required this.onTap,
    this.enabled = true,
  });

  final VoidCallback onTap;
  final bool enabled;

  @override
  Widget build(BuildContext context) {
    return Card(
      clipBehavior: Clip.antiAlias,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(12),
        side: BorderSide(
          color: EditorTheme.accent.withValues(alpha: 0.35),
        ),
      ),
      child: InkWell(
        onTap: enabled ? onTap : null,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Expanded(
              child: DecoratedBox(
                decoration: BoxDecoration(
                  gradient: LinearGradient(
                    begin: Alignment.topLeft,
                    end: Alignment.bottomRight,
                    colors: [
                      EditorTheme.panelElev,
                      EditorTheme.accent.withValues(alpha: 0.22),
                    ],
                  ),
                ),
                child: Center(
                  child: DecoratedBox(
                    decoration: BoxDecoration(
                      color: EditorTheme.accent.withValues(alpha: 0.18),
                      borderRadius: BorderRadius.circular(16),
                      border: Border.all(
                        color: EditorTheme.accent.withValues(alpha: 0.45),
                      ),
                    ),
                    child: const SizedBox(
                      width: 64,
                      height: 64,
                      child: Icon(
                        Icons.add_rounded,
                        size: 40,
                        color: EditorTheme.accent,
                      ),
                    ),
                  ),
                ),
              ),
            ),
            Padding(
              padding: const EdgeInsets.all(12),
              child: Text(
                'New project',
                style: Theme.of(context).textTheme.titleMedium?.copyWith(
                      color: EditorTheme.accent,
                      fontWeight: FontWeight.w600,
                    ),
              ),
            ),
            const SizedBox(height: 48),
          ],
        ),
      ),
    );
  }
}

class ProjectCard extends StatelessWidget {
  const ProjectCard({
    super.key,
    required this.project,
    required this.onOpen,
    required this.onDelete,
  });

  final AutolabelProject project;
  final VoidCallback onOpen;
  final VoidCallback onDelete;

  @override
  Widget build(BuildContext context) {
    final cover = project.coverPath;
    final subtitle = project.hasImagesDir
        ? '${project.imageCount} images${project.hasLabels ? ' · labeled' : ''}'
        : 'No images yet';

    return Card(
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onOpen,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Expanded(
              child: ProjectCoverImage(
                path: cover,
                coverRevision: project.coverRevision,
                placeholder: Container(
                  color: Theme.of(context).colorScheme.surfaceContainerHighest,
                  child: Icon(
                    project.hasImagesDir
                        ? Icons.image_outlined
                        : Icons.folder_open_outlined,
                    size: 48,
                  ),
                ),
              ),
            ),
            Padding(
              padding: const EdgeInsets.all(12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    project.name,
                    style: Theme.of(context).textTheme.titleMedium,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                  ),
                  const SizedBox(height: 4),
                  Text(
                    subtitle,
                    style: Theme.of(context).textTheme.bodySmall,
                  ),
                  Text(
                    AppConstants.pipelineModeLabel(project.pipelineMode),
                    style: Theme.of(context).textTheme.bodySmall?.copyWith(
                          color: Theme.of(context).colorScheme.primary,
                        ),
                  ),
                  if (project.exportDir.isNotEmpty) ...[
                    const SizedBox(height: 4),
                    Text(
                      project.exportDir,
                      style: Theme.of(context).textTheme.bodySmall,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                    ),
                  ],
                ],
              ),
            ),
            Align(
              alignment: Alignment.centerRight,
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  IconButton(
                    tooltip: 'Project settings',
                    onPressed: () =>
                        showProjectSettingsDialog(context, project),
                    icon: const Icon(Icons.settings_outlined),
                  ),
                  IconButton(
                    tooltip: 'Delete project',
                    onPressed: onDelete,
                    icon: const Icon(Icons.delete_outline),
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
