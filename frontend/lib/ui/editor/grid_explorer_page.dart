import 'dart:async';
import 'dart:io';
import 'dart:math' as math;

import 'package:autolabel/core/constants.dart';
import 'package:autolabel/core/editor_theme.dart';
import 'package:autolabel/models/dataset_image.dart';
import 'package:autolabel/models/grid_explorer_sort.dart';
import 'package:autolabel/providers/app_state_provider.dart';
import 'package:autolabel/ui/editor/confirm_delete_image.dart';
import 'package:autolabel/ui/editor/delete_image_button.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart' show ScrollCacheExtent;
import 'package:provider/provider.dart';

typedef GridExplorerSortChanged = void Function(
  GridExplorerSort sort,
  List<int>? displayOrder,
);

/// Full-screen thumbnail grid for jumping to any dataset image.
class GridExplorerPage extends StatefulWidget {
  const GridExplorerPage({
    super.key,
    required this.initialSort,
    required this.initialDisplayOrder,
    required this.initialScrollOffset,
    required this.onSortChanged,
    required this.onScrollOffsetChanged,
  });

  final GridExplorerSort initialSort;
  final List<int> initialDisplayOrder;
  final double initialScrollOffset;
  final GridExplorerSortChanged onSortChanged;
  final ValueChanged<double> onScrollOffsetChanged;

  static Future<int?> push(
    BuildContext context, {
    required GridExplorerSort initialSort,
    required List<int> initialDisplayOrder,
    required double initialScrollOffset,
    required GridExplorerSortChanged onSortChanged,
    required ValueChanged<double> onScrollOffsetChanged,
  }) {
    return Navigator.of(context).push<int>(
      MaterialPageRoute(
        fullscreenDialog: true,
        builder: (_) => GridExplorerPage(
          initialSort: initialSort,
          initialDisplayOrder: initialDisplayOrder,
          initialScrollOffset: initialScrollOffset,
          onSortChanged: onSortChanged,
          onScrollOffsetChanged: onScrollOffsetChanged,
        ),
      ),
    );
  }

  @override
  State<GridExplorerPage> createState() => _GridExplorerPageState();
}

class _GridExplorerPageState extends State<GridExplorerPage> {
  static const _background = Color(0xFF121214);
  static const _tileAspectRatio = 4 / 3;
  static const _maxCrossAxisExtent = 220.0;
  static const _mainAxisSpacing = 10.0;
  static const _crossAxisSpacing = 10.0;

  final _deletingIndices = ValueNotifier<Set<int>>({});
  late final ScrollController _gridScrollController;
  Timer? _scrollPrefetchTimer;

  late GridExplorerSort _sort;
  List<int>? _frozenDisplayOrder;
  bool _loadingSort = false;
  bool _prefetchingCatalog = false;
  bool _prefetchingSearch = false;
  String _searchQuery = '';
  int _crossAxisCount = 4;

  List<int> _displayOrderForTotal(int total) {
    if (_sort == GridExplorerSort.natural) {
      return List<int>.generate(total, (index) => index);
    }
    final order = _frozenDisplayOrder;
    if (order != null && order.length == total) {
      return order;
    }
    return List<int>.generate(total, (index) => index);
  }

  bool _matchesSearch(
    AppStateProvider provider,
    int datasetIndex,
    String rawQuery,
  ) {
    final query = rawQuery.trim().toLowerCase();
    if (query.isEmpty) {
      return true;
    }

    final indexText = '${datasetIndex + 1}';
    if (RegExp(r'^\d+$').hasMatch(query)) {
      if (indexText == query || indexText.startsWith(query)) {
        return true;
      }
    }

    final fileName = provider.datasetImageAt(datasetIndex)?.fileName;
    if (fileName != null && fileName.toLowerCase().contains(query)) {
      return true;
    }

    return false;
  }

  List<int> _filteredDisplayOrder(
    AppStateProvider provider,
    List<int> displayOrder,
  ) {
    final query = _searchQuery.trim();
    if (query.isEmpty) {
      return displayOrder;
    }
    return displayOrder
        .where((index) => _matchesSearch(provider, index, query))
        .toList();
  }

