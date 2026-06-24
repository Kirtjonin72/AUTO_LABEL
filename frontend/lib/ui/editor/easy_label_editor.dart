import 'package:autolabel/core/editor_theme.dart';
import 'package:autolabel/models/editor_category.dart';
import 'package:autolabel/models/app_workspace.dart';
import 'package:autolabel/providers/app_state_provider.dart';
import 'package:autolabel/ui/editor/category_color_picker.dart';
import 'package:autolabel/ui/editor/confirm_delete_image.dart';
import 'package:autolabel/ui/editor/editor_tool_rail.dart';
import 'package:autolabel/ui/editor/grid_explorer_page.dart';
import 'package:autolabel/ui/widgets/export_format_panel.dart';
import 'package:autolabel/ui/widgets/info_callout.dart';
import 'package:autolabel/ui/widgets/label_with_info_row.dart';
import 'package:autolabel/ui/widgets/label_canvas.dart';
import 'package:autolabel/ui/widgets/prompt_help_text.dart';
import 'package:autolabel/ui/widgets/sam_model_selector.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';

Future<void> _confirmDeleteEditorImage(BuildContext context) async {
  final provider = context.read<AppStateProvider>();
  if (provider.editorBusy ||
      provider.samProcessing ||
      provider.datasetTotalCount == 0) {
    return;
  }

  final image = provider.currentDatasetImage;
  if (image == null) {
    return;
  }

  final confirmed = await showConfirmDeleteImageDialog(context, image.fileName);
  if (confirmed != true || !context.mounted) {
    return;
  }

  await provider.deleteCurrentImage();
}

Future<void> _openEditorGridExplorer(BuildContext context) async {
  final provider = context.read<AppStateProvider>();
  if (provider.datasetTotalCount == 0) {
    return;
  }

  final result = await GridExplorerPage.push(
    context,
    initialSort: provider.gridExplorerSort,
    initialDisplayOrder: provider.gridExplorerOrder,
    initialScrollOffset: provider.gridExplorerScrollOffset,
    onSortChanged: provider.setGridExplorerSort,
    onScrollOffsetChanged: provider.setGridExplorerScrollOffset,
  );

  if (result == null || !context.mounted) {
    return;
  }

  await provider.selectDatasetImage(result, waitForLoad: true);
}

class EasyLabelEditor extends StatefulWidget {
  const EasyLabelEditor({super.key});

  @override
  State<EasyLabelEditor> createState() => _EasyLabelEditorState();
}

class _EasyLabelEditorState extends State<EasyLabelEditor> {
  final _focusNode = FocusNode(debugLabel: 'editorCanvas');

