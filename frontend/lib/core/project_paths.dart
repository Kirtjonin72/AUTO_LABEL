import 'dart:convert';
import 'dart:io';

import 'package:path/path.dart' as p;

class ProjectPaths {
  ProjectPaths._();

  static const bundledBackendDirName = 'autolabel_backend';
  static const bundledBackendExeName = 'autolabel_backend';

  static String projectRoot() {
    final macRelease = _macOSReleaseRoot();
    if (macRelease != null) {
      return macRelease;
    }
    final starts = _startDirectories();
    // A build inside a source checkout (e.g. build\windows\...\Release) must
    // use the checkout's backend\.venv, not look for a packaged runtime.
    for (final matches in <bool Function(String)>[_isDevRoot, _isReleaseRoot]) {
      for (final start in starts) {
        final found = _findAncestor(start, matches);
        if (found != null) {
          return found;
        }
      }
    }
    throw StateError('Could not locate AUTOLABEL install root');
  }

  static String? _findAncestor(Directory start, bool Function(String) matches) {
    var dir = start;
    for (var i = 0; i < 10; i++) {
      if (matches(dir.path)) {
        return dir.path;
      }
      final parent = dir.parent;
      if (parent.path == dir.path) {
        break;
      }
      dir = parent;
    }
    return null;
  }

  static List<Directory> _startDirectories() {
    final starts = <Directory>[Directory.current];
    try {
      starts.add(Directory(p.dirname(Platform.resolvedExecutable)));
    } catch (_) {}
    final macResources = _macOSResourcesDir();
    if (macResources != null) {
      starts.add(Directory(macResources));
    }
    return starts;
  }

  static String? _macOSReleaseRoot() {
    final resources = _macOSResourcesDir();
    if (resources == null) {
      return null;
    }
    return _isReleaseRoot(resources) ? resources : null;
  }

  static String? _macOSResourcesDir() {
    try {
      final exe = Platform.resolvedExecutable;
      if (!exe.contains('.app/') && !exe.contains('.app\\')) {
        return null;
      }
      final macOsDir = p.dirname(exe);
      if (p.basename(macOsDir) != 'MacOS') {
        return null;
      }
      return p.join(p.dirname(macOsDir), 'Resources');
    } catch (_) {
      return null;
    }
  }

  static bool _isDevRoot(String path) {
    return File(p.join(path, 'backend', 'main.py')).existsSync() &&
        File(p.join(path, 'instructions.md')).existsSync();
  }

  static bool _isReleaseRoot(String path) {
    if (_isDevRoot(path)) {
      return false;
    }
    if (Platform.isWindows) {
      return File(p.join(path, 'autolabel.exe')).existsSync();
    }
    if (Platform.isMacOS) {
      return bundledBackendExecutable(path) != null ||
          File(p.join(path, 'autolabel')).existsSync();
    }
    return bundledBackendExecutable(path) != null;
  }

  /// Generic download folder. It does not use the open project's directory.
  static String defaultDatasetDirectory() {
    final home = Platform.isWindows
        ? Platform.environment['USERPROFILE']
        : Platform.environment['HOME'];
    if (home == null || home.isEmpty) {
      return p.join(Directory.current.path, 'AUTOLABEL');
    }
    return p.join(home, 'Documents', 'AUTOLABEL');
  }

  static String appSupportRoot() {
    if (Platform.isWindows) {
      final appData = Platform.environment['LOCALAPPDATA'];
      if (appData != null && appData.isNotEmpty) {
        return p.join(appData, 'AUTOLABEL');
      }
    } else if (Platform.isMacOS) {
      final home = Platform.environment['HOME'];
      if (home != null && home.isNotEmpty) {
        return p.join(
          home,
          'Library',
          'Application Support',
          'AUTOLABEL',
        );
      }
    }
    return p.join(Directory.current.path, 'AUTOLABEL');
  }

  static String runtimeRoot() => p.join(appSupportRoot(), 'runtime');

  static String runtimeDownloadsDir() =>
      p.join(appSupportRoot(), 'runtime', 'downloads');

  static String installedRuntimeFile() =>
      p.join(runtimeRoot(), 'installed.json');

  static Directory runtimeVariantRoot(String variantFolder) =>
      Directory(p.join(runtimeRoot(), variantFolder));

  static String? runtimeBackendExecutable({String? variantFolder}) {
    final folder = variantFolder ?? _installedVariantFolder();
    if (folder == null || folder.isEmpty) {
      return null;
    }
    if (Platform.isWindows) {
      final exe = p.join(
        runtimeRoot(),
        folder,
        bundledBackendDirName,
        '$bundledBackendExeName.exe',
      );
      return File(exe).existsSync() ? exe : null;
    }
    if (Platform.isMacOS) {
      final exe = p.join(
        runtimeRoot(),
        folder,
        bundledBackendDirName,
        bundledBackendExeName,
      );
      return File(exe).existsSync() ? exe : null;
    }
    final linuxExe = p.join(
      runtimeRoot(),
      folder,
      bundledBackendDirName,
      bundledBackendExeName,
    );
    return File(linuxExe).existsSync() ? linuxExe : null;
  }

  static String? _installedVariantFolder() {
    final file = File(installedRuntimeFile());
    if (!file.existsSync()) {
      return null;
    }
    try {
      final json = jsonDecode(file.readAsStringSync()) as Map<String, dynamic>;
      return json['folder'] as String?;
    } catch (_) {
      return null;
    }
  }

  static String? bundledBackendExecutable(String root) {
    final runtimeExe = runtimeBackendExecutable();
    if (runtimeExe != null) {
      return runtimeExe;
    }
    if (Platform.isWindows) {
      final exe = p.join(
        root,
        bundledBackendDirName,
        '$bundledBackendExeName.exe',
      );
      return File(exe).existsSync() ? exe : null;
    }
    if (Platform.isMacOS) {
      final exe = p.join(root, bundledBackendDirName, bundledBackendExeName);
      return File(exe).existsSync() ? exe : null;
    }
    final linuxExe = p.join(root, bundledBackendDirName, bundledBackendExeName);
    return File(linuxExe).existsSync() ? linuxExe : null;
  }

  static bool isReleaseInstall(String root) {
    return !_isDevRoot(root) && _isReleaseRoot(root);
  }

  static bool isThinReleaseInstall(String root) {
    if (!isReleaseInstall(root)) {
      return false;
    }
    final embedded = p.join(
      root,
      bundledBackendDirName,
      Platform.isWindows ? '$bundledBackendExeName.exe' : bundledBackendExeName,
    );
    return !File(embedded).existsSync();
  }

  static String pythonExecutable(String root) {
    if (Platform.isWindows) {
      final python = p.join(root, 'backend', '.venv', 'Scripts', 'python.exe');
      if (File(python).existsSync()) {
        return python;
      }
      return p.join(root, 'backend', '.venv', 'Scripts', 'pythonw.exe');
    }
    return p.join(root, 'backend', '.venv', 'bin', 'python');
  }

  static String backendLogFile(String root) {
    if (isReleaseInstall(root)) {
      return p.join(appSupportRoot(), 'logs', 'backend.log');
    }
    return p.join(root, 'backend', 'logs', 'backend.log');
  }

  static String userFacingLogHint(String root) {
    if (isReleaseInstall(root)) {
      return p.join(appSupportRoot(), 'logs', 'backend.log');
    }
    return p.join(root, 'backend', 'logs', 'backend.log');
  }
}