  bool _searchNeedsFilenameMetadata(String query) {
    final trimmed = query.trim();
    if (trimmed.isEmpty) {
      return false;
    }
    if (RegExp(r'[a-zA-Z.]').hasMatch(trimmed)) {
      return true;
    }
    return trimmed.startsWith('0');
  }

  bool _isAllMetadataLoaded(AppStateProvider provider) {
    final total = provider.datasetTotalCount;
    for (var index = 0; index < total; index++) {
      if (provider.datasetImageAt(index) == null) {
        return false;
      }
    }
    return true;
  }

  Future<void> _ensureSearchMetadata(AppStateProvider provider) async {
    if (!_searchNeedsFilenameMetadata(_searchQuery) ||
        _isAllMetadataLoaded(provider)) {
      return;
    }
    if (_prefetchingSearch) {
      return;
    }
    setState(() => _prefetchingSearch = true);
    try {
      await provider.prefetchAllDatasetPages();
    } finally {
      if (mounted) {
        setState(() => _prefetchingSearch = false);
      }
    }
  }

  Future<void> _onSearchChanged(
    AppStateProvider provider,
    String value,
  ) async {
    setState(() => _searchQuery = value);
    await _ensureSearchMetadata(provider);
    if (mounted) {
      setState(() {});
    }
  }

  void _clearSearch(AppStateProvider provider) {
    if (_searchQuery.isEmpty) {
      return;
    }
    setState(() => _searchQuery = '');
  }

  double get _tileMainAxisExtent =>
      _maxCrossAxisExtent / _tileAspectRatio + _mainAxisSpacing;

  List<int> _computeOrder(AppStateProvider provider, GridExplorerSort sort) {
    final total = provider.datasetTotalCount;
    final indices = List<int>.generate(total, (index) => index);
    if (sort == GridExplorerSort.natural) {
      return indices;
    }

    indices.sort((a, b) {
      final labeledA = provider.datasetImageAt(a)?.labeled ?? false;
      final labeledB = provider.datasetImageAt(b)?.labeled ?? false;
      if (labeledA != labeledB) {
        if (sort == GridExplorerSort.unlabeledFirst) {
          return labeledA ? 1 : -1;
        }
        return labeledA ? -1 : 1;
      }
      return a.compareTo(b);
    });
    return indices;
  }

  @override
  void dispose() {
    _scrollPrefetchTimer?.cancel();
    _gridScrollController.removeListener(_onGridScroll);
    _deletingIndices.dispose();
    _persistScrollOffset();
    _gridScrollController.dispose();
    super.dispose();
  }

  void _persistScrollOffset() {
    if (!_gridScrollController.hasClients) {
      return;
    }
    widget.onScrollOffsetChanged(_gridScrollController.offset);
  }

  void _updateCrossAxisCount(double width) {
    final next = math.max(
      1,
      ((width - 24 + _crossAxisSpacing) /
              (_maxCrossAxisExtent + _crossAxisSpacing))
          .floor(),
    );
    if (next != _crossAxisCount) {
      _crossAxisCount = next;
    }
  }

  void _onGridScroll() {
    _scrollPrefetchTimer?.cancel();
    _scrollPrefetchTimer = Timer(const Duration(milliseconds: 48), () {
      if (!mounted) {
        return;
      }
      _prefetchAroundViewport(prioritize: true);
    });
  }