  @override
  void dispose() {
    _focusNode.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return ColoredBox(
      color: EditorTheme.pageBg,
      child: Shortcuts(
        shortcuts: const {
          SingleActivator(LogicalKeyboardKey.digit1): _SelectClassIntent(1),
          SingleActivator(LogicalKeyboardKey.digit2): _SelectClassIntent(2),
          SingleActivator(LogicalKeyboardKey.digit3): _SelectClassIntent(3),
          SingleActivator(LogicalKeyboardKey.digit4): _SelectClassIntent(4),
          SingleActivator(LogicalKeyboardKey.digit5): _SelectClassIntent(5),
          SingleActivator(LogicalKeyboardKey.digit6): _SelectClassIntent(6),
          SingleActivator(LogicalKeyboardKey.digit7): _SelectClassIntent(7),
          SingleActivator(LogicalKeyboardKey.digit8): _SelectClassIntent(8),
          SingleActivator(LogicalKeyboardKey.digit9): _SelectClassIntent(9),
          SingleActivator(LogicalKeyboardKey.keyA): _NavigateIntent(-1),
          SingleActivator(LogicalKeyboardKey.arrowLeft): _NavigateIntent(-1),
          SingleActivator(LogicalKeyboardKey.keyD): _NavigateIntent(1),
          SingleActivator(LogicalKeyboardKey.arrowRight): _NavigateIntent(1),
          SingleActivator(LogicalKeyboardKey.keyE): _ToggleEraserIntent(),
          SingleActivator(LogicalKeyboardKey.keyM): _ClearImageIntent(),
          SingleActivator(LogicalKeyboardKey.delete): _DeleteImageIntent(),
          SingleActivator(LogicalKeyboardKey.keyZ, control: true):
              _UndoIntent(),
          SingleActivator(LogicalKeyboardKey.keyY, control: true):
              _RedoIntent(),
        },
        child: Actions(
          actions: {
            _SelectClassIntent: CallbackAction<_SelectClassIntent>(
              onInvoke: (intent) {
                context.read<AppStateProvider>().selectCategoryByHotkey(
                      intent.hotkey,
                    );
                return null;
              },
            ),
            _NavigateIntent: CallbackAction<_NavigateIntent>(
              onInvoke: (intent) {
                context.read<AppStateProvider>().navigateEditor(intent.delta);
                return null;
              },
            ),
            _ToggleEraserIntent: CallbackAction<_ToggleEraserIntent>(
              onInvoke: (_) {
                context.read<AppStateProvider>().cycleToolWithKeyE();
                return null;
              },
            ),
            _ClearImageIntent: CallbackAction<_ClearImageIntent>(
              onInvoke: (_) {
                final provider = context.read<AppStateProvider>();
                if (provider.editorBusy) {
                  return null;
                }
                provider.clearCurrentImageAnnotations();
                return null;
              },
            ),
            _DeleteImageIntent: CallbackAction<_DeleteImageIntent>(
              onInvoke: (_) {
                _confirmDeleteEditorImage(context);
                return null;
              },
            ),
            _UndoIntent: CallbackAction<_UndoIntent>(
              onInvoke: (_) {
                context.read<AppStateProvider>().undoEditor();
                return null;
              },
            ),
            _RedoIntent: CallbackAction<_RedoIntent>(
              onInvoke: (_) {
                context.read<AppStateProvider>().redoEditor();
                return null;
              },
            ),
          },
          child: Focus(
            autofocus: true,
            focusNode: _focusNode,
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                _EditorSidebar(
                  focusNode: _focusNode,
                  onOpenProjects: () {
                    context.read<AppStateProvider>().setWorkspace(
                          AppWorkspace.projects,
                        );
                  },
                ),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      const _EditorTopBar(),
                      Expanded(
                        child: _EditorStage(
                          focusNode: _focusNode,
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

List<Widget> _buildFlatCategoryTiles(
  BuildContext context,
  AppStateProvider state,
) {
  return List.generate(state.editorCategories.length, (index) {
    return _buildCategoryTile(
      context,
      state,
      state.editorCategories[index],
      index,
      topPadding: index == 0 ? 0 : 4,
    );
  });
}

Widget _buildCategoryTile(
  BuildContext context,
  AppStateProvider state,
  EditorCategory category,
  int index, {
  double topPadding = 4,
}) {
  final selected = state.activeCategoryIndex == index;
  final hotkeyLabel = index < 9 ? '${index + 1}. ' : '';
  return Padding(
    padding: EdgeInsets.only(top: topPadding),
    child: Material(
      color: selected ? EditorTheme.panelElev : Colors.transparent,
      borderRadius: BorderRadius.circular(8),
      child: InkWell(
        borderRadius: BorderRadius.circular(8),
        onTap: () =>
            context.read<AppStateProvider>().selectCategoryIndex(index),
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
          child: Row(
            children: [
              Tooltip(
                message: 'Change class color',
                child: Material(
                  color: Colors.transparent,
                  child: InkWell(
                    customBorder: const CircleBorder(),
                    onTap: state.editorReady
                        ? () => _pickCategoryColor(context, state, category)
                        : null,
                    child: Padding(
                      padding: const EdgeInsets.all(4),
                      child: Container(
                        width: 12,
                        height: 12,
                        decoration: BoxDecoration(
                          color: category.color,
                          shape: BoxShape.circle,
                          border: Border.all(
                            color: EditorTheme.border,
                            width: 1,
                          ),
                        ),
                      ),
                    ),
                  ),
                ),
              ),
              const SizedBox(width: 4),
              Expanded(
                child: Text(
                  '$hotkeyLabel${category.name}',
                  style: TextStyle(
                    color: selected ? EditorTheme.textStrong : EditorTheme.text,
                    fontWeight:
                        selected ? FontWeight.w600 : FontWeight.normal,
                  ),
                ),
              ),
              IconButton(
                tooltip: 'Rename class',
                padding: EdgeInsets.zero,
                constraints: const BoxConstraints(minWidth: 28, minHeight: 28),
                icon: Icon(
                  Icons.edit_outlined,
                  size: 16,
                  color: EditorTheme.text.withValues(alpha: 0.75),
                ),
                onPressed: state.editorReady
                    ? () => _showRenameClassDialog(
                          context,
                          category.id,
                          category.name,
                        )
                    : null,
              ),
              IconButton(
                tooltip: 'Delete class',
                padding: EdgeInsets.zero,
                constraints: const BoxConstraints(minWidth: 28, minHeight: 28),
                icon: Icon(
                  Icons.delete_outline,
                  size: 16,
                  color: EditorTheme.muted,
                ),
                onPressed: state.editorReady
                    ? () => _confirmDeleteClassDialog(
                          context,
                          category.id,
                          category.name,
                        )
                    : null,
              ),
            ],
          ),
        ),
      ),
    ),
  );
}

Future<void> _pickCategoryColor(
  BuildContext context,
  AppStateProvider state,
  EditorCategory category,
) async {
  final taken = state.editorCategories
      .where((entry) => entry.id != category.id)
      .map((entry) => entry.color)
      .toSet();
  final picked = await showCategoryColorPicker(
    context,
    current: category.color,
    takenColors: taken,
  );
  if (picked == null || !context.mounted) {
    return;
  }
  await context.read<AppStateProvider>().setEditorCategoryColor(
        category.id,
        picked,
      );
}

class _PanopticClassSections extends StatefulWidget {
  const _PanopticClassSections({required this.state});

  final AppStateProvider state;

  @override
  State<_PanopticClassSections> createState() => _PanopticClassSectionsState();
}

class _PanopticClassSectionsState extends State<_PanopticClassSections> {
  bool _thingsInfoExpanded = false;
  bool _stuffInfoExpanded = false;

  AppStateProvider get state => widget.state;

  Widget _buildClassSection({
    required String label,
    required String helpText,
    required bool infoExpanded,
    required VoidCallback onInfoPressed,
    required VoidCallback? onAdd,
    required List<EditorCategory> categories,
    required String emptyLabel,
    double topSpacing = 0,
  }) {
    final labelStyle = Theme.of(context).textTheme.labelLarge?.copyWith(
          color: EditorTheme.muted,
        );

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (topSpacing > 0) SizedBox(height: topSpacing),
        LabelWithInfoRow(
          label: label,
          labelStyle: labelStyle,
          enabled: state.editorReady,
          infoExpanded: infoExpanded,
          onInfoPressed: onInfoPressed,
          rowHeight: 36,
          trailing: TextButton.icon(
            onPressed: onAdd,
            icon: const Icon(Icons.add_rounded, size: 18),
            label: const Text('Add'),
            style: TextButton.styleFrom(
              foregroundColor: EditorTheme.accentHover,
              padding: const EdgeInsets.symmetric(horizontal: 8),
            ),
          ),
        ),
        AnimatedSize(
          duration: const Duration(milliseconds: 200),
          curve: Curves.easeOut,
          alignment: Alignment.topCenter,
          child: infoExpanded
              ? Padding(
                  padding: const EdgeInsets.only(top: 8, bottom: 10),
                  child: InfoCallout(
                    text: helpText,
                    compact: true,
                    showIcon: false,
                  ),
                )
              : const SizedBox.shrink(),
        ),
        const SizedBox(height: 8),
        if (categories.isEmpty)
          Padding(
            padding: const EdgeInsets.only(bottom: 4),
            child: Text(
              emptyLabel,
              style: Theme.of(context).textTheme.bodySmall?.copyWith(
                    color: EditorTheme.muted,
                  ),
            ),
          )
        else
          ...categories.asMap().entries.map((entry) {
            final category = entry.value;
            final index = state.editorCategories.indexWhere(
              (item) => item.id == category.id,
            );
            return _buildCategoryTile(
              context,
              state,
              category,
              index,
              topPadding: entry.key == 0 ? 0 : 4,
            );
          }),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final thingCategories = state.editorThingCategories;
    final stuffCategories = state.editorStuffCategories;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          state.editorCategories.length <= 9
              ? 'Classes [1-9]'
              : 'Classes [1-9 hotkeys]',
          style: Theme.of(context).textTheme.labelLarge?.copyWith(
                color: EditorTheme.muted,
              ),
        ),
        const SizedBox(height: 8),
        _buildClassSection(
          label: 'Things',
          helpText: thingsPromptHelpText,
          infoExpanded: _thingsInfoExpanded,
          onInfoPressed: () =>
              setState(() => _thingsInfoExpanded = !_thingsInfoExpanded),
          onAdd: state.editorReady
              ? () => _showAddClassDialog(context, isThing: true)
              : null,
          categories: thingCategories,
          emptyLabel: 'No thing classes yet',
        ),
        _buildClassSection(
          label: 'Stuff',
          helpText: stuffPromptHelpText,
          infoExpanded: _stuffInfoExpanded,
          onInfoPressed: () =>
              setState(() => _stuffInfoExpanded = !_stuffInfoExpanded),
          onAdd: state.editorReady
              ? () => _showAddClassDialog(context, isThing: false)
              : null,
          categories: stuffCategories,
          emptyLabel: 'No stuff classes yet',
          topSpacing: 16,
        ),
      ],
    );
  }
}

Future<void> _showAddClassDialog(
  BuildContext context, {
  bool isThing = true,
}) async {
  final controller = TextEditingController();
  final title = isThing ? 'Add thing class' : 'Add stuff class';
  final hint =
      isThing ? 'e.g. person, car, bottle' : 'e.g. sky, road, grass';
  final added = await showDialog<bool>(
    context: context,
    builder: (dialogContext) {
      return AlertDialog(
        backgroundColor: EditorTheme.panelBg,
        title: Text(
          title,
          style: const TextStyle(color: EditorTheme.textStrong),
        ),
        content: TextField(
          controller: controller,
          autofocus: true,
          style: const TextStyle(color: EditorTheme.text),
          decoration: InputDecoration(
            labelText: 'Class name',
            labelStyle: const TextStyle(color: EditorTheme.muted),
            hintText: hint,
            hintStyle: TextStyle(color: EditorTheme.muted.withValues(alpha: 0.7)),
            enabledBorder: OutlineInputBorder(
              borderSide: BorderSide(color: EditorTheme.border),
            ),
            focusedBorder: const OutlineInputBorder(
              borderSide: BorderSide(color: EditorTheme.accent),
            ),
          ),
          textInputAction: TextInputAction.done,
          onSubmitted: (_) => Navigator.of(dialogContext).pop(true),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.of(dialogContext).pop(true),
            child: const Text('Add'),
          ),
        ],
      );
    },
  );

  if (added != true || !context.mounted) {
    controller.dispose();
    return;
  }

  await context
      .read<AppStateProvider>()
      .addEditorCategory(controller.text, isThing: isThing);
  controller.dispose();
}

Future<void> _showRenameClassDialog(
  BuildContext context,
  int categoryId,
  String currentName,
) async {
  final controller = TextEditingController(text: currentName);
  final renamed = await showDialog<bool>(
    context: context,
    builder: (dialogContext) {
      return AlertDialog(
        backgroundColor: EditorTheme.panelBg,
        title: const Text(
          'Rename class',
          style: TextStyle(color: EditorTheme.textStrong),
        ),
        content: TextField(
          controller: controller,
          autofocus: true,
          style: const TextStyle(color: EditorTheme.text),
          decoration: InputDecoration(
            labelText: 'Class name',
            labelStyle: const TextStyle(color: EditorTheme.muted),
            enabledBorder: OutlineInputBorder(
              borderSide: BorderSide(color: EditorTheme.border),
            ),
            focusedBorder: const OutlineInputBorder(
              borderSide: BorderSide(color: EditorTheme.accent),
            ),
          ),
          textInputAction: TextInputAction.done,
          onSubmitted: (_) => Navigator.of(dialogContext).pop(true),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.of(dialogContext).pop(true),
            child: const Text('Save'),
          ),
        ],
      );
    },
  );

  if (renamed != true || !context.mounted) {
    controller.dispose();
    return;
  }

  await context.read<AppStateProvider>().renameEditorCategory(
        categoryId,
        controller.text,
      );
  controller.dispose();
}

Future<void> _confirmDeleteClassDialog(
  BuildContext context,
  int categoryId,
  String className,
) async {
  final confirmed = await showDialog<bool>(
    context: context,
    builder: (dialogContext) {
      return AlertDialog(
        backgroundColor: EditorTheme.panelBg,
        title: const Text(
          'Delete class',
          style: TextStyle(color: EditorTheme.textStrong),
        ),
        content: Text(
          'Delete "$className"? All annotations for this class will be '
          'removed from the dataset.',
          style: TextStyle(color: EditorTheme.text.withValues(alpha: 0.9)),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.of(dialogContext).pop(true),
            child: const Text('Delete'),
          ),
        ],
      );
    },
  );

  if (confirmed != true || !context.mounted) {
    return;
  }

  await context.read<AppStateProvider>().deleteEditorCategory(categoryId);
}

class _EditorSidebar extends StatelessWidget {
  const _EditorSidebar({
    required this.focusNode,
    required this.onOpenProjects,
  });

