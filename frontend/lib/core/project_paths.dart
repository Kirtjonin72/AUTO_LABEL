import 'dart:io';

import 'package:path/path.dart' as p;

class ProjectPaths {
  ProjectPaths._();

  static String projectRoot() {
    for (final start in _startDirectories()) {
      var dir = start;
      for (var i = 0; i < 8; i++) {
        if (_isProjectRoot(dir.path)) {
          return dir.path;
        }
        final parent = dir.parent;
        if (parent.path == dir.path) {
          break;
        }
        dir = parent;
      }
    }
    throw StateError('Could not locate AUTOLABEL project root');
  }

  static List<Directory> _startDirectories() {
    final starts = <Directory>[Directory.current];
    try {
      starts.add(Directory(p.dirname(Platform.resolvedExecutable)));
    } catch (_) {}
    return starts;
  }

  static bool _isProjectRoot(String path) {
    return File(p.join(path, 'backend', 'main.py')).existsSync() &&
        File(p.join(path, 'instructions.md')).existsSync();
  }

  static String backendMainScript(String root) {
    return p.join(root, 'backend', 'main.py');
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
    return p.join(root, 'backend', 'logs', 'backend.log');
  }
}
