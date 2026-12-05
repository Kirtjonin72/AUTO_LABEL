import 'dart:convert';
import 'dart:io';

import 'package:autolabel/core/project_paths.dart';
import 'package:autolabel/models/runtime_manifest.dart';
import 'package:autolabel/services/gpu_detection_service.dart';
import 'package:crypto/crypto.dart';
import 'package:flutter/services.dart' show rootBundle;
import 'package:path/path.dart' as p;

typedef RuntimeProgressCallback = void Function({
  required String message,
  double? progress,
});

class RuntimeBootstrapService {
  RuntimeBootstrapService({
    GpuDetectionService? gpuDetection,
  }) : _gpuDetection = gpuDetection ?? GpuDetectionService();

  final GpuDetectionService _gpuDetection;

  Future<RuntimeManifest> loadManifest() async {
    final raw = await rootBundle.loadString('assets/runtime_manifest.json');
    return RuntimeManifest.fromJson(
      jsonDecode(raw) as Map<String, dynamic>,
    );
  }

  InstalledRuntimeInfo? readInstalled() {
    final file = File(ProjectPaths.installedRuntimeFile());
    if (!file.existsSync()) {
      return null;
    }
    try {
      final json = jsonDecode(file.readAsStringSync()) as Map<String, dynamic>;
      return InstalledRuntimeInfo.fromJson(json);
    } catch (_) {
      return null;
    }
  }

  Future<bool> isRuntimeReady(RuntimeManifest manifest) async {
    try {
      await requireValidInstalledRuntime(manifest);
      return true;
    } catch (_) {
      return false;
    }
  }

  Future<String> requireValidInstalledRuntime(
    RuntimeManifest manifest, {
    InstalledRuntimeInfo? installed,
    String? runtimeRoot,
  }) async {
    final metadata = installed ?? readInstalled();
    if (metadata == null) {
      throw StateError('Runtime installation metadata is missing or invalid.');
    }
    if (manifest.version.isEmpty || metadata.version != manifest.version) {
      throw StateError(
          'Runtime installation version does not match this release.');
    }

    final pinned = readPinnedVariantId();
    if (pinned != null && pinned != metadata.variantId) {
      throw StateError(
        'Installed runtime does not match this installer ($pinned).',
      );
    }

    final package = manifest.packageFor(metadata.variantId);
    if (package == null ||
        package.id != metadata.variantId ||
        package.folder != metadata.folder) {
      throw StateError(
          'Runtime installation variant does not match the manifest.');
    }
    _requireSha256(package.sha256, 'package');
    _requireSha256(package.executableSha256, 'backend executable');
    if (metadata.sha256 != package.sha256 ||
        metadata.executableSha256 != package.executableSha256) {
      throw StateError(
          'Runtime installation hashes do not match the manifest.');
    }
    if (!_isSafeFolderName(metadata.folder)) {
      throw StateError('Runtime installation folder is unsafe.');
    }

    final root = Directory(runtimeRoot ?? ProjectPaths.runtimeRoot());
    if (!root.existsSync()) {
      throw StateError('Runtime installation folder does not exist.');
    }
    final canonicalRoot = await root.resolveSymbolicLinks();
    final variant = Directory(p.join(canonicalRoot, metadata.folder));
    if (!variant.existsSync()) {
      throw StateError('Runtime installation variant folder does not exist.');
    }
    final canonicalVariant = await variant.resolveSymbolicLinks();
    if (!_isContained(canonicalRoot, canonicalVariant)) {
      throw StateError('Runtime installation folder escapes the runtime root.');
    }

    final executable = File(
      p.join(
        canonicalVariant,
        ProjectPaths.bundledBackendDirName,
        Platform.isWindows
            ? '${ProjectPaths.bundledBackendExeName}.exe'
            : ProjectPaths.bundledBackendExeName,
      ),
    );
    if (!executable.existsSync()) {
      throw StateError('Runtime backend executable is missing.');
    }
    final canonicalExecutable = await executable.resolveSymbolicLinks();
    if (!_isContained(canonicalRoot, canonicalExecutable)) {
      throw StateError('Runtime backend executable escapes the runtime root.');
    }

    final digest =
        await sha256.bind(File(canonicalExecutable).openRead()).first;
    if (digest.toString() != package.executableSha256) {
      throw StateError('Runtime backend executable checksum mismatch.');
    }
    return canonicalExecutable;
  }