  final FocusNode focusNode;
  final VoidCallback onOpenProjects;

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppStateProvider>();

    return Container(
      width: EditorTheme.sidebarWidth,
      color: EditorTheme.sidebarBg,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Expanded(
            child: ListView(
              padding: const EdgeInsets.fromLTRB(14, 16, 14, 8),
              children: [
                if (state.activeProject != null || state.editorFolder != null) ...[
                  Text(
                    'Project',
                    style: Theme.of(context).textTheme.labelLarge?.copyWith(
                          color: EditorTheme.muted,
                          letterSpacing: 0.4,
                        ),
                  ),
                  const SizedBox(height: 8),
                  Text(
                    state.activeProject?.name ?? state.editorFolder!,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: Theme.of(context).textTheme.bodySmall?.copyWith(
                          color: EditorTheme.muted,
                          height: 1.3,
                          fontWeight: state.activeProject != null
                              ? FontWeight.w600
                              : FontWeight.normal,
                        ),
                  ),
                  const SizedBox(height: 16),
                ] else
                  OutlinedButton.icon(
                    onPressed: state.backendReady ? onOpenProjects : null,
                    icon: const Icon(Icons.folder_special_outlined, size: 18),
                    label: const Text('Open project'),
                    style: OutlinedButton.styleFrom(
                      foregroundColor: EditorTheme.text,
                      side: const BorderSide(color: EditorTheme.border),
                      backgroundColor: EditorTheme.panelBg,
                    ),
                  ),
                if (state.editorFolder == null && state.activeProject == null)
                  const SizedBox(height: 16),
                _ModeBadge(mode: state.editorAnnotationMode),
                if (state.editorAnnotationMode ==
                    EditorAnnotationMode.segmentation) ...[
                  const SizedBox(height: 16),
                  EditorSamModelSelector(
                    value: state.editorSegmentationModel,
                    enabled: !state.samProcessing,
                    onChanged:
                        context.read<AppStateProvider>().setSegmentationModel,
                  ),
                ],
                if (state.editorReady) ...[
                  const SizedBox(height: 16),
                  const ExportFormatPanel(compact: true),
                ],
                if (state.editorAnnotationMode ==
                        EditorAnnotationMode.segmentation &&
                    (state.interactionTool == EditorInteractionTool.brush ||
                        state.interactionTool ==
                            EditorInteractionTool.eraser)) ...[
                  const SizedBox(height: 16),
                  _BrushRadiusControl(
                    focusNode: focusNode,
                    isEraser:
                        state.interactionTool == EditorInteractionTool.eraser,
                    enabled: state.editorReady && !state.editorBusy,
                    radius: state.brushRadius,
                    onPreview:
                        context.read<AppStateProvider>().previewBrushRadius,
                    onCommit: context.read<AppStateProvider>().setBrushRadius,
                  ),
                ],
                const SizedBox(height: 20),
                if (state.editorPanopticMode) ...[
                  _PanopticClassSections(state: state),
                ] else ...[
                  Row(
                    children: [
                      Expanded(
                        child: Text(
                          state.editorCategories.length <= 9
                              ? 'Classes [1-9]'
                              : 'Classes [1-9 hotkeys]',
                          style: Theme.of(context).textTheme.labelLarge?.copyWith(
                                color: EditorTheme.muted,
                              ),
                        ),
                      ),
                      TextButton.icon(
                        onPressed: state.editorReady
                            ? () => _showAddClassDialog(context)
                            : null,
                        icon: const Icon(Icons.add_rounded, size: 18),
                        label: const Text('Add'),
                        style: TextButton.styleFrom(
                          foregroundColor: EditorTheme.accentHover,
                          padding: const EdgeInsets.symmetric(horizontal: 8),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 8),
                  ..._buildFlatCategoryTiles(context, state),
                ],
                const SizedBox(height: 12),
                EditorToolRail(
                  mode: state.editorAnnotationMode,
                  activeTool: state.interactionTool,
                  onSelectSam: context.read<AppStateProvider>().selectSamTool,
                  onSelectBrush:
                      context.read<AppStateProvider>().selectBrushTool,
                  onSelectDrawBox:
                      context.read<AppStateProvider>().selectDrawBoxTool,
                  onSelectEraser:
                      context.read<AppStateProvider>().selectEraserTool,
                ),
                if (state.datasetTotalCount > 0)
                  EditorDatasetActions(
                    enabled: !state.editorBusy && !state.samProcessing,
                    onBrowse: () => _openEditorGridExplorer(context),
                    onDelete: () => _confirmDeleteEditorImage(context),
                  ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _EditorTopBar extends StatelessWidget {
  const _EditorTopBar();

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppStateProvider>();
    final image = state.currentDatasetImage;
    final total = state.datasetTotalCount;
    final category = state.activeCategory;
    final tool = state.interactionTool;

    final detailLine = total == 0
        ? 'Open a folder from the sidebar'
        : category == null
            ? state.editorPanopticMode
                ? 'Add thing/stuff classes (sidebar) or run Label folder from Create${tool == EditorInteractionTool.eraser ? ' · Eraser ON' : ''}'
                : 'Add a class to label with SAM${tool == EditorInteractionTool.eraser ? ' · Eraser ON' : ''}'
            : 'Active class: ${category.name}${tool == EditorInteractionTool.eraser ? ' · Eraser ON' : ''}';

    return Container(
      height: EditorTheme.topBarHeight,
      padding: const EdgeInsets.symmetric(horizontal: 18),
      decoration: const BoxDecoration(
        color: EditorTheme.panelBg,
        border: Border(bottom: BorderSide(color: EditorTheme.border)),
      ),
      child: Stack(
        fit: StackFit.expand,
        children: [
          Row(
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: [
                    Text(
                      total == 0
                          ? 'No dataset loaded'
                          : image?.fileName ?? '',
                      style: Theme.of(context).textTheme.titleSmall?.copyWith(
                            color: tool == EditorInteractionTool.eraser
                                ? EditorTheme.danger
                                : EditorTheme.accentHover,
                            fontWeight: FontWeight.w600,
                          ),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      detailLine,
                      style: Theme.of(context).textTheme.bodySmall?.copyWith(
                            color: EditorTheme.muted,
                          ),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                    ),
                  ],
                ),
              ),
              if (total > 0)
                _EditorImageNavigator(
                  frame: state.editorNavigationPosition,
                  total: total,
                  enabled: !state.editorBusy && !state.samProcessing,
                  onPrevious: () =>
                      context.read<AppStateProvider>().navigateEditor(-1),
                  onNext: () =>
                      context.read<AppStateProvider>().navigateEditor(1),
                ),
            ],
          ),
          if (state.editorToastMessage?.trim().isNotEmpty == true)
            IgnorePointer(
              child: Center(
                child: Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 120),
                  child: _EditorTopBarStatus(
                    message: state.editorToastMessage,
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }
}

class _EditorTopBarStatus extends StatelessWidget {
  const _EditorTopBarStatus({required this.message});

  final String? message;

  static bool _looksLikeError(String text) {
    final lower = text.toLowerCase();
    return lower.contains('fail') ||
        lower.contains('error') ||
        lower.contains('could not') ||
        lower.contains('not ready');
  }

  @override
  Widget build(BuildContext context) {
    final text = message?.trim();
    if (text == null || text.isEmpty) {
      return const SizedBox.shrink();
    }

    final isError = _looksLikeError(text);
    final color = isError ? EditorTheme.danger : EditorTheme.accentHover;

    return AnimatedSwitcher(
      duration: const Duration(milliseconds: 150),
      child: Text(
        text,
        key: ValueKey(text),
        textAlign: TextAlign.center,
        maxLines: 2,
        overflow: TextOverflow.ellipsis,
        style: Theme.of(context).textTheme.bodySmall?.copyWith(
              color: color,
              fontWeight: FontWeight.w600,
            ),
      ),
    );
  }
}

class _EditorImageNavigator extends StatelessWidget {
  const _EditorImageNavigator({
    required this.frame,
    required this.total,
    required this.enabled,
    required this.onPrevious,
    required this.onNext,
  });

  final int frame;
  final int total;
  final bool enabled;
  final VoidCallback onPrevious;
  final VoidCallback onNext;

  @override
  Widget build(BuildContext context) {
    final counterStyle = Theme.of(context).textTheme.labelLarge?.copyWith(
          fontWeight: FontWeight.w600,
        );

    return DecoratedBox(
      decoration: BoxDecoration(
        color: EditorTheme.panelElev,
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: EditorTheme.border),
      ),
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 2),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            IconButton(
              tooltip: 'Previous image (A / ←)',
              visualDensity: VisualDensity.compact,
              icon: const Icon(Icons.chevron_left_rounded, size: 22),
              color: enabled ? EditorTheme.text : EditorTheme.muted,
              onPressed: enabled ? onPrevious : null,
            ),
            RichText(
              text: TextSpan(
                style: counterStyle,
                children: [
                  TextSpan(
                    text: '$frame',
                    style: TextStyle(color: EditorTheme.accentHover),
                  ),
                  TextSpan(
                    text: ' / $total',
                    style: const TextStyle(color: EditorTheme.muted),
                  ),
                ],
              ),
            ),
            IconButton(
              tooltip: 'Next image (D / →)',
              visualDensity: VisualDensity.compact,
              icon: const Icon(Icons.chevron_right_rounded, size: 22),
              color: enabled ? EditorTheme.text : EditorTheme.muted,
              onPressed: enabled ? onNext : null,
            ),
          ],
        ),
      ),
    );
  }
}

class _EditorStage extends StatelessWidget {
  const _EditorStage({required this.focusNode});

  final FocusNode focusNode;

  @override
  Widget build(BuildContext context) {
    return Consumer<AppStateProvider>(
      builder: (context, state, _) {
        return _buildStage(context, state);
      },
    );
  }

  Widget _buildStage(BuildContext context, AppStateProvider state) {
    if (state.activeProject != null && !state.activeProject!.hasImagesDir) {
      return Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 420),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(
                Icons.photo_library_outlined,
                size: 56,
                color: EditorTheme.muted.withValues(alpha: 0.8),
              ),
              const SizedBox(height: 16),
              Text(
                state.activeProject!.name,
                style: Theme.of(context).textTheme.titleLarge?.copyWith(
                      color: EditorTheme.text,
                    ),
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: 8),
              Text(
                'This project has no images yet. Configure folders from Projects.',
                style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                      color: EditorTheme.muted,
                      height: 1.4,
                    ),
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: 20),
              OutlinedButton.icon(
                onPressed: state.backendReady
                    ? () {
                        context.read<AppStateProvider>().setWorkspace(
                              AppWorkspace.projects,
                            );
                      }
                    : null,
                icon: const Icon(Icons.folder_special_outlined),
                label: const Text('Go to Projects'),
              ),
            ],
          ),
        ),
      );
    }

