import 'dart:async';
import 'dart:io';

import 'package:autolabel/core/constants.dart';
import 'package:autolabel/core/project_paths.dart';
import 'package:path/path.dart' as p;

class BackendProcessManager {
  Process? _process;
  String? _projectRoot;
  IOSink? _logSink;
  bool _managedBackend = false;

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
    final release = ProjectPaths.isReleaseInstall(_projectRoot!);
    final bundledBackend = ProjectPaths.bundledBackendExecutable(_projectRoot!);

    if (release) {
      if (bundledBackend == null) {
        throw StateError(
          'Setup is not complete. Restart AUTOLABEL to try again.',
        );
      }
    } else {
      final python = ProjectPaths.pythonExecutable(_projectRoot!);
      if (!File(python).existsSync()) {
        throw StateError(
          'Python venv not found at backend/.venv. Run backend/setup_env.ps1 first.',
        );
      }
    }

    await _freeBackendPortIfNeeded();

    final logFile = File(ProjectPaths.backendLogFile(_projectRoot!));
    logFile.parent.createSync(recursive: true);
    _logSink = logFile.openWrite(mode: FileMode.append);
    _logSink!.writeln(
      '\n--- AUTOLABEL backend start ${DateTime.now().toIso8601String()} ---',
    );

    final env = Map<String, String>.from(Platform.environment);
    env['AUTOLABEL_INSTALL_ROOT'] = _projectRoot!;
    env['PYTHONPATH'] = _projectRoot!;

    if (release && bundledBackend != null) {
      _process = await Process.start(
        bundledBackend,
        const [],
        workingDirectory: p.dirname(bundledBackend),
        environment: env,
        mode: ProcessStartMode.normal,
      );
    } else {
      final python = ProjectPaths.pythonExecutable(_projectRoot!);
      _process = await Process.start(
        python,
        const ['-m', 'backend.main'],
        workingDirectory: _projectRoot,
        environment: env,
      );
    }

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
        _managedBackend = false;
      }),
    );

    _managedBackend = true;
    final timeout = release ? const Duration(seconds: 180) : const Duration(seconds: 90);
    await _waitForHealth(timeout: timeout);
  }

  Future<void> stop({bool force = false}) async {
    final process = _process;
    final managed = _managedBackend;
    _process = null;
    _managedBackend = false;

    if (process != null) {
      if (Platform.isWindows) {
        await Process.run(
          'taskkill',
          ['/PID', '${process.pid}', '/T', '/F'],
          runInShell: true,
        );
      } else {
        process.kill(ProcessSignal.sigterm);
      }
    }

    if (managed || force) {
      await _killBackendPortListener();
      if (Platform.isWindows) {
        await Process.run(
          'taskkill',
          ['/IM', 'autolabel_backend.exe', '/F', '/T'],
          runInShell: true,
        );
      }
    }

    await _logSink?.flush();
    await _logSink?.close();
    _logSink = null;
  }

  /// Best-effort synchronous stop for app exit on Windows (dispose cannot await).
  void stopSync({bool force = false}) {
    if (!Platform.isWindows) {
      return;
    }

    final process = _process;
    final managed = _managedBackend;
    _process = null;
    _managedBackend = false;

    if (process != null) {
      Process.runSync(
        'taskkill',
        ['/PID', '${process.pid}', '/T', '/F'],
        runInShell: true,
      );
    }

    if (managed || force) {
      Process.runSync(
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
      Process.runSync(
        'taskkill',
        ['/IM', 'autolabel_backend.exe', '/F', '/T'],
        runInShell: true,
      );
    }

    _logSink = null;
  }

  Future<void> _killBackendPortListener() async {
    if (!Platform.isWindows) {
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
  }

  Future<void> _freeBackendPortIfNeeded() async {
    if (!Platform.isWindows || await isHealthy()) {
      return;
    }

    await _killBackendPortListener();
    await Future<void>.delayed(const Duration(milliseconds: 150));
  }

  Future<void> _waitForHealth({
    Duration timeout = const Duration(seconds: 90),
  }) async {
    final client = HttpClient();
    final deadline = DateTime.now().add(timeout);
    final process = _process;
    var delayMs = 50;

    while (DateTime.now().isBefore(deadline)) {
      if (process != null) {
        try {
          final exitCode = await process.exitCode.timeout(Duration.zero);
          client.close(force: true);
          final logPath = _projectRoot == null
              ? 'backend/logs/backend.log'
              : ProjectPaths.userFacingLogHint(_projectRoot!);
          throw StateError(
            'Backend exited before it was ready (code $exitCode). '
            'Check $logPath for details.',
          );
        } on TimeoutException {
          // Backend process is still starting.
        }
      }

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
        : ProjectPaths.userFacingLogHint(_projectRoot!);
    throw TimeoutException(
      'AUTOLABEL did not start in time. Check $logPath for details.',
    );
  }
}
