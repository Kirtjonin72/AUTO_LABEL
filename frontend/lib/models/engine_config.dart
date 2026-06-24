class EngineConfig {
  const EngineConfig({
    required this.detectionModel,
    required this.segmentationModel,
    this.device = 'cuda',
    this.dtype = 'float16',
    this.inferenceMaxSide = 0,
  });

  final String detectionModel;
  final String? segmentationModel;
  final String device;
  final String dtype;
  final int inferenceMaxSide;

  Map<String, dynamic> toJson() => {
        'detection_model': detectionModel,
        'segmentation_model': segmentationModel,
        'device': device,
        'dtype': dtype,
        'inference_max_side': inferenceMaxSide,
      };

  EngineConfig copyWith({
    String? detectionModel,
    String? segmentationModel,
    String? device,
    String? dtype,
    int? inferenceMaxSide,
  }) {
    return EngineConfig(
      detectionModel: detectionModel ?? this.detectionModel,
      segmentationModel: segmentationModel ?? this.segmentationModel,
      device: device ?? this.device,
      dtype: dtype ?? this.dtype,
      inferenceMaxSide: inferenceMaxSide ?? this.inferenceMaxSide,
    );
  }
}
