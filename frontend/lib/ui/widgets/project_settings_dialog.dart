import 'package:autolabel/models/autolabel_project.dart';
import 'package:autolabel/providers/app_state_provider.dart';
import 'package:autolabel/services/folder_picker_service.dart';
import 'package:autolabel/ui/widgets/project_cover_image.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

Future<void> showProjectSettingsDialog(
  BuildContext context,
  AutolabelProject project,
) {
  return showDialog<void>(
    context: context,
    builder: (_) => ProjectSettingsDialog(project: project),
  );
}

class ProjectSettingsDialog extends StatefulWidget {
  const ProjectSettingsDialog({super.key, required this.project});

  final AutolabelProject project;

  @override
  State<ProjectSettingsDialog> createState() => _ProjectSettingsDialogState();
}

class _ProjectSettingsDialogState extends State<ProjectSettingsDialog> {
  final _folderPicker = const FolderPickerService();
  late final TextEditingController _nameController;
  late AutolabelProject _project;
  bool _saving = false;

  @override
  void initState() {
    super.initState();
    _project = widget.project;
    _nameController = TextEditingController(text: _project.name);
  }

  @override
  void dispose() {
    _nameController.dispose();
    super.dispose();
  }

  Future<void> _close() async {
    final name = _nameController.text.trim();
    if (name.isEmpty) {
      _showFeedback('Project name cannot be empty', isError: true);
      return;
    }
    if (name != _project.name) {
      await _updateProject(name: name);
      if (!mounted || _project.name != name) {
        return;
      }
    }
    Navigator.pop(context);
  }

  Future<void> _pickImagesFolder() async {
    final path = await _folderPicker.pickDirectory(
      description: 'Select images folder',
    );
    if (path == null || !mounted) {
      return;
    }
    await _updateProject(imagesDir: path, reloadEditor: true);
  }

  Future<void> _pickExportFolder() async {
    final path = await _folderPicker.pickDirectory(
      description: 'Select export folder for labels',
    );
    if (path == null || !mounted) {
      return;
    }
    await _updateProject(exportDir: path, reloadEditor: true);
  }

  Future<void> _pickCoverImage() async {
    final path = await _folderPicker.pickImageFile();
    if (path == null || !mounted) {
      return;
    }
    await _updateProject(coverImagePath: path);
  }

  Future<void> _resetCoverImage() async {
    await _updateProject(resetCover: true);
  }

  void _showFeedback(String message, {required bool isError}) {
    if (!mounted) {
      return;
    }
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(message),
        behavior: SnackBarBehavior.floating,
        backgroundColor: isError ? Theme.of(context).colorScheme.error : null,
      ),
    );
  }

  Future<void> _updateProject({
    String? name,
    String? imagesDir,
    String? exportDir,
    String? coverImagePath,
    bool resetCover = false,
    bool reloadEditor = false,
  }) async {
    setState(() => _saving = true);
    final provider = context.read<AppStateProvider>();
    final updated = await provider.updateProject(
      _project.id,
      name: name,
      imagesDir: imagesDir,
      exportDir: exportDir,
      coverImagePath: coverImagePath,
      resetCover: resetCover,
      reloadEditorIfActive: reloadEditor,
    );
    if (!mounted) {
      return;
    }

    final message = provider.statusMessage;
    if (updated != null &&
        (coverImagePath != null || resetCover) &&
        updated.coverPath != null) {
      await refreshProjectCoverCache(updated.coverPath);
    }
    if (!mounted) {
      return;
    }
    if (updated != null && _nameController.text != updated.name) {
      _nameController.value = TextEditingValue(
        text: updated.name,
        selection: TextSelection.collapsed(offset: updated.name.length),
      );
    }
    final feedback = updated != null
        ? (message ?? 'Project updated')
        : (message ?? 'Could not update project');
    setState(() {
      _saving = false;
      if (updated != null) {
        _project = updated;
      }
    });
    _showFeedback(feedback, isError: updated == null);
  }

  @override
  Widget build(BuildContext context) {
    final imagesLabel = _project.hasImagesDir && _project.imagesDir.isNotEmpty
        ? _project.imagesDir
        : 'Not set';
    final exportLabel =
        _project.exportDir.isNotEmpty ? _project.exportDir : 'Not set';
    final coverPath = _project.coverPath;

    return AlertDialog(
      title: const Text('Project settings'),
      content: SizedBox(
        width: 480,
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              TextField(
                controller: _nameController,
                enabled: !_saving,
                textInputAction: TextInputAction.done,
                decoration: const InputDecoration(
                  labelText: 'Project name',
                  border: OutlineInputBorder(),
                ),
                onSubmitted: (_) => _close(),
              ),
              const SizedBox(height: 20),
              ClipRRect(
                borderRadius: BorderRadius.circular(8),
                child: AspectRatio(
                  aspectRatio: 16 / 9,
                  child: ProjectCoverImage(
                    path: coverPath,
                    coverRevision: _project.coverRevision,
                  ),
                ),
              ),
              const SizedBox(height: 8),
              OutlinedButton.icon(
                onPressed: _saving ? null : _pickCoverImage,
                icon: const Icon(Icons.photo_outlined, size: 18),
                label: const Text('Choose cover image'),
              ),
              if (_project.hasImagesDir) ...[
                const SizedBox(height: 8),
                TextButton.icon(
                  onPressed: _saving ? null : _resetCoverImage,
                  icon: const Icon(Icons.refresh, size: 18),
                  label: const Text('Use first dataset image'),
                ),
              ],
              const SizedBox(height: 20),
              Text(
                'Images folder',
                style: Theme.of(context).textTheme.labelLarge,
              ),
              const SizedBox(height: 4),
              Text(
                imagesLabel,
                style: Theme.of(context).textTheme.bodySmall,
              ),
              const SizedBox(height: 8),
              OutlinedButton.icon(
                onPressed: _saving ? null : _pickImagesFolder,
                icon: const Icon(Icons.folder_open, size: 18),
                label: Text(
                  _project.hasImagesDir
                      ? 'Change images folder'
                      : 'Add images folder',
                ),
              ),
              const SizedBox(height: 20),
              Text(
                'Export folder',
                style: Theme.of(context).textTheme.labelLarge,
              ),
              const SizedBox(height: 4),
              Text(
                exportLabel,
                style: Theme.of(context).textTheme.bodySmall,
              ),
              const SizedBox(height: 8),
              OutlinedButton.icon(
                onPressed: _saving ? null : _pickExportFolder,
                icon: const Icon(Icons.upload_file, size: 18),
                label: const Text('Change export folder'),
              ),
              if (_saving) ...[
                const SizedBox(height: 16),
                const LinearProgressIndicator(),
              ],
            ],
          ),
        ),
      ),
      actions: [
        FilledButton(
          onPressed: _saving ? null : _close,
          child: const Text('Done'),
        ),
      ],
    );
  }
}