    if (state.editorFolder == null && state.activeProject == null) {
      return Center(
        child: Text(
          'Open a project from Projects to start labeling',
          style: Theme.of(context).textTheme.bodyLarge?.copyWith(
                color: EditorTheme.muted,
              ),
          textAlign: TextAlign.center,
        ),
      );
    }

    if (state.editorDatasetLoading) {
      return const Center(
        child: CircularProgressIndicator(color: EditorTheme.accent),
      );
    }

    if (!state.editorReady && state.datasetTotalCount == 0) {
      return Center(
        child: Text(
          state.statusMessage ?? 'Could not load dataset',
          style: Theme.of(context).textTheme.bodyLarge?.copyWith(
                color: EditorTheme.muted,
              ),
          textAlign: TextAlign.center,
        ),
      );
    }

    if (state.datasetTotalCount == 0) {
      return Center(
        child: Text(
          'No images found in images/ or folder root',
          style: Theme.of(context).textTheme.bodyLarge?.copyWith(
                color: EditorTheme.muted,
              ),
        ),
      );
    }

    if (state.currentDatasetImage == null) {
      return const Center(
        child: CircularProgressIndicator(color: EditorTheme.accent),
      );
    }

    final image = state.currentDatasetImage!;

    return Stack(
      fit: StackFit.expand,
      children: [
        ValueListenableBuilder<int>(
          valueListenable: state.brushRadiusLive,
          builder: (context, brushRadius, _) {
            return LabelCanvas(
              key: ValueKey(image.fileName),
              imagePath: image.imagePath,
              imageWidth: image.width,
              imageHeight: image.height,
              annotations: state.visibleAnnotations,
              annotationMode: state.editorAnnotationMode,
              tool: state.interactionTool,
              activeClassColor:
                  state.activeCategory?.color ?? EditorTheme.accent,
              categoryColors: state.editorCategoryColors,
              brushRadius: brushRadius,
              inputBlocked: state.samProcessing,
              samLoading: state.samProcessing,
              pendingSamPoint: state.pendingSamPoint,
              onRequestFocus: () => focusNode.requestFocus(),
              onCreateBox: state.interactionTool == EditorInteractionTool.drawBox
                  ? state.createAnnotationFromBox
                  : null,
              onSamPointClick: state.interactionTool == EditorInteractionTool.sam
                  ? state.createSamMaskAt
                  : null,
              onCreateBrushMask:
                  state.interactionTool == EditorInteractionTool.brush
                      ? state.commitBrushMask
                      : null,
              onSessionStart:
                  state.interactionTool == EditorInteractionTool.brush ||
                          state.interactionTool == EditorInteractionTool.eraser
                      ? state.beginStrokeSession
                      : null,
              onSessionFinish:
                  state.interactionTool == EditorInteractionTool.brush ||
                          state.interactionTool == EditorInteractionTool.eraser
                      ? ({cancel = false}) =>
                          state.finishStrokeSession(cancel: cancel)
                      : null,
              onCommitEraserMask:
                  state.interactionTool == EditorInteractionTool.eraser &&
                          state.editorAnnotationMode ==
                              EditorAnnotationMode.segmentation
                      ? state.commitEraserMask
                      : null,
              onEraserClick:
                  state.interactionTool == EditorInteractionTool.eraser &&
                          state.editorAnnotationMode == EditorAnnotationMode.bbox
                      ? (point) {
                          context.read<AppStateProvider>().deleteAnnotationAt(
                                point,
                                image.width.toDouble(),
                                image.height.toDouble(),
                              );
                        }
                      : null,
            );
          },
        ),
        if (state.annotationsLoading || state.editorBusy || state.samProcessing)
          const Align(
            alignment: Alignment.topRight,
            child: Padding(
              padding: EdgeInsets.all(12),
              child: SizedBox(
                width: 22,
                height: 22,
                child: CircularProgressIndicator(
                  strokeWidth: 2,
                  color: EditorTheme.accent,
                ),
              ),
            ),
          ),
      ],
    );
  }
}