  void _prefetchAroundViewport({bool prioritize = false}) {
    if (!_gridScrollController.hasClients) {
      return;
    }

    final provider = context.read<AppStateProvider>();
    final total = provider.datasetTotalCount;
    if (total <= 0) {
      return;
    }

    final displayOrder = _displayOrderForTotal(total);
    final offset = _gridScrollController.offset;
    final viewport = _gridScrollController.position.viewportDimension;
    final firstRow = math.max(0, (offset / _tileMainAxisExtent).floor() - 1);
    final lastRow = ((offset + viewport) / _tileMainAxisExtent).ceil() + 1;
    final firstDisplay = firstRow * _crossAxisCount;
    final lastDisplay = math.min(
      total - 1,
      (lastRow + 1) * _crossAxisCount - 1,
    );
    if (firstDisplay > lastDisplay) {
      return;
    }

    final pages = <int>{};
    for (var displayIndex = firstDisplay;
        displayIndex <= lastDisplay;
        displayIndex++) {
      pages.add(
        (displayOrder[displayIndex] ~/ AppConstants.datasetPageSize) *
            AppConstants.datasetPageSize,
      );
    }

    for (final pageStart in pages) {
      provider.requestDatasetPage(pageStart, prioritize: prioritize);
    }
  }

  Future<void> _prefetchAllMetadata() async {
    if (!mounted) {
      return;
    }
    setState(() => _prefetchingCatalog = true);
    try {
      await context.read<AppStateProvider>().prefetchAllDatasetPages();
    } finally {
      if (mounted) {
        setState(() => _prefetchingCatalog = false);
      }
    }
  }

  Future<void> _applySort(
    AppStateProvider provider,
    GridExplorerSort sort, {
    bool scrollToTop = true,
  }) async {
    setState(() => _loadingSort = true);
    await _prefetchAllMetadata();
    if (!mounted) {
      return;
    }
    setState(() {
      _sort = sort;
      _frozenDisplayOrder = sort == GridExplorerSort.natural
          ? null
          : _computeOrder(provider, sort);
      _loadingSort = false;
    });
    widget.onSortChanged(sort, _frozenDisplayOrder);

    if (scrollToTop &&
        sort != GridExplorerSort.natural &&
        _gridScrollController.hasClients) {
      await _gridScrollController.animateTo(
        0,
        duration: const Duration(milliseconds: 250),
        curve: Curves.easeOut,
      );
      widget.onScrollOffsetChanged(0);
    }
  }

  Future<void> _setSort(
      AppStateProvider provider, GridExplorerSort sort) async {
    if (_loadingSort) {
      return;
    }
    if (_sort == sort) {
      setState(() {
        _sort = GridExplorerSort.natural;
        _frozenDisplayOrder = null;
      });
      widget.onSortChanged(GridExplorerSort.natural, null);
      return;
    }

    await _applySort(provider, sort);
  }

  void _syncDisplayOrderAfterDelete(int deletedDatasetIndex) {
    if (_frozenDisplayOrder == null) {
      return;
    }
    setState(() {
      _frozenDisplayOrder = _frozenDisplayOrder!
          .where((index) => index != deletedDatasetIndex)
          .map((index) => index > deletedDatasetIndex ? index - 1 : index)
          .toList();
    });
    widget.onSortChanged(_sort, _frozenDisplayOrder);
  }

