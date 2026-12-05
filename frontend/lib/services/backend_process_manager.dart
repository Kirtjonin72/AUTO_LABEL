import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:autolabel/core/constants.dart';
import 'package:autolabel/core/project_paths.dart';
import 'package:autolabel/services/local_backend_auth.dart';
import 'package:autolabel/services/runtime_bootstrap_service.dart';
import 'package:path/path.dart' as p;

class BackendProcessManager {
  BackendProcessManager({String? backendToken})
      : _backendToken = backendToken ?? LocalBackendAuth.token;

  static const _tokenHeader = 'X-Autolabel-Token';
  final String _backendToken;
  Process? _process;
  String? _projectRoot;
  IOSink? _logSink;
  bool _managedBackend = false;
  final StringBuffer _outputTail = StringBuffer();

  Future<bool> isHealthy() async {
    final client = _healthClient();
    try {
      return await _requestVerifiedHealth(client);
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
    String? bundledBackend;

    if (release) {
      if (ProjectPaths.isThinReleaseInstall(_projectRoot!)) {
        final runtimeBootstrap = RuntimeBootstrapService();
        final manifest = await runtimeBootstrap.loadManifest();
        bundledBackend =
            await runtimeBootstrap.requireValidInstalledRuntime(manifest);
      } else {
        final executableName = Platform.isWindows
            ? '${ProjectPaths.bundledBackendExeName}.exe'
            : ProjectPaths.bundledBackendExeName;
        final embedded = p.join(
          _projectRoot!,
          ProjectPaths.bundledBackendDirName,
          executableName,
        );
        bundledBackend = File(embedded).existsSync() ? embedded : null;
      }
      if (bundledBackend == null) {
        throw StateError(
          'Runtime integrity validation failed. Restart AUTOLABEL to reinstall '
          'the runtime, or reinstall this release.',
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
    if (bundledBackend != null) {
      await _unblockDownloadedRuntime(p.dirname(bundledBackend));
    }

    final logFile = File(ProjectPaths.backendLogFile(_projectRoot!));
    logFile.parent.createSync(recursive: true);
    _logSink = logFile.openWrite(mode: FileMode.append);
    _logSink!.writeln(
      '\n--- AUTOLABEL backend start ${DateTime.now().toIso8601String()} ---',
    );
    await _logSink!.flush();

    final env = Map<String, String>.from(Platform.environment);
    env['AUTOLABEL_INSTALL_ROOT'] = _projectRoot!;
    env['AUTOLABEL_BACKEND_TOKEN'] = _backendToken;
    env['PYTHONPATH'] = _projectRoot!;
    if (bundledBackend != null && _isCpuRuntime(bundledBackend)) {
      // CPU package must not probe a missing NVIDIA driver. That probe can
      // sit until this wait gives up with a timeout.
      env['CUDA_VISIBLE_DEVICES'] = '';
      env['KMP_DUPLICATE_LIB_OK'] = 'TRUE';
    }
    _outputTail.clear();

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

    _process!.stdout.listen(_captureOutput);
    _process!.stderr.listen(_captureOutput);
    unawaited(
      _process!.exitCode.then((code) {
        _logSink?.writeln('\n--- AUTOLABEL backend exit code: $code ---');
        _process = null;
        _managedBackend = false;
      }),
    );

    _managedBackend = true;
    final timeout =
        release ? const Duration(seconds: 180) : const Duration(seconds: 90);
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
    }

    _logSink = null;
  }

  Future<void> _killBackendPortListener() async {
    if (!Platform.isWindows) {
      return;
    }

    // A previous GPU session can leave autolabel_backend.exe listening.
    // The CPU engine then exits immediately and the window stays on
    // "Starting backend". taskkill by name does not depend on the port lookup.
    await Process.run(
      'taskkill',
      ['/IM', 'autolabel_backend.exe', '/F'],
      runInShell: true,
    );
  }

  /// Files extracted from the downloaded runtime keep the browser mark and
  /// Windows can hold the first CPU launch until that check finishes.
  Future<void> _unblockDownloadedRuntime(String backendDir) async {
    if (!Platform.isWindows) {
      return;
    }
    final quoted = backendDir.replaceAll("'", "''");
    await Process.run(
      'powershell',
      [
        '-NoProfile',
        '-Command',
        "\$exe = Join-Path '$quoted' 'autolabel_backend.exe'; "
            "if (Get-Item -LiteralPath \$exe -Stream Zone.Identifier -ErrorAction SilentlyContinue) { "
            "Get-ChildItem -LiteralPath '$quoted' -Recurse -File -ErrorAction SilentlyContinue | Unblock-File }",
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
    final client = _healthClient();
    final deadline = DateTime.now().add(timeout);
    final process = _process;
    var delayMs = 50;

    while (DateTime.now().isBefore(deadline)) {
      if (process != null) {
        final exitCode = await _exitCodeIfExited(process);
        if (exitCode != null) {
          client.close(force: true);
          throw StateError(
            'Backend exited before it was ready (code $exitCode). '
            '${_recentOutput()} Check ${_backendLogHint()} for details.',
          );
        }
      }

      try {
        if (await _requestVerifiedHealth(client)) {
          client.close(force: true);
          return;
        }
      } catch (_) {
        // The backend may not have bound its socket yet.
      }
      await Future<void>.delayed(Duration(milliseconds: delayMs));
      if (delayMs < 200) {
        delayMs += 25;
      }
    }

    client.close(force: true);
    await stop();
    throw TimeoutException(
      'AUTOLABEL did not start in time. '
      '${_recentOutput()} Check ${_backendLogHint()} for details.',
    );
  }

  Future<int?> _exitCodeIfExited(Process process) {
    return process.exitCode.timeout(
      const Duration(milliseconds: 200),
      onTimeout: () => -1,
    ).then((code) => code == -1 ? null : code);
  }

  void _captureOutput(List<int> data) {
    final text = String.fromCharCodes(data);
    _logSink?.write(text);
    _outputTail.write(text);
    if (_outputTail.length > 4000) {
      final extra = _outputTail.length - 2000;
      final trimmed = _outputTail.toString().substring(extra);
      _outputTail
        ..clear()
        ..write(trimmed);
    }
  }

  String _recentOutput() {
    final text = _outputTail.toString().trim();
    if (text.isEmpty) {
      return '';
    }
    final lines = text.split(RegExp(r'\r?\n'));
    final tail = lines.length <= 8 ? lines : lines.sublist(lines.length - 8);
    return '${tail.join('\n')}\n';
  }

  static bool _isCpuRuntime(String executablePath) {
    final parts = p.split(p.normalize(executablePath));
    return parts.contains('cpu');
  }

  String _backendLogHint() {
    final projectRoot = _projectRoot;
    return projectRoot == null
        ? 'backend/logs/backend.log'
        : ProjectPaths.userFacingLogHint(projectRoot);
  }

  HttpClient _healthClient() {
    final client = HttpClient();
    client.findProxy = (_) => 'DIRECT';
    client.connectionTimeout = const Duration(seconds: 5);
    return client;
  }

  Future<bool> _requestVerifiedHealth(HttpClient client) async {
    final challenge = LocalBackendAuth.nextHealthChallenge();
    final healthUri = Uri.parse(AppConstants.healthUrl).replace(
      queryParameters: {'challenge': challenge},
    );
    final request = await client.getUrl(healthUri);
    request.headers.set(_tokenHeader, _backendToken);
    final response = await request.close();
    final status = response.statusCode;
    final body = await utf8.decoder.bind(response).join();
    return status == HttpStatus.ok &&
        LocalBackendAuth.verifiesHealthResponse(
          body: body,
          token: _backendToken,
          challenge: challenge,
        );
  }
}