class _BrushRadiusControl extends StatefulWidget {
  const _BrushRadiusControl({
    required this.focusNode,
    required this.isEraser,
    required this.enabled,
    required this.radius,
    required this.onPreview,
    required this.onCommit,
  });

  final FocusNode focusNode;
  final bool isEraser;
  final bool enabled;
  final int radius;
  final ValueChanged<int> onPreview;
  final ValueChanged<int> onCommit;

  @override
  State<_BrushRadiusControl> createState() => _BrushRadiusControlState();
}

class _BrushRadiusControlState extends State<_BrushRadiusControl> {
  late double _localValue;
  bool _isDragging = false;

  @override
  void initState() {
    super.initState();
    _localValue = widget.radius.toDouble();
  }

  @override
  void didUpdateWidget(covariant _BrushRadiusControl oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (_isDragging) {
      return;
    }
    if (widget.radius.toDouble() != _localValue) {
      _localValue = widget.radius.toDouble();
    }
  }

  @override
  Widget build(BuildContext context) {
    final accent =
        widget.isEraser ? EditorTheme.eraserAccent : EditorTheme.accent;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            Expanded(
              child: Text(
                widget.isEraser ? 'Eraser size' : 'Brush size',
                style: Theme.of(context).textTheme.labelLarge?.copyWith(
                      color: EditorTheme.muted,
                    ),
              ),
            ),
            Text(
              '${_localValue.round()}px',
              style: Theme.of(context).textTheme.labelLarge?.copyWith(
                    color: accent,
                    fontWeight: FontWeight.w600,
                  ),
            ),
          ],
        ),
        SliderTheme(
          data: SliderTheme.of(context).copyWith(
            showValueIndicator: ShowValueIndicator.never,
            overlayShape: const RoundSliderOverlayShape(overlayRadius: 12),
          ),
          child: Slider(
            value: _localValue,
            min: 1,
            max: 80,
            activeColor: accent,
            onChanged: widget.enabled
                ? (value) {
                    final rounded = value.round();
                    setState(() {
                      _isDragging = true;
                      _localValue = value;
                    });
                    widget.onPreview(rounded);
                  }
                : null,
            onChangeEnd: widget.enabled
                ? (value) {
                    final rounded = value.round();
                    setState(() {
                      _isDragging = false;
                      _localValue = value;
                    });
                    widget.onCommit(rounded);
                    widget.focusNode.requestFocus();
                  }
                : (_) {
                    setState(() => _isDragging = false);
                    widget.focusNode.requestFocus();
                  },
          ),
        ),
      ],
    );
  }
}