  Future<InstalledRuntimeInfo> ensureRuntime({
    RuntimeProgressCallback? onProgress,
  }) async {
    final installRoot = ProjectPaths.projectRoot();
    if (!ProjectPaths.isReleaseInstall(installRoot)) {
      throw StateError('Runtime bootstrap applies to release installs only.');
    }

    final manifest = await loadManifest();
    if (await isRuntimeReady(manifest)) {
      return readInstalled()!;
    }

    final selected = await selectRuntimePackage(manifest);
    final statusMessage = selected.id == 'cuda-cu126'
        ? 'Setting up AUTOLABEL for your graphics card...'
        : 'Setting up AUTOLABEL...';

    _requireSha256(selected.sha256, 'package');
    _requireSha256(selected.executableSha256, 'backend executable');
    if (!_isSafeFolderName(selected.folder)) {
      throw StateError('Runtime manifest contains an unsafe folder name.');
    }
    onProgress?.call(message: statusMessage, progress: 0);

    final zipPath = await _resolveZipPath(selected, onProgress: onProgress);
    await _verifySha256(zipPath, selected.sha256);

    final destRoot = ProjectPaths.runtimeVariantRoot(selected.folder);
    if (destRoot.existsSync()) {
      destRoot.deleteSync(recursive: true);
    }
    destRoot.createSync(recursive: true);

    onProgress?.call(
      message: 'Almost ready...',
      progress: 0.95,
    );
    await _extractZip(zipPath, destRoot.path);

    final exe = ProjectPaths.runtimeBackendExecutable(
      variantFolder: selected.folder,
    );
    if (exe == null) {
      throw StateError(
        'Runtime extraction failed: backend executable not found.',
      );
    }
    await _verifyFileSha256(
      exe,
      selected.executableSha256,
      'Runtime backend executable',
    );

    final installed = InstalledRuntimeInfo(
      variantId: selected.id,
      folder: selected.folder,
      version: manifest.version,
      sha256: selected.sha256,
      executableSha256: selected.executableSha256,
      device: selected.id == 'cuda-cu126' ? 'cuda' : 'cpu',
    );

    final installedFile = File(ProjectPaths.installedRuntimeFile());
    installedFile.parent.createSync(recursive: true);
    installedFile.writeAsStringSync(
      const JsonEncoder.withIndent('  ').convert(installed.toJson()),
    );

    onProgress?.call(message: 'Ready.', progress: 1);
    return installed;
  }

  /// Installer builds pin `runtime_channel.json` to `cuda-cu126` or `cpu`.
  /// A missing file keeps automatic NVIDIA detection.
  Future<RuntimePackageInfo> selectRuntimePackage(
    RuntimeManifest manifest, {
    String? pinnedVariantId,
  }) async {
    final cudaPackage = manifest.packageFor('cuda-cu126');
    final cpuPackage = manifest.packageFor('cpu');
    if (cudaPackage == null || cpuPackage == null) {
      throw StateError('Runtime manifest is missing cuda or cpu packages.');
    }

    final pinned = pinnedVariantId ?? readPinnedVariantId();
    if (pinned != null) {
      final package = manifest.packageFor(pinned);
      if (package == null) {
        throw StateError(
          'This installer requires runtime "$pinned", which is not in the manifest.',
        );
      }
      return package;
    }

    final gpu = await _gpuDetection.detect();
    if (gpu.meetsMinimum(cudaPackage.minDriverVersion)) {
      return cudaPackage;
    }
    return cpuPackage;
  }

  String? readPinnedVariantId() {
    try {
      final file = File(
        p.join(ProjectPaths.projectRoot(), 'runtime_channel.json'),
      );
      if (!file.existsSync()) {
        return null;
      }
      final json = jsonDecode(file.readAsStringSync());
      if (json is! Map) {
        return null;
      }
      final id = (json['variant_id'] as String?)?.trim();
      if (id == null || id.isEmpty) {
        return null;
      }
      return id;
    } catch (_) {
      return null;
    }
  }

  static const _setupMessage = 'Setting up AUTOLABEL...';

