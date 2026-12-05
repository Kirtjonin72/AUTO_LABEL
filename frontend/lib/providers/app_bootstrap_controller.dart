import 'package:autolabel/core/project_paths.dart';
import 'package:autolabel/models/engine_config.dart';
import 'package:autolabel/services/backend_process_manager.dart';
import 'package:autolabel/services/runtime_bootstrap_service.dart';
import 'package:autolabel/services/websocket_service.dart';

class AppBootstrapUpdate {
  const AppBootstrapUpdate({
    required this.message,
    this.progress,
    this.isFirstTimeSetup = false,
  });

  final String message;
  final double? progress;
  final bool isFirstTimeSetup;
}

typedef AppBootstrapUpdateCallback = void Function(AppBootstrapUpdate update);

/// Coordinates runtime installation and the initial backend connection.
class AppBootstrapController {
  const AppBootstrapController({
    required BackendProcessManager processManager,
    required BackendWebSocketService webSocketService,
    required RuntimeBootstrapService runtimeBootstrap,
  })  : _processManager = processManager,
        _webSocketService = webSocketService,
        _runtimeBootstrap = runtimeBootstrap;

  final BackendProcessManager _processManager;
  final BackendWebSocketService _webSocketService;
  final RuntimeBootstrapService _runtimeBootstrap;

  Future<EngineConfig> start({
    required EngineConfig engineConfig,
    required AppBootstrapUpdateCallback onUpdate,
  }) async {
    var result = engineConfig;
    var needsRuntimeInstall = false;
    final installRoot = ProjectPaths.projectRoot();
    if (ProjectPaths.isThinReleaseInstall(installRoot)) {
      final manifest = await _runtimeBootstrap.loadManifest();
      needsRuntimeInstall = !(await _runtimeBootstrap.isRuntimeReady(manifest));
      onUpdate(
        AppBootstrapUpdate(
          message: needsRuntimeInstall
              ? 'Setting up AUTOLABEL...'
              : 'Starting backend...',
          isFirstTimeSetup: needsRuntimeInstall,
        ),
      );
      final installed = needsRuntimeInstall
          ? await _runtimeBootstrap.ensureRuntime(
              onProgress: ({required message, progress}) {
                onUpdate(
                  AppBootstrapUpdate(
                    message: message,
                    progress: progress,
                    isFirstTimeSetup: true,
                  ),
                );
              },
            )
          : _runtimeBootstrap.readInstalled();
      if (installed != null) {
        result = result.copyWith(device: installed.device);
      }
    }

    onUpdate(
      AppBootstrapUpdate(
        message: 'Starting backend...',
        isFirstTimeSetup: needsRuntimeInstall,
      ),
    );
    await _processManager.start();
    await _webSocketService.connect();
    return result;
  }

  String failureMessage(Object error) {
    final installRoot = ProjectPaths.projectRoot();
    final logHint = ProjectPaths.userFacingLogHint(installRoot);
    return 'Could not start AUTOLABEL: $error\nSee log: $logHint';
  }
}
