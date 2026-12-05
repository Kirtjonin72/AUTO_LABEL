import 'dart:convert';
import 'dart:io';

import 'package:autolabel/core/constants.dart';
import 'package:autolabel/core/project_paths.dart';
import 'package:path/path.dart' as p;

class AppUpdate {
  const AppUpdate({
    required this.version,
    required this.assetName,
    required this.downloadUrl,
    required this.sizeBytes,
  });

  final String version;
  final String assetName;
  final String downloadUrl;
  final int sizeBytes;
}

/// Compares `major.minor.patch`. A leading `v` is ignored.
int compareAppVersions(String left, String right) {
  final a = _versionParts(left);
  final b = _versionParts(right);
  for (var i = 0; i < 3; i++) {
    final diff = a[i].compareTo(b[i]);
    if (diff != 0) {
      return diff;
    }
  }
  return 0;
}

List<int> _versionParts(String raw) {
  final cleaned = raw.trim().toLowerCase().replaceFirst(RegExp(r'^v'), '');
  final core = cleaned.split('+').first.split('-').first;
  final bits = core.split('.');
  return List<int>.generate(
    3,
    (index) => index < bits.length ? int.tryParse(bits[index]) ?? 0 : 0,
  );
}

class AppUpdateService {
  static const _releaseApi =
      'https://api.github.com/repos/Kirtjonin72/AUTO_LABEL/releases/latest';

  String get currentVersion => AppConstants.appVersion;

  /// The Windows installer for this install. GPU and CPU builds stay separate.
  String installerAssetName() {
    final channel = _readVariantId();
    if (channel == 'cpu') {
      return 'AUTOLABEL-Setup-Windows-CPU.exe';
    }
    return 'AUTOLABEL-Setup-Windows-GPU.exe';
  }

  /// Null when this build is current or newer than the published release.
  Future<AppUpdate?> check() async {
    final release = await _latestRelease();
    final tag = (release['tag_name'] as String?)?.trim() ?? '';
    if (tag.isEmpty || compareAppVersions(tag, currentVersion) <= 0) {
      return null;
    }
    final assetName = installerAssetName();
    final assets = release['assets'];
    if (assets is! List) {
      throw StateError('The latest release has no installers.');
    }
    Map<String, dynamic>? asset;
    for (final item in assets) {
      if (item is Map && item['name'] == assetName) {
        asset = Map<String, dynamic>.from(item);
        break;
      }
    }
    if (asset == null) {
      throw StateError('The latest release has no $assetName.');
    }
    final url = asset['browser_download_url'] as String? ?? '';
    if (url.isEmpty) {
      throw StateError('The latest release has no download for $assetName.');
    }
    return AppUpdate(
      version: tag.replaceFirst(RegExp(r'^v'), ''),
      assetName: assetName,
      downloadUrl: url,
      sizeBytes: (asset['size'] as num?)?.toInt() ?? 0,
    );
  }

  /// Downloads the installer and starts it after this process exits.
  /// The runtime, models, and projects in AppData are left in place.
  Future<void> downloadAndInstall(
    AppUpdate update, {
    void Function(double progress)? onProgress,
  }) async {
    final dest = File(
      p.join(Directory.systemTemp.path, update.assetName),
    );
    await _download(update.downloadUrl, dest, update.sizeBytes, onProgress);
    await _launchInstallerAndExit(dest.path);
  }

  String? _readVariantId() {
    try {
      final file = File(p.join(ProjectPaths.projectRoot(), 'runtime_channel.json'));
      if (!file.existsSync()) {
        return null;
      }
      final json = jsonDecode(file.readAsStringSync());
      if (json is! Map) {
        return null;
      }
      return (json['variant_id'] as String?)?.trim();
    } catch (_) {
      return null;
    }
  }

  Future<Map<String, dynamic>> _latestRelease() async {
    final client = HttpClient();
    try {
      final request = await client.getUrl(Uri.parse(_releaseApi));
      request.headers.set(HttpHeaders.userAgentHeader, 'AUTOLABEL/${AppConstants.appVersion}');
      request.headers.set(HttpHeaders.acceptHeader, 'application/vnd.github+json');
      final response = await request.close();
      final body = await response.transform(utf8.decoder).join();
      if (response.statusCode == HttpStatus.notFound) {
        throw StateError(
          'Updates are unavailable. The GitHub release has to be public.',
        );
      }
      if (response.statusCode != HttpStatus.ok) {
        throw StateError('Could not check for updates (${response.statusCode}).');
      }
      final json = jsonDecode(body);
      if (json is! Map) {
        throw StateError('Could not read the update information.');
      }
      return Map<String, dynamic>.from(json);
    } finally {
      client.close(force: true);
    }
  }

  Future<void> _download(
    String url,
    File dest,
    int sizeBytes,
    void Function(double progress)? onProgress,
  ) async {
    final client = HttpClient();
    try {
      var current = Uri.parse(url);
      HttpClientResponse? response;
      for (var hop = 0; hop < 8; hop++) {
        final request = await client.getUrl(current);
        request.headers.set(HttpHeaders.userAgentHeader, 'AUTOLABEL/${AppConstants.appVersion}');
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
            throw StateError('Download redirect was missing a location.');
          }
          current = current.resolve(location);
          continue;
        }
        if (code != HttpStatus.ok) {
          throw StateError('Could not download the update ($code).');
        }
        break;
      }
      if (response == null || response.statusCode != HttpStatus.ok) {
        throw StateError('Could not download the update.');
      }
      if (dest.existsSync()) {
        dest.deleteSync();
      }
      final total = sizeBytes > 0 ? sizeBytes : response.contentLength;
      var received = 0;
      final sink = dest.openWrite();
      await for (final chunk in response) {
        sink.add(chunk);
        received += chunk.length;
        if (total > 0) {
          onProgress?.call(received / total);
        }
      }
      await sink.flush();
      await sink.close();
    } finally {
      client.close(force: true);
    }
  }

  Future<void> _launchInstallerAndExit(String installerPath) async {
    final script = File(
      p.join(Directory.systemTemp.path, 'autolabel-update.cmd'),
    );
    final escaped = installerPath.replaceAll('"', '""');
    await script.writeAsString(
      '@echo off\r\n'
      'ping -n 3 127.0.0.1 >nul\r\n'
      'start "" "$escaped" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART\r\n',
    );
    await Process.start(
      'cmd',
      ['/c', script.path],
      mode: ProcessStartMode.detached,
    );
    exit(0);
  }
}
