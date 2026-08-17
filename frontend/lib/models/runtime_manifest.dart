class RuntimePackageInfo {
  const RuntimePackageInfo({
    required this.id,
    required this.folder,
    required this.label,
    required this.minDriverVersion,
    required this.filename,
    required this.url,
    required this.sha256,
    required this.executableSha256,
    required this.sizeBytes,
    this.partFilenames = const [],
  });

  final String id;
  final String folder;
  final String label;
  final int minDriverVersion;
  final String filename;
  final String url;
  final String sha256;
  final String executableSha256;
  final int sizeBytes;
  final List<String> partFilenames;

  bool get hasParts => partFilenames.isNotEmpty;

  factory RuntimePackageInfo.fromJson(Map<String, dynamic> json) {
    final rawParts = json['part_filenames'];
    final parts = rawParts is List
        ? rawParts.map((e) => e.toString()).toList()
        : <String>[];
    return RuntimePackageInfo(
      id: json['id'] as String? ?? '',
      folder: json['folder'] as String? ?? '',
      label: json['label'] as String? ?? '',
      minDriverVersion: (json['min_driver_version'] as num?)?.toInt() ?? 0,
      filename: json['filename'] as String? ?? '',
      url: json['url'] as String? ?? '',
      sha256: (json['sha256'] as String? ?? '').toLowerCase(),
      executableSha256:
          (json['executable_sha256'] as String? ?? '').toLowerCase(),
      sizeBytes: (json['size_bytes'] as num?)?.toInt() ?? 0,
      partFilenames: parts,
    );
  }
}

class RuntimeManifest {
  const RuntimeManifest({
    required this.version,
    required this.runtimes,
  });

  final String version;
  final Map<String, RuntimePackageInfo> runtimes;

  RuntimePackageInfo? packageFor(String id) => runtimes[id];

  factory RuntimeManifest.fromJson(Map<String, dynamic> json) {
    final raw = json['runtimes'] as Map<String, dynamic>? ?? {};
    final runtimes = <String, RuntimePackageInfo>{};
    for (final entry in raw.entries) {
      runtimes[entry.key] = RuntimePackageInfo.fromJson(
        Map<String, dynamic>.from(entry.value as Map),
      );
    }
    return RuntimeManifest(
      version: json['version'] as String? ?? '0.0.0',
      runtimes: runtimes,
    );
  }
}

class InstalledRuntimeInfo {
  const InstalledRuntimeInfo({
    required this.variantId,
    required this.folder,
    required this.version,
    required this.sha256,
    required this.executableSha256,
    required this.device,
  });

  final String variantId;
  final String folder;
  final String version;
  final String sha256;
  final String executableSha256;
  final String device;

  factory InstalledRuntimeInfo.fromJson(Map<String, dynamic> json) {
    return InstalledRuntimeInfo(
      variantId: json['variant_id'] as String? ?? '',
      folder: json['folder'] as String? ?? '',
      version: json['version'] as String? ?? '',
      sha256: (json['sha256'] as String? ?? '').toLowerCase(),
      executableSha256:
          (json['executable_sha256'] as String? ?? '').toLowerCase(),
      device: json['device'] as String? ?? 'cpu',
    );
  }

  Map<String, dynamic> toJson() => {
        'variant_id': variantId,
        'folder': folder,
        'version': version,
        'sha256': sha256,
        'executable_sha256': executableSha256,
        'device': device,
      };
}

class GpuDetectionResult {
  const GpuDetectionResult({
    required this.hasNvidiaGpu,
    required this.driverVersion,
    this.gpuName,
  });

  final bool hasNvidiaGpu;
  final int driverVersion;
  final String? gpuName;

  bool meetsMinimum(int minDriverVersion) {
    return hasNvidiaGpu && driverVersion >= minDriverVersion;
  }
}
