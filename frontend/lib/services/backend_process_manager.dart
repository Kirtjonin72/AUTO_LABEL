import 'dart:async';
import 'dart:io';

import 'package:autolabel/core/constants.dart';
import 'package:autolabel/core/project_paths.dart';
import 'package:path/path.dart' as p;

class BackendProcessManager {
  Process? _process;
  String? _projectRoot;
  IOSink? _logSink;

  Future<bool> isHealthy() async {
    final client = HttpClient();
    try {
      final request = await client.getUrl(Uri.parse(AppConstants.healthUrl));
      final response = await request.close();
      return response.statusCode == 200;
    } catch (_) {
      return false;
    } finally {
      client.close(force: true);
    }
  }

  Future<void> start() async {
    if (_process != null && await isHealthy()) {
      return;
    }
    if (await isHealthy()) {
      return;
    }
    if (_process != null) {
      await stop();
    }

    _projectRoot = ProjectPaths.projectRoot();
    final python = ProjectPaths.pythonExecutable(_projectRoot!);
    final mainScript = ProjectPaths.backendMainScript(_projectRoot!);

    if (!File(python).existsSync()) {
      throw StateError(
        'Python venv not found at backend/.venv. Run backend/setup_env.ps1 first.',
      );
    }

    await _freeBackendPortIfNeeded();

    final logFile = File(ProjectPaths.backendLogFile(_projectRoot!));
    logFile.parent.createSync(recursive: true);
    _logSink = logFile.openWrite(mode: FileMode.append);
    _logSink!.writeln('\n--- AUTOLABEL backend start ${DateTime.now().toIso8601String()} ---');

    _process = await Process.start(
      python,
      [mainScript],
      workingDirectory: _projectRoot,
    );

    _process!.stdout.listen((data) {
      _logSink?.write(String.fromCharCodes(data));
    });
    _process!.stderr.listen((data) {
      _logSink?.write(String.fromCharCodes(data));
    });
    unawaited(
      _process!.exitCode.then((code) {
        _logSink?.writeln('\n--- AUTOLABEL backend exit code: $code ---');
        _process = null;
      }),
    );

    await _waitForHealth();
  }

  Future<void> stop() async {
    final process = _process;
    _process = null;
    if (process == null) {
      return;
    }

    if (Platform.isWindows) {
      await Process.run(
        'taskkill',
        ['/PID', '${process.pid}', '/T', '/F'],
        runInShell: true,
      );
    } else {
      process.kill(ProcessSignal.sigterm);
    }

    await _logSink?.flush();
    await _logSink?.close();
    _logSink = null;
  }

  Future<void> _freeBackendPortIfNeeded() async {
    if (!Platform.isWindows || await isHealthy()) {
      return;
    }

    await Process.run(
      'powershell',
      [
        '-NoProfile',
        '-Command',
        "Get-NetTCPConnection -LocalPort ${AppConstants.backendPort} "
        '-State Listen -ErrorAction SilentlyContinue | '
        'ForEach-Object { Stop-Process -Id \$_.OwningProcess -Force -ErrorAction SilentlyContinue }',
      ],
      runInShell: true,
    );
    await Future<void>.delayed(const Duration(milliseconds: 150));
  }

  Future<void> _waitForHealth({
    Duration timeout = const Duration(seconds: 45),
  }) async {
    final client = HttpClient();
    final deadline = DateTime.now().add(timeout);
    var delayMs = 50;

    while (DateTime.now().isBefore(deadline)) {
      try {
        final request = await client.getUrl(Uri.parse(AppConstants.healthUrl));
        final response = await request.close();
        if (response.statusCode == 200) {
          client.close(force: true);
          return;
        }
      } catch (_) {
        await Future<void>.delayed(Duration(milliseconds: delayMs));
        if (delayMs < 200) {
          delayMs += 25;
        }
      }
    }

    client.close(force: true);
    final logPath = _projectRoot == null
        ? 'backend/logs/backend.log'
        : p.basename(ProjectPaths.backendLogFile(_projectRoot!));
    throw TimeoutException(
      'Backend did not become healthy in time. Check $logPath for errors.',
    );
  }
}