  Future<void> _deleteImageAt(
    BuildContext context,
    int datasetIndex,
    DatasetImage image,
  ) async {
    if (_deletingIndices.value.contains(datasetIndex)) {
      return;
    }

    final provider = context.read<AppStateProvider>();
    if (provider.editorBusy || provider.samProcessing) {
      if (context.mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text('Wait until the current operation finishes'),
          ),
        );
      }
      return;
    }

    final decision = await showConfirmDeleteImageDialog(
      context,
      image.fileName,
      offerLabelUpdate: provider.hasExportedLabels ||
          provider.existingExportFormats.isNotEmpty,
    );
    if (decision == null || !mounted) {
      return;
    }

    _deletingIndices.value = {..._deletingIndices.value, datasetIndex};
    try {
      final deleted = await provider.deleteDatasetImageAt(
        datasetIndex,
        allowWhileLoading: true,
      );
      if (!mounted || !deleted) {
        return;
      }
      if (decision.updateLabels) {
        await provider.syncExportedLabels();
      }

      _syncDisplayOrderAfterDelete(datasetIndex);

      if (provider.datasetTotalCount == 0) {
        if (context.mounted) {
          Navigator.pop(context);
        }
      }
    } finally {
      if (mounted) {
        final next = {..._deletingIndices.value}..remove(datasetIndex);
        _deletingIndices.value = next;
      }
    }
  }

  @override
  void initState() {
    super.initState();
    _sort = widget.initialSort;
    _gridScrollController = ScrollController(
      initialScrollOffset: widget.initialScrollOffset,
    );
    _gridScrollController.addListener(_onGridScroll);
    WidgetsBinding.instance.addPostFrameCallback((_) async {
      if (!mounted) {
        return;
      }
      final provider = context.read<AppStateProvider>();
      final total = provider.datasetTotalCount;
      if (_sort != GridExplorerSort.natural &&
          widget.initialDisplayOrder.length == total) {
        setState(() {
          _frozenDisplayOrder = List<int>.from(widget.initialDisplayOrder);
        });
      } else if (_sort != GridExplorerSort.natural) {
        await _applySort(provider, _sort, scrollToTop: false);
      }
      if (!mounted) {
        return;
      }
      await _restoreScrollOffset();
      if (!mounted) {
        return;
      }
      _prefetchAroundViewport(prioritize: true);
    });
  }

  Future<void> _restoreScrollOffset() async {
    final target = widget.initialScrollOffset;
    if (target <= 0) {
      return;
    }

    for (var attempt = 0; attempt < 5; attempt++) {
      if (!mounted || !_gridScrollController.hasClients) {
        return;
      }
      final maxScroll = _gridScrollController.position.maxScrollExtent;
      _gridScrollController.jumpTo(target.clamp(0.0, maxScroll));
      if ((_gridScrollController.offset - target).abs() < 1.0) {
        return;
      }
      await Future<void>.delayed(const Duration(milliseconds: 32));
    }
  }

  @override
  Widget build(BuildContext context) {
    return Selector<AppStateProvider, _GridExplorerHeader>(
      selector: (_, state) => _GridExplorerHeader(
        total: state.datasetTotalCount,
        labeledCount: state.labeledDatasetImageCount,
        isDeleting: state.editorBusy,
      ),
      builder: (context, header, _) {
        final provider = context.read<AppStateProvider>();
        final total = header.total;
        final displayOrder = _displayOrderForTotal(total);
        final filteredOrder = _filteredDisplayOrder(provider, displayOrder);
        final searching = _searchQuery.trim().isNotEmpty;
        final showSearchSpinner =
            _loadingSort || _prefetchingCatalog || _prefetchingSearch;

        return Scaffold(
          backgroundColor: _background,
          appBar: AppBar(
            backgroundColor: EditorTheme.panelBg,
            foregroundColor: EditorTheme.text,
            title: Text('Images ($total · ${header.labeledCount} labeled)'),
            leading: IconButton(
              tooltip: 'Close',
              icon: const Icon(Icons.close),
              onPressed: () => Navigator.pop(context),
            ),
          ),
          body: total == 0
              ? const Center(
                  child: Text(
                    'No images in dataset',
                    style: TextStyle(color: EditorTheme.muted),
                  ),
                )
              : Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Padding(
                      padding: const EdgeInsets.fromLTRB(16, 8, 16, 8),
                      child: TextField(
                        style: const TextStyle(color: EditorTheme.text),
                        decoration: InputDecoration(
                          hintText: 'Index or filename',
                          prefixIcon: const Icon(Icons.search),
                          suffixIcon: _searchQuery.isEmpty
                              ? null
                              : IconButton(
                                  tooltip: 'Clear search',
                                  icon: const Icon(Icons.close),
                                  onPressed: () => _clearSearch(provider),
                                ),
                          isDense: true,
                          filled: true,
                          fillColor: EditorTheme.panelElev,
                        ),
                        onChanged: (value) => _onSearchChanged(provider, value),
                      ),
                    ),
                    Padding(
                      padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
                      child: Wrap(
                        spacing: 12,
                        runSpacing: 6,
                        crossAxisAlignment: WrapCrossAlignment.center,
                        children: [
                          _LegendChip(
                            color: EditorTheme.success,
                            icon: Icons.check,
                            label: 'Labeled',
                            circled: true,
                            filled: true,
                            selected: _sort == GridExplorerSort.labeledFirst,
                            onTap: _loadingSort || header.isDeleting
                                ? null
                                : () => _setSort(
                                      provider,
                                      GridExplorerSort.labeledFirst,
                                    ),
                          ),
                          _LegendChip(
                            color: EditorTheme.danger,
                            icon: Icons.close,
                            label: 'Not labeled',
                            circled: true,
                            selected: _sort == GridExplorerSort.unlabeledFirst,
                            onTap: _loadingSort || header.isDeleting
                                ? null
                                : () => _setSort(
                                      provider,
                                      GridExplorerSort.unlabeledFirst,
                                    ),
                          ),
                          if (showSearchSpinner)
                            const SizedBox(
                              width: 16,
                              height: 16,
                              child: CircularProgressIndicator(strokeWidth: 2),
                            ),
                          if (searching)
                            Text(
                              '${filteredOrder.length} match${filteredOrder.length == 1 ? '' : 'es'}',
                              style: const TextStyle(
                                color: EditorTheme.muted,
                                fontSize: 14,
                              ),
                            ),
                        ],
                      ),
                    ),
                    Expanded(
                      child: filteredOrder.isEmpty
                          ? Center(
                              child: Text(
                                searching
                                    ? 'No images match "$_searchQuery"'
                                    : 'No images in dataset',
                                style:
                                    const TextStyle(color: EditorTheme.muted),
                              ),
                            )
                          : LayoutBuilder(
                              builder: (context, constraints) {
                                _updateCrossAxisCount(constraints.maxWidth);
                                return GridView.builder(
                                  controller: _gridScrollController,
                                  padding:
                                      const EdgeInsets.fromLTRB(12, 4, 12, 12),
                                  scrollCacheExtent:
                                      const ScrollCacheExtent.pixels(520),
                                  addAutomaticKeepAlives: false,
                                  addRepaintBoundaries: true,
                                  gridDelegate:
                                      const SliverGridDelegateWithMaxCrossAxisExtent(
                                    maxCrossAxisExtent: _maxCrossAxisExtent,
                                    mainAxisSpacing: _mainAxisSpacing,
                                    crossAxisSpacing: _crossAxisSpacing,
                                    childAspectRatio: _tileAspectRatio,
                                  ),
                                  itemCount: filteredOrder.length,
                                  itemBuilder: (context, index) {
                                    final datasetIndex = filteredOrder[index];
                                    return _GridTileSlot(
                                      key: ValueKey(datasetIndex),
                                      datasetIndex: datasetIndex,
                                      deletingIndices: _deletingIndices,
                                      onDelete: (image) => _deleteImageAt(
                                        context,
                                        datasetIndex,
                                        image,
                                      ),
                                      onOpen: () => Navigator.pop(
                                        context,
                                        datasetIndex,
                                      ),
                                    );
                                  },
                                );
                              },
                            ),
                    ),
                  ],
                ),
        );
      },
    );
  }
}