class _ModeBadge extends StatelessWidget {
  const _ModeBadge({required this.mode});

  final EditorAnnotationMode mode;

  @override
  Widget build(BuildContext context) {
    final isSeg = mode == EditorAnnotationMode.segmentation;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
      decoration: BoxDecoration(
        color: isSeg
            ? EditorTheme.success.withValues(alpha: 0.12)
            : EditorTheme.accent.withValues(alpha: 0.12),
        borderRadius: BorderRadius.circular(8),
        border: Border.all(
          color: isSeg ? EditorTheme.success : EditorTheme.accent,
        ),
      ),
      child: Text(
        isSeg ? 'Segmentation · masks' : 'Detection · boxes',
        style: TextStyle(
          color: isSeg ? EditorTheme.success : EditorTheme.accentHover,
          fontWeight: FontWeight.w600,
          fontSize: 14,
        ),
      ),
    );
  }
}

class _SelectClassIntent extends Intent {
  const _SelectClassIntent(this.hotkey);
  final int hotkey;
}

class _NavigateIntent extends Intent {
  const _NavigateIntent(this.delta);
  final int delta;
}

class _ToggleEraserIntent extends Intent {
  const _ToggleEraserIntent();
}

class _ClearImageIntent extends Intent {
  const _ClearImageIntent();
}

class _DeleteImageIntent extends Intent {
  const _DeleteImageIntent();
}

class _UndoIntent extends Intent {
  const _UndoIntent();
}

class _RedoIntent extends Intent {
  const _RedoIntent();
}
