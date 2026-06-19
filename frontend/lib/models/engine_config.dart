class EngineConfig {
  const EngineConfig({
    required this.detectionModel,
    required this.segmentationModel,
    this.device = 'cuda',
    this.dtype = 'float16',
  });

  final String detectionModel;
  final String? segmentationModel;
  final String device;
  final String dtype;

  Map<String, dynamic> toJson() => {
        'detection_model': detectionModel,
        'segmentation_model': segmentationModel,
        'device': device,
        'dtype': dtype,
      };

  EngineConfig copyWith({
    String? detectionModel,
    String? segmentationModel,
    String? device,
    String? dtype,
  }) {
    return EngineConfig(
      detectionModel: detectionModel ?? this.detectionModel,
      segmentationModel: segmentationModel ?? this.segmentationModel,
      device: device ?? this.device,
      dtype: dtype ?? this.dtype,
    );
  }
}
