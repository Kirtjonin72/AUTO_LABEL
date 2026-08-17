import 'package:autolabel/models/dataset_image.dart';

/// Lazy view over a dataset for grid navigation without copying full lists.
class DatasetCatalog {
  const DatasetCatalog({
    required this.totalCount,
    required this.labeledCount,
    required this.currentIndex,
    required this.imageAt,
    this.ensureIndexLoaded,
  });

  final int totalCount;
  final int labeledCount;
  final int currentIndex;
  final DatasetImage? Function(int index) imageAt;
  final Future<void> Function(int index)? ensureIndexLoaded;
}