class _GridExplorerHeader {
  const _GridExplorerHeader({
    required this.total,
    required this.labeledCount,
    required this.isDeleting,
  });

  final int total;
  final int labeledCount;
  final bool isDeleting;

  @override
  bool operator ==(Object other) {
    return other is _GridExplorerHeader &&
        other.total == total &&
        other.labeledCount == labeledCount &&
        other.isDeleting == isDeleting;
  }

  @override
  int get hashCode => Object.hash(total, labeledCount, isDeleting);
}

class _GridTileSlot extends StatefulWidget {
  const _GridTileSlot({
    super.key,
    required this.datasetIndex,
    required this.deletingIndices,
    required this.onOpen,
    required this.onDelete,
  });

  final int datasetIndex;
  final ValueNotifier<Set<int>> deletingIndices;
  final VoidCallback onOpen;
  final ValueChanged<DatasetImage> onDelete;

  @override
  State<_GridTileSlot> createState() => _GridTileSlotState();
}

class _GridTileSlotState extends State<_GridTileSlot> {
  bool _requestedPage = false;

  void _ensurePageRequested(DatasetImage? image) {
    if (image != null || _requestedPage) {
      return;
    }
    _requestedPage = true;
    context.read<AppStateProvider>().requestDatasetPageForIndex(
          widget.datasetIndex,
          prioritize: true,
        );
  }