  Future<String> _resolveZipPath(
    RuntimePackageInfo package, {
    RuntimeProgressCallback? onProgress,
  }) async {
    final local = _findLocalZip(package);
    if (local != null && await _matchesSha256(local, package.sha256)) {
      onProgress?.call(
        message: _setupMessage,
        progress: 0.1,
      );
      return local;
    }

    if (package.hasParts) {
      return _downloadAndMergeParts(package, onProgress: onProgress);
    }

    if (package.url.isEmpty) {
      throw StateError(
        'Runtime package URL is not configured and no local zip was found.\n'
        'Set AUTOLABEL_RUNTIME_DIR to a folder containing ${package.filename}, '
        'or publish runtime zips and rebuild the manifest with AUTOLABEL_RUNTIME_BASE_URL.',
      );
    }

    return _downloadZip(package, onProgress: onProgress);
  }

  Future<String> _downloadZip(
    RuntimePackageInfo package, {
    RuntimeProgressCallback? onProgress,
  }) async {
    final cacheDir = Directory(ProjectPaths.runtimeDownloadsDir());
    cacheDir.createSync(recursive: true);
    final dest = File(p.join(cacheDir.path, package.filename));
    return _downloadUrl(
      package.url,
      dest: dest,
      onProgress: onProgress,
      totalBytes: package.sizeBytes,
      progressSpan: 0.9,
    );
  }

  String? _findLocalZip(RuntimePackageInfo package) {
    if (package.hasParts) {
      final envDir = Platform.environment['AUTOLABEL_RUNTIME_DIR'];
      final searchDirs = <String>[
        if (envDir != null && envDir.isNotEmpty) envDir,
        p.join(ProjectPaths.projectRoot(), '..', 'release', 'runtimes'),
      ];
      for (final dir in searchDirs) {
        final allPresent = package.partFilenames.every(
          (name) => File(p.join(dir, name)).existsSync(),
        );
        if (!allPresent) {
          continue;
        }
        return _mergePartsSync(
          package.partFilenames.map((name) => p.join(dir, name)).toList(),
          p.join(ProjectPaths.runtimeDownloadsDir(), package.filename),
        );
      }
      return null;
    }

    final filename = package.filename;
    final envDir = Platform.environment['AUTOLABEL_RUNTIME_DIR'];
    if (envDir != null && envDir.isNotEmpty) {
      final candidate = File(p.join(envDir, filename));
      if (candidate.existsSync()) {
        return candidate.path;
      }
    }

    final repoRuntime = File(
      p.join(ProjectPaths.projectRoot(), '..', 'release', 'runtimes', filename),
    );
    if (repoRuntime.existsSync()) {
      return repoRuntime.path;
    }

    final cacheDir = Directory(ProjectPaths.runtimeDownloadsDir());
    final cached = File(p.join(cacheDir.path, filename));
    if (cached.existsSync()) {
      return cached.path;
    }

    return null;
  }

  Future<String> _downloadAndMergeParts(
    RuntimePackageInfo package, {
    RuntimeProgressCallback? onProgress,
  }) async {
    final cacheDir = Directory(ProjectPaths.runtimeDownloadsDir());
    cacheDir.createSync(recursive: true);
    final partPaths = <String>[];
    final totalParts = package.partFilenames.length;

    for (var i = 0; i < totalParts; i++) {
      final name = package.partFilenames[i];
      if (package.url.isEmpty) {
        throw StateError(
            'Missing download URL for runtime package ${package.filename}');
      }
      final base = package.url.substring(0, package.url.lastIndexOf('/'));
      final resolvedUrl = '$base/$name';

      final partFile = File(p.join(cacheDir.path, name));
      if (partFile.existsSync()) {
        partFile.deleteSync();
      }

      final partSpan = 0.85 / totalParts;
      final partOffset = i * partSpan;

      await _downloadUrl(
        resolvedUrl,
        dest: partFile,
        onProgress: onProgress,
        progressOffset: partOffset,
        progressSpan: partSpan,
      );
      partPaths.add(partFile.path);
    }

    onProgress?.call(message: 'Almost ready...', progress: 0.9);
    return _mergePartsSync(
      partPaths,
      p.join(cacheDir.path, package.filename),
    );
  }

  String _mergePartsSync(List<String> partPaths, String outputPath) {
    final output = File(outputPath);
    if (output.existsSync()) {
      output.deleteSync();
    }
    final raf = output.openSync(mode: FileMode.write);
    try {
      for (final partPath in partPaths) {
        raf.writeFromSync(File(partPath).readAsBytesSync());
      }
    } finally {
      raf.closeSync();
    }
    return output.path;
  }

