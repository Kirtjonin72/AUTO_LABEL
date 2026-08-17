import 'package:autolabel/core/editor_theme.dart';
import 'package:autolabel/providers/app_state_provider.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

class RetrievalSourceSelector extends StatelessWidget {
  const RetrievalSourceSelector({
    super.key,
    required this.enabled,
    this.minimal = false,
  });

  final bool enabled;
  final bool minimal;

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppStateProvider>();
    final sources = state.retrievalSources;
    final selected = state.selectedRetrievalSourceIds;
    final warning = state.retrievalSourcesMessage;

    if (sources.isEmpty) {
      final contactMissing = !state.miningContactConfigured;
      final theme = Theme.of(context);
      return Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            minimal ? 'Sources' : 'Image sources',
            style: theme.textTheme.titleSmall,
          ),
          const SizedBox(height: 6),
          Text(
            contactMissing
                ? 'Save your contact email above to enable Wikimedia Commons.'
                : (warning ??
                    'No download sources are available for this install.'),
            style: theme.textTheme.bodySmall?.copyWith(
              color: contactMissing
                  ? theme.colorScheme.onSurface.withValues(alpha: 0.72)
                  : theme.colorScheme.error,
            ),
          ),
        ],
      );
    }

    if (sources.length == 1) {
      return const SizedBox.shrink();
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            Text(
              minimal ? 'Sources' : 'Image sources',
              style: Theme.of(context).textTheme.titleSmall,
            ),
            const Spacer(),
            TextButton(
              onPressed: enabled ? state.selectAllRetrievalSources : null,
              child: const Text('All'),
            ),
            TextButton(
              onPressed: enabled ? state.clearRetrievalSources : null,
              child: const Text('None'),
            ),
          ],
        ),
        if (!minimal) ...[
          const SizedBox(height: 4),
          Text(
            'Search order follows priority (left to right). '
            'Drag a chip horizontally to reorder. '
            'Leave all selected to use every configured source.',
            style: Theme.of(context).textTheme.bodySmall,
          ),
        ],
        const SizedBox(height: 8),
        SizedBox(
          height: 40,
          child: ReorderableListView.builder(
            scrollDirection: Axis.horizontal,
            buildDefaultDragHandles: false,
            padding: EdgeInsets.zero,
            clipBehavior: Clip.none,
            itemCount: sources.length,
            onReorderItem: enabled
                ? (oldIndex, newIndex) {
                    final unadjustedNewIndex =
                        oldIndex < newIndex ? newIndex + 1 : newIndex;
                    state.reorderRetrievalSources(
                      oldIndex,
                      unadjustedNewIndex,
                    );
                  }
                : (_, __) {},
            proxyDecorator: (child, index, animation) {
              return Material(
                elevation: 4,
                color: Colors.transparent,
                shadowColor: Colors.black54,
                child: child,
              );
            },
            itemBuilder: (context, index) {
              final source = sources[index];
              final isSelected = selected.contains(source.id);
              return ReorderableDragStartListener(
                key: ValueKey(source.id),
                index: index,
                enabled: enabled,
                child: Padding(
                  padding: EdgeInsets.only(
                    right: index < sources.length - 1 ? 8 : 0,
                  ),
                  child: _SourceChip(
                    label: source.label,
                    selected: isSelected,
                    enabled: enabled,
                    onSelected: (_) => state.toggleRetrievalSource(source.id),
                  ),
                ),
              );
            },
          ),
        ),
        if (selected.isEmpty) ...[
          const SizedBox(height: 6),
          Text(
            'Select at least one source before running the agent.',
            style: Theme.of(context).textTheme.bodySmall?.copyWith(
                  color: Theme.of(context).colorScheme.error,
                ),
          ),
        ],
      ],
    );
  }
}

class _SourceChip extends StatelessWidget {
  const _SourceChip({
    required this.label,
    required this.selected,
    required this.enabled,
    required this.onSelected,
  });

  final String label;
  final bool selected;
  final bool enabled;
  final ValueChanged<bool> onSelected;

  @override
  Widget build(BuildContext context) {
    final labelColor = selected ? EditorTheme.textStrong : EditorTheme.text;
    final backgroundColor = selected
        ? EditorTheme.accent.withValues(alpha: 0.22)
        : EditorTheme.panelElev;
    final borderColor = selected ? EditorTheme.accent : EditorTheme.border;

    return FilterChip(
      label: Text(
        label,
        overflow: TextOverflow.ellipsis,
        style: TextStyle(
          color: labelColor,
          fontSize: 15,
          fontWeight: selected ? FontWeight.w600 : FontWeight.w500,
        ),
      ),
      selected: selected,
      showCheckmark: true,
      checkmarkColor: EditorTheme.textStrong,
      backgroundColor: backgroundColor,
      selectedColor: backgroundColor,
      disabledColor: EditorTheme.panelElev.withValues(alpha: 0.6),
      side: BorderSide(color: borderColor),
      padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 0),
      onSelected: enabled ? onSelected : null,
    );
  }
}
