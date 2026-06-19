import 'dart:io';

import 'package:autolabel/models/runtime_manifest.dart';

class GpuDetectionService {
  Future<GpuDetectionResult> detect() async {
    if (!Platform.isWindows) {
      return const GpuDetectionResult(
        hasNvidiaGpu: false,
        driverVersion: 0,
      );
    }

    try {
      final result = await Process.run(
        'nvidia-smi',
        [
          '--query-gpu=name,driver_version',
          '--format=csv,noheader,nounits',
        ],
        runInShell: true,
      );
      if (result.exitCode != 0) {
        return const GpuDetectionResult(
          hasNvidiaGpu: false,
          driverVersion: 0,
        );
      }

      final line = (result.stdout as String).trim().split('\n').first.trim();
      if (line.isEmpty) {
        return const GpuDetectionResult(
          hasNvidiaGpu: false,
          driverVersion: 0,
        );
      }

      final parts = line.split(',');
      if (parts.length < 2) {
        return GpuDetectionResult(
          hasNvidiaGpu: true,
          driverVersion: _parseDriverVersion(parts.last),
          gpuName: parts.first.trim(),
        );
      }

      return GpuDetectionResult(
        hasNvidiaGpu: true,
        driverVersion: _parseDriverVersion(parts.last.trim()),
        gpuName: parts.first.trim(),
      );
    } catch (_) {
      return const GpuDetectionResult(
        hasNvidiaGpu: false,
        driverVersion: 0,
      );
    }
  }

  int _parseDriverVersion(String raw) {
    final cleaned = raw.replaceAll(RegExp(r'[^0-9.]'), '');
    final major = cleaned.split('.').first;
    return int.tryParse(major) ?? 0;
  }
}
