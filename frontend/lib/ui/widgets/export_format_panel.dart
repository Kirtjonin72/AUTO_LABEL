import 'package:autolabel/core/constants.dart';
import 'package:autolabel/core/editor_theme.dart';
import 'package:autolabel/models/app_workspace.dart';
import 'package:autolabel/providers/app_state_provider.dart';
import 'package:autolabel/ui/widgets/export_labels_button.dart';
import 'package:autolabel/ui/widgets/info_callout.dart';
import 'package:autolabel/ui/widgets/label_with_info_row.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

class ExportFormatPanel extends StatefulWidget {
  const ExportFormatPanel({
    super.key,
    this.compact = false,
    this.embedded = false,
  });

  final bool compact;
  final bool embedded;

  @override
  State<ExportFormatPanel> createState() => _ExportFormatPanelState();
}

class _ExportFormatPanelState extends State<ExportFormatPanel> {
  final Set<String> _expandedInfo = {};

  bool get compact => widget.compact;

  void _toggleInfo(String format) {
    setState(() {
      if (_expandedInfo.contains(format)) {
        _expandedInfo.remove(format);
      } else {
        _expandedInfo.add(format);
      }
    });
  }

  Widget _buildDescription(String format) {
    final description = AppConstants.exportFormatDescription(format);
    final expanded = _expandedInfo.contains(format);

    return AnimatedSize(
      duration: const Duration(milliseconds: 200),
      curve: Curves.easeOut,
      alignment: Alignment.topCenter,
      child: expanded && description.isNotEmpty
          ? Padding(
              padding: EdgeInsets.only(
                top: compact ? 8 : 12,
                bottom: compact ? 10 : 14,
              ),
              child: InfoCallout(
                text: description,
                compact: compact,
                showIcon: false,
              ),
            )
          : const SizedBox.shrink(),
    );
  }

  Widget _buildFormatLabelRow(String format) {
    return LabelWithInfoRow(
      label: AppConstants.exportFormatShortLabel(format),
      labelStyle: TextStyle(fontSize: compact ? 12 : null),
      infoExpanded: _expandedInfo.contains(format),
      onInfoPressed: () => _toggleInfo(format),
      rowHeight: compact ? 36 : 48,
    );
  }

  Widget buildFormatTile(String format, bool running, Set<String> selected) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          crossAxisAlignment: CrossAxisAlignment.center,
          children: [
            SizedBox(
              width: compact ? 36 : 40,
              height: compact ? 36 : 48,
              child: Checkbox(
                value: selected.contains(format),
                onChanged: running
                    ? null
                    : (checked) {
                        context.read<AppStateProvider>().toggleExportFormat(
                              format,
                              checked ?? false,
                            );
                      },
                materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
                visualDensity: VisualDensity.compact,
              ),
            ),
            _buildFormatLabelRow(format),
          ],
        ),
        _buildDescription(format),
      ],
    );
  }

  Widget buildSectionTitle(String title) {
    return Padding(
      padding: EdgeInsets.only(top: compact ? 4 : 8, bottom: 4),
      child: Text(
        title,
        style: Theme.of(context).textTheme.labelLarge?.copyWith(
              color: EditorTheme.muted,
              fontSize: compact ? 11 : 12,
              fontWeight: FontWeight.w600,
            ),
      ),
    );
  }

  Future<void> confirmRemove(String format) async {
    final label = AppConstants.exportFormatShortLabel(format);
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('Remove format'),
        content: Text(
          'Delete $label files from the export folder? '
          'Your annotations in the editor are not affected.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialogContext, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(dialogContext, true),
            child: const Text('Delete'),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) {
      return;
    }
    await context.read<AppStateProvider>().removeExportedFormat(format);
  }

  Widget buildExportedFormatTile(String format, bool running) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Material(
          type: MaterialType.transparency,
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.center,
            children: [
              SizedBox(
                width: compact ? 36 : 40,
                child: Center(
                  child: Container(
                    width: 18,
                    height: 18,
                    decoration: const BoxDecoration(
                      color: EditorTheme.success,
                      shape: BoxShape.circle,
                    ),
                    child: const Icon(
                      Icons.check,
                      size: 12,
                      color: Colors.white,
                    ),
                  ),
                ),
              ),
              Expanded(
                child: _buildFormatLabelRow(format),
              ),
              IconButton(
                tooltip: 'Delete exported files',
                padding: EdgeInsets.zero,
                constraints: BoxConstraints(
                  minWidth: compact ? 28 : 32,
                  minHeight: compact ? 28 : 32,
                ),
                icon: const Icon(Icons.delete_outline, size: 18),
                color: EditorTheme.muted,
                onPressed: running ? null : () => confirmRemove(format),
              ),
            ],
          ),
        ),
        _buildDescription(format),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppStateProvider>();
    final running = state.isRunningAgent || state.syncingExports;
    final inEditor = state.workspace == AppWorkspace.editor;
    final options =
        AppConstants.exportFormatsForPipelineMode(state.pipelineMode);
    final selected = state.exportFormats.toSet();

    final formatTiles = inEditor
        ? _buildEditorFormatSections(
            context,
            options: options,
            existing: state.existingExportFormats,
            buildFormatTile: (format) =>
                buildFormatTile(format, running, selected),
            buildExportedFormatTile: (format) =>
                buildExportedFormatTile(format, running),
            buildSectionTitle: buildSectionTitle,
            compact: compact,
          )
        : options
            .map((format) => buildFormatTile(format, running, selected))
            .toList();

    final content = Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          widget.embedded
              ? 'Export'
              : (compact ? 'Export' : 'Label export formats'),
          style: widget.embedded
              ? EditorTheme.sectionHeaderStyle(context)
              : (compact
                  ? Theme.of(context).textTheme.labelLarge
                  : Theme.of(context).textTheme.titleMedium),
        ),
        SizedBox(height: compact ? 8 : 12),
        ...formatTiles,
        if (inEditor) ...[
          const SizedBox(height: 8),
          ExportLabelsButton(compact: compact),
        ],
      ],
    );

    if (compact || widget.embedded) {
      return content;
    }

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: content,
      ),
    );
  }
}

List<Widget> _buildEditorFormatSections(
  BuildContext context, {
  required List<String> options,
  required List<String> existing,
  required Widget Function(String format) buildFormatTile,
  required Widget Function(String format) buildExportedFormatTile,
  required Widget Function(String title) buildSectionTitle,
  required bool compact,
}) {
  final exported = options.where(existing.contains).toList();
  final pending =
      options.where((format) => !existing.contains(format)).toList();
  final widgets = <Widget>[];

  if (exported.isNotEmpty) {
    widgets
      ..add(buildSectionTitle('On disk'))
      ..addAll(exported.map(buildExportedFormatTile));
  }

  if (pending.isNotEmpty) {
    widgets.add(
      buildSectionTitle('Available formats'),
    );
    widgets.addAll(pending.map(buildFormatTile));
  }

  if (exported.isEmpty && pending.isEmpty) {
    widgets.add(
      Text(
        'No export formats available for this pipeline mode.',
        style: Theme.of(context).textTheme.bodySmall?.copyWith(
              color: EditorTheme.muted,
            ),
      ),
    );
  }

  return widgets;
}
