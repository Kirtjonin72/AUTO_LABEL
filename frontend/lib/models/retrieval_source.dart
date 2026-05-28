class RetrievalSourceOption {
  const RetrievalSourceOption({
    required this.id,
    required this.label,
  });

  final String id;
  final String label;

  factory RetrievalSourceOption.fromJson(Map<String, dynamic> json) {
    final id = json['id'] as String? ?? '';
    return RetrievalSourceOption(
      id: id,
      label: json['label'] as String? ?? id,
    );
  }
}