  @override
  Widget build(BuildContext context) {
    return Selector<AppStateProvider, _GridTileSnapshot>(
      selector: (_, state) => _GridTileSnapshot(
        image: state.datasetImageAt(widget.datasetIndex),
        isSelected: state.selectedImageIndex == widget.datasetIndex,
        isDeletingGlobal: state.editorBusy,
      ),
      builder: (context, snapshot, _) {
        _ensurePageRequested(snapshot.image);
        return ValueListenableBuilder<Set<int>>(
          valueListenable: widget.deletingIndices,
          builder: (context, deletingSet, _) {
            return RepaintBoundary(
              child: _GridTile(
                datasetIndex: widget.datasetIndex,
                image: snapshot.image,
                isSelected: snapshot.isSelected,
                isDeletingTile: deletingSet.contains(widget.datasetIndex),
                isDeleting: snapshot.isDeletingGlobal,
                onOpen: snapshot.image == null ? null : widget.onOpen,
                onDelete: snapshot.image == null
                    ? null
                    : () => widget.onDelete(snapshot.image!),
              ),
            );
          },
        );
      },
    );
  }
}

class _GridTileSnapshot {
  const _GridTileSnapshot({
    required this.image,
    required this.isSelected,
    required this.isDeletingGlobal,
  });

  final DatasetImage? image;
  final bool isSelected;
  final bool isDeletingGlobal;

  @override
  bool operator ==(Object other) {
    return other is _GridTileSnapshot &&
        other.image?.fileName == image?.fileName &&
        other.image?.labeled == image?.labeled &&
        other.isSelected == isSelected &&
        other.isDeletingGlobal == isDeletingGlobal;
  }

  @override
  int get hashCode => Object.hash(
        image?.fileName,
        image?.labeled,
        isSelected,
        isDeletingGlobal,
      );
}

class _GridTile extends StatelessWidget {
  const _GridTile({
    required this.datasetIndex,
    required this.image,
    required this.isSelected,
    required this.isDeletingTile,
    required this.isDeleting,
    required this.onOpen,
    required this.onDelete,
  });

  static const _selectedBorder = Colors.tealAccent;

  final int datasetIndex;
  final DatasetImage? image;
  final bool isSelected;
  final bool isDeletingTile;
  final bool isDeleting;
  final VoidCallback? onOpen;
  final VoidCallback? onDelete;