  Future<String> _downloadUrl(
    String url, {
    required File dest,
    RuntimeProgressCallback? onProgress,
    int? totalBytes,
    double progressOffset = 0,
    double progressSpan = 0.9,
  }) async {
    final client = HttpClient();
    try {
      var currentUrl = Uri.parse(url);
      HttpClientResponse? response;

      for (var hop = 0; hop < 8; hop++) {
        final request = await client.getUrl(currentUrl);
        request.headers.set('User-Agent', 'AUTOLABEL/0.1.0');
        response = await request.close();
        final code = response.statusCode;
        if (code == HttpStatus.movedPermanently ||
            code == HttpStatus.found ||
            code == HttpStatus.seeOther ||
            code == HttpStatus.temporaryRedirect ||
            code == HttpStatus.permanentRedirect) {
          final location = response.headers.value(HttpHeaders.locationHeader);
          await response.drain<void>();
          if (location == null || location.isEmpty) {
            throw HttpException(
                'Redirect without Location header for $currentUrl');
          }
          currentUrl = currentUrl.resolve(location);
          continue;
        }
        if (code != HttpStatus.ok) {
          throw HttpException(
            code == HttpStatus.notFound
                ? 'Download failed (404). Check the release tag and file name in '
                    'runtime_manifest.json ($currentUrl)'
                : 'Download failed ($code) for $currentUrl',
          );
        }
        break;
      }

      if (response == null || response.statusCode != HttpStatus.ok) {
        throw HttpException('Download failed for $url');
      }

      if (dest.existsSync()) {
        dest.deleteSync();
      }
      final total = (totalBytes != null && totalBytes > 0)
          ? totalBytes
          : response.contentLength;
      var received = 0;
      final sink = dest.openWrite();

      await for (final chunk in response) {
        sink.add(chunk);
        received += chunk.length;
        if (total > 0) {
          final fraction = received / total;
          onProgress?.call(
            message: _setupMessage,
            progress: progressOffset + fraction * progressSpan,
          );
        }
      }

      await sink.flush();
      await sink.close();
      return dest.path;
    } finally {
      client.close(force: true);
    }
  }

  Future<bool> _matchesSha256(String path, String expectedSha256) async {
    if (!RegExp(r'^[0-9a-f]{64}$').hasMatch(expectedSha256)) {
      return false;
    }
    final digest = (await sha256.bind(File(path).openRead()).first).toString();
    return digest == expectedSha256;
  }

  Future<void> _verifySha256(String zipPath, String expectedSha256) async {
    _requireSha256(expectedSha256, 'package');
    await _verifyFileSha256(zipPath, expectedSha256, 'Runtime package');
  }

  Future<void> _verifyFileSha256(
    String path,
    String expectedSha256,
    String label,
  ) async {
    final digest = (await sha256.bind(File(path).openRead()).first).toString();
    if (digest != expectedSha256) {
      throw StateError(
        '$label checksum mismatch.\nExpected: $expectedSha256\nGot: $digest',
      );
    }
  }

  static bool _isSafeFolderName(String folder) {
    return folder.isNotEmpty &&
        !p.isAbsolute(folder) &&
        p.basename(folder) == folder &&
        folder != '.' &&
        folder != '..';
  }

  static bool _isContained(String root, String candidate) {
    final normalizedRoot = p.normalize(p.absolute(root));
    final normalizedCandidate = p.normalize(p.absolute(candidate));
    return normalizedCandidate == normalizedRoot ||
        p.isWithin(normalizedRoot, normalizedCandidate);
  }

  static void _requireSha256(String value, String label) {
    if (!RegExp(r'^[0-9a-f]{64}$').hasMatch(value)) {
      throw StateError(
        'Runtime manifest has no valid SHA-256 for the $label. '
        'Rebuild or reinstall this release.',
      );
    }
  }

  Future<void> _extractZip(String zipPath, String destination) async {
    if (Platform.isWindows) {
      final result = await Process.run(
        'powershell',
        [
          '-NoProfile',
          '-Command',
          "Expand-Archive -LiteralPath '${zipPath.replaceAll("'", "''")}' "
              "-DestinationPath '${destination.replaceAll("'", "''")}' -Force",
        ],
        runInShell: true,
      );
      if (result.exitCode != 0) {
        throw StateError(
          'Failed to extract runtime zip: ${result.stderr}',
        );
      }
      return;
    }

    final result = await Process.run(
      'unzip',
      ['-o', zipPath, '-d', destination],
    );
    if (result.exitCode != 0) {
      throw StateError('Failed to extract runtime zip: ${result.stderr}');
    }
  }
}