  @override
  Widget build(BuildContext context) {
    final isLoading = image == null;

    return GestureDetector(
      onTap: isLoading || isDeletingTile || isDeleting ? null : onOpen,
      child: DecoratedBox(
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(6),
          border: Border.all(
            color: isSelected ? _selectedBorder : EditorTheme.border,
            width: isSelected ? 3 : 1.5,
          ),
        ),
        child: ClipRRect(
          borderRadius: BorderRadius.circular(isSelected ? 4 : 5),
          child: Stack(
            fit: StackFit.expand,
            children: [
              const ColoredBox(color: EditorTheme.stageSurface),
              if (isLoading)
                const ColoredBox(
                  color: Color(0xFF1A1A1E),
                )
              else
                _ThumbnailImage(path: image!.imagePath),
              if (!isLoading)
                Positioned(
                  top: 6,
                  right: 6,
                  child: _LabelStatusBadge(labeled: image!.labeled),
                ),
              if (isDeletingTile)
                const ColoredBox(
                  color: Color(0x88000000),
                  child: Center(
                    child: SizedBox(
                      width: 22,
                      height: 22,
                      child: CircularProgressIndicator(
                        strokeWidth: 2,
                        color: EditorTheme.danger,
                      ),
                    ),
                  ),
                ),
              Positioned(
                left: 0,
                right: 0,
                bottom: 0,
                child: IgnorePointer(
                  child: DecoratedBox(
                    decoration: BoxDecoration(
                      gradient: LinearGradient(
                        begin: Alignment.bottomCenter,
                        end: Alignment.topCenter,
                        colors: [
                          Colors.black.withValues(alpha: 0.88),
                          Colors.transparent,
                        ],
                      ),
                    ),
                    child: Padding(
                      padding: const EdgeInsets.fromLTRB(6, 12, 34, 5),
                      child: Text(
                        isLoading
                            ? 'Image ${datasetIndex + 1}'
                            : '${datasetIndex + 1} · ${image!.fileName}',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          color: Colors.white,
                          fontSize: 14,
                          fontWeight: FontWeight.w500,
                        ),
                      ),
                    ),
                  ),
                ),
              ),
              if (!isLoading)
                Positioned(
                  right: 6,
                  bottom: 6,
                  child: DeleteImageIconButton(
                    tooltip: 'Delete image (Enter to confirm)',
                    enabled: !isDeletingTile && !isDeleting,
                    onPressed: onDelete,
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }
}

class _LegendChip extends StatelessWidget {
  const _LegendChip({
    required this.color,
    required this.icon,
    required this.label,
    this.circled = false,
    this.filled = false,
    this.selected = false,
    this.onTap,
  });

  final Color color;
  final IconData icon;
  final String label;
  final bool circled;
  final bool filled;
  final bool selected;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final chip = Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
      decoration: BoxDecoration(
        color: color.withValues(alpha: selected ? 0.22 : 0.12),
        borderRadius: BorderRadius.circular(999),
        border: Border.all(
          color: color.withValues(alpha: selected ? 0.85 : 0.35),
          width: selected ? 1.6 : 1,
        ),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (circled)
            Container(
              width: 16,
              height: 16,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: filled ? color : color.withValues(alpha: 0.18),
                border: filled ? null : Border.all(color: color, width: 1.2),
              ),
              child: Icon(
                icon,
                size: 10,
                color: filled ? Colors.white : color,
              ),
            )
          else
            Icon(icon, size: 14, color: color),
          const SizedBox(width: 4),
          Text(
            label,
            style: const TextStyle(
              color: EditorTheme.text,
              fontSize: 14,
              fontWeight: FontWeight.w500,
            ),
          ),
        ],
      ),
    );

    if (onTap == null) {
      return chip;
    }

    return Material(
      color: Colors.transparent,
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(999),
        child: chip,
      ),
    );
  }
}

class _LabelStatusBadge extends StatelessWidget {
  const _LabelStatusBadge({required this.labeled});

  final bool labeled;

  @override
  Widget build(BuildContext context) {
    if (labeled) {
      return Container(
        width: 20,
        height: 20,
        decoration: const BoxDecoration(
          color: EditorTheme.success,
          shape: BoxShape.circle,
        ),
        child: const Icon(
          Icons.check,
          size: 12,
          color: Colors.white,
        ),
      );
    }

    return Container(
      width: 20,
      height: 20,
      decoration: BoxDecoration(
        color: EditorTheme.danger.withValues(alpha: 0.92),
        shape: BoxShape.circle,
        border: Border.all(color: EditorTheme.danger, width: 1.2),
      ),
      child: const Icon(
        Icons.close,
        size: 12,
        color: Colors.white,
      ),
    );
  }
}

class _ThumbnailImage extends StatelessWidget {
  const _ThumbnailImage({required this.path});

  final String path;

  @override
  Widget build(BuildContext context) {
    return Image.file(
      File(path),
      fit: BoxFit.cover,
      alignment: Alignment.center,
      cacheWidth: 176,
      cacheHeight: 132,
      gaplessPlayback: true,
      isAntiAlias: false,
      filterQuality: FilterQuality.low,
      errorBuilder: (_, __, ___) => const Center(
        child: Icon(Icons.broken_image_outlined, color: EditorTheme.muted),
      ),
    );
  }
}
