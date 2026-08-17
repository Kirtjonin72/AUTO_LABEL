// WebSocket client for the Python backend.
//
// - Persistent connection for editor RPC (one in-flight request).
// - Ephemeral connections for streaming: agent, pipeline, model download.
import 'dart:async';
import 'dart:convert';

import 'package:autolabel/core/constants.dart';
import 'package:autolabel/services/local_backend_auth.dart';
import 'package:web_socket_channel/web_socket_channel.dart';
import 'package:web_socket_channel/io.dart';

typedef WebSocketChannelFactory = WebSocketChannel Function();
typedef RequestIdFactory = String Function();

class BackendWebSocketService {
  BackendWebSocketService({String? backendToken})
      : _backendToken = backendToken ?? LocalBackendAuth.token;

  static const _tokenHeader = 'X-Autolabel-Token';
  final String _backendToken;
  WebSocketChannel? _channel;
  StreamSubscription<dynamic>? _subscription;
  Completer<Map<String, dynamic>>? _pendingRequest;
  List<String>? _pendingAcceptTypes;
  String? _pendingRequestId;
  Future<void> _requestTail = Future.value();

  Future<void> connect() async {
    if (_channel != null) {
      return;
    }

    _openChannel();
    await _dispatchRequest('ping', {}, acceptTypes: ['pong']);
  }

  void _openChannel() {
    _channel = _connectChannel();
    _subscription = _channel!.stream.listen(
      _handleIncoming,
      onError: (_) => _resetChannel(),
      onDone: () => _resetChannel(),
    );
  }

  WebSocketChannel _connectChannel() {
    return IOWebSocketChannel.connect(
      Uri.parse(AppConstants.wsUrl),
      headers: {_tokenHeader: _backendToken},
    );
  }

  EphemeralWebSocketStream get _ephemeralStreams => EphemeralWebSocketStream(
        connect: _connectChannel,
        nextRequestId: LocalBackendAuth.nextRequestId,
      );

  void _resetChannel() {
    _channel = null;
    _requestTail = Future.value();
    _failPendingRequest('Backend connection closed');
  }

  void _failPendingRequest(String message) {
    final pending = _pendingRequest;
    if (pending != null && !pending.isCompleted) {
      pending.complete({
        'type': 'error',
        'message': message,
        if (_pendingRequestId != null) 'request_id': _pendingRequestId,
      });
    }
    _pendingRequest = null;
    _pendingAcceptTypes = null;
    _pendingRequestId = null;
  }

  void _handleIncoming(dynamic raw) {
    try {
      final event = jsonDecode(raw as String) as Map<String, dynamic>;
      final pending = _pendingRequest;
      if (pending == null || pending.isCompleted) {
        return;
      }
      if (event['request_id'] != _pendingRequestId) {
        return;
      }
      final type = event['type'] as String?;
      if (type == 'error' ||
          (type != null && (_pendingAcceptTypes?.contains(type) ?? false))) {
        pending.complete(event);
        _pendingRequest = null;
        _pendingAcceptTypes = null;
        _pendingRequestId = null;
      }
    } catch (error) {
      _failPendingRequest('Invalid backend payload: $error');
    }
  }

  Future<void> disconnect() async {
    _failPendingRequest('WebSocket disconnected');
    await _subscription?.cancel();
    await _channel?.sink.close();
    _subscription = null;
    _channel = null;
  }

  Future<void> sendCommand(
    String command, {
    Map<String, dynamic> payload = const {},
  }) async {
    if (_channel == null) {
      await connect();
    }
    final channel = _channel;
    if (channel == null) {
      throw StateError('WebSocket is not connected');
    }

    channel.sink.add(jsonEncode({
      'request_id': LocalBackendAuth.nextRequestId(),
      'command': command,
      'payload': payload,
    }));
  }

  Future<void> updateEngineConfig(Map<String, dynamic> config) {
    return sendCommand('update_engine_config', payload: config);
  }

  Future<void> preloadSam(Map<String, dynamic> engineConfig) {
    return sendCommand(
      'preload_sam',
      payload: {'engine_config': engineConfig},
    );
  }

  /// Uses its own WebSocket (same as CLI tests) so agent events are never lost.
  Stream<Map<String, dynamic>> runAgent(Map<String, dynamic> payload) {
    return _ephemeralStreams.run(
      command: 'run_agent',
      payload: payload,
      progressTypes: const {'agent_progress'},
      terminalTypes: const {'agent_result', 'error'},
      timeout: const Duration(minutes: 45),
      timeoutMessage: 'Agent timed out after 45 minutes',
      connectionErrorPrefix: 'Could not connect to backend: ',
    );
  }

  /// Dedicated WebSocket stream for folder labeling (same pattern as runAgent).
  Stream<Map<String, dynamic>> runPipeline(Map<String, dynamic> payload) {
    return _ephemeralStreams.run(
      command: 'run_pipeline',
      payload: payload,
      progressTypes: const {'pipeline_progress'},
      terminalTypes: const {'pipeline_result', 'error'},
      timeout: const Duration(hours: 2),
      timeoutMessage: 'Labeling timed out after 2 hours',
    );
  }

  Future<Map<String, dynamic>> request(
    String command,
    Map<String, dynamic> payload, {
    required List<String> acceptTypes,
    Duration timeout = const Duration(seconds: 30),
  }) async {
    if (_channel == null) {
      await connect();
    }
    return _dispatchRequest(
      command,
      payload,
      acceptTypes: acceptTypes,
      timeout: timeout,
    );
  }

  Future<Map<String, dynamic>> _dispatchRequest(
    String command,
    Map<String, dynamic> payload, {
    required List<String> acceptTypes,
    Duration timeout = const Duration(seconds: 30),
  }) {
    final channel = _channel;
    if (channel == null) {
      throw StateError('WebSocket is not connected');
    }

    final operation = _requestTail.then(
      (_) => _sendAndWaitForResponse(
        command,
        payload,
        acceptTypes: acceptTypes,
        timeout: timeout,
      ),
    );
    _requestTail = operation.then((_) {}, onError: (_) {});
    return operation;
  }

  Future<Map<String, dynamic>> _sendAndWaitForResponse(
    String command,
    Map<String, dynamic> payload, {
    required List<String> acceptTypes,
    required Duration timeout,
  }) async {
    final channel = _channel;
    if (channel == null) {
      throw StateError('WebSocket is not connected');
    }

    if (_pendingRequest != null && !_pendingRequest!.isCompleted) {
      throw StateError('WebSocket request overlap');
    }

    _pendingRequest = Completer<Map<String, dynamic>>();
    _pendingAcceptTypes = acceptTypes;
    final requestId = LocalBackendAuth.nextRequestId();
    _pendingRequestId = requestId;

    channel.sink.add(jsonEncode({
      'request_id': requestId,
      'command': command,
      'payload': payload,
    }));

    try {
      return await _pendingRequest!.future.timeout(timeout);
    } on TimeoutException {
      _failPendingRequest('Backend request timed out');
      return {
        'type': 'error',
        'message': 'Backend request timed out',
        'request_id': requestId,
      };
    } finally {
      _pendingRequest = null;
      _pendingAcceptTypes = null;
      _pendingRequestId = null;
    }
  }

  Future<Map<String, dynamic>> loadDataset(
    Map<String, dynamic> payload, {
    int? offset,
    int? limit,
  }) {
    return request(
      'load_dataset',
      {
        ...payload,
        if (offset != null) 'offset': offset,
        if (limit != null) 'limit': limit,
      },
      acceptTypes: ['dataset_loaded'],
      timeout: const Duration(minutes: 5),
    );
  }

  Future<Map<String, dynamic>> listProjects() {
    return request(
      'list_projects',
      {},
      acceptTypes: ['projects_list'],
      timeout: const Duration(minutes: 2),
    );
  }

  Future<Map<String, dynamic>> listRetrievalSources() {
    return request(
      'list_retrieval_sources',
      {},
      acceptTypes: ['retrieval_sources'],
    );
  }

  Future<Map<String, dynamic>> listModels() {
    return request(
      'list_models',
      {},
      acceptTypes: ['models_status'],
      timeout: const Duration(minutes: 2),
    );
  }

  Future<Map<String, dynamic>> uninstallModel(String modelId) {
    return request(
      'uninstall_model',
      {'model_id': modelId},
      acceptTypes: ['model_uninstalled', 'error'],
      timeout: const Duration(minutes: 5),
    );
  }

  Stream<Map<String, dynamic>> downloadModel(String modelId) {
    return _ephemeralStreams.run(
      command: 'download_model',
      payload: {'model_id': modelId},
      progressTypes: const {'model_download_progress'},
      terminalTypes: const {'model_download_complete', 'error'},
      timeout: const Duration(hours: 2),
      timeoutMessage: 'Model download timed out after 2 hours',
    );
  }

  Future<Map<String, dynamic>> getMiningContact() {
    return request(
      'get_mining_contact',
      {},
      acceptTypes: ['mining_contact'],
    );
  }

  Future<Map<String, dynamic>> setMiningContact(String email) {
    return request(
      'set_mining_contact',
      {'email': email.trim()},
      acceptTypes: ['mining_contact_updated', 'error'],
    );
  }

  Future<Map<String, dynamic>> stopAgent() {
    return request(
      'stop_agent',
      {},
      acceptTypes: ['agent_stop_requested', 'error'],
      timeout: const Duration(seconds: 10),
    );
  }

  Future<Map<String, dynamic>> createProject({
    String? name,
    String? imagesDir,
    String? exportDir,
    String pipelineMode = 'detection',
  }) {
    return request(
      'create_project',
      {
        if (name != null && name.trim().isNotEmpty) 'name': name.trim(),
        if (imagesDir != null && imagesDir.trim().isNotEmpty)
          'images_dir': imagesDir.trim(),
        if (exportDir != null && exportDir.trim().isNotEmpty)
          'export_dir': exportDir.trim(),
        'pipeline_mode': pipelineMode,
      },
      acceptTypes: ['project_created'],
    );
  }

  Future<Map<String, dynamic>> updateProject({
    required String projectId,
    String? name,
    String? imagesDir,
    String? exportDir,
    String? coverImagePath,
    bool resetCover = false,
  }) {
    return request(
      'update_project',
      {
        'project_id': projectId,
        if (name != null) 'name': name,
        if (imagesDir != null) 'images_dir': imagesDir,
        if (exportDir != null) 'export_dir': exportDir,
        if (coverImagePath != null) 'cover_image_path': coverImagePath,
        if (resetCover) 'reset_cover': true,
      },
      acceptTypes: ['project_updated'],
    );
  }

  Future<Map<String, dynamic>> deleteProject(String projectId) {
    return request(
      'delete_project',
      {'project_id': projectId},
      acceptTypes: ['project_deleted'],
    );
  }

  Future<void> closeProject(String projectId) async {
    await request(
      'close_project',
      {'project_id': projectId},
      acceptTypes: ['project_closed', 'error'],
    );
  }

  Future<Map<String, dynamic>> getImageAnnotations(
    Map<String, dynamic> payload,
  ) {
    return request(
      'get_image_annotations',
      payload,
      acceptTypes: ['image_annotations'],
    );
  }

  Future<Map<String, dynamic>> getImageAnnotationsBatch(
    Map<String, dynamic> payload,
  ) {
    return request(
      'get_image_annotations_batch',
      payload,
      acceptTypes: ['image_annotations_batch'],
    );
  }

  Future<Map<String, dynamic>> updateAnnotation({
    required Map<String, dynamic> datasetPayload,
    required int annotationId,
    List<double>? polygonNorm,
    List<List<double>>? polygonParts,
    List<double>? bboxNorm,
  }) {
    return request(
      'update_annotation',
      {
        ...datasetPayload,
        'annotation_id': annotationId,
        if (polygonNorm != null) 'polygon_norm': polygonNorm,
        if (polygonParts != null) 'polygon_parts': polygonParts,
        if (bboxNorm != null) 'bbox_norm': bboxNorm,
      },
      acceptTypes: ['annotation_updated'],
    );
  }

  Future<Map<String, dynamic>> createAnnotation({
    required Map<String, dynamic> datasetPayload,
    required String fileName,
    required String label,
    required List<double> bboxNorm,
    int? categoryId,
    List<double>? polygonNorm,
    List<List<double>>? polygonParts,
  }) {
    return request(
      'create_annotation',
      {
        ...datasetPayload,
        'file_name': fileName,
        'label': label,
        'bbox_norm': bboxNorm,
        if (categoryId != null) 'category_id': categoryId,
        if (polygonNorm != null) 'polygon_norm': polygonNorm,
        if (polygonParts != null) 'polygon_parts': polygonParts,
      },
      acceptTypes: ['annotation_created'],
    );
  }

  Future<Map<String, dynamic>> samPointMask({
    required Map<String, dynamic> datasetPayload,
    required String fileName,
    required double x,
    required double y,
    required String label,
    required int categoryId,
    required Map<String, dynamic> engineConfig,
  }) {
    return request(
      'sam_point_mask',
      {
        ...datasetPayload,
        'file_name': fileName,
        'x': x,
        'y': y,
        'label': label,
        'category_id': categoryId,
        'engine_config': engineConfig,
      },
      acceptTypes: ['sam_masks_created'],
      timeout: const Duration(minutes: 5),
    );
  }

  Future<Map<String, dynamic>> createBrushMask({
    required Map<String, dynamic> datasetPayload,
    required String fileName,
    required String label,
    required List<List<double>> strokes,
    required int brushRadius,
    int? categoryId,
  }) {
    return request(
      'create_brush_mask',
      {
        ...datasetPayload,
        'file_name': fileName,
        'label': label,
        'strokes': strokes,
        'brush_radius': brushRadius,
        if (categoryId != null) 'category_id': categoryId,
      },
      acceptTypes: ['brush_masks_created'],
    );
  }

  Future<Map<String, dynamic>> eraseBrushMask({
    required Map<String, dynamic> datasetPayload,
    required String fileName,
    required List<List<double>> strokes,
    required int brushRadius,
  }) {
    return request(
      'erase_brush_mask',
      {
        ...datasetPayload,
        'file_name': fileName,
        'strokes': strokes,
        'brush_radius': brushRadius,
      },
      acceptTypes: ['eraser_masks_updated'],
    );
  }

  Future<Map<String, dynamic>> deleteAnnotation({
    required Map<String, dynamic> datasetPayload,
    required int annotationId,
  }) {
    return request(
      'delete_annotation',
      {
        ...datasetPayload,
        'annotation_id': annotationId,
      },
      acceptTypes: ['annotation_deleted'],
    );
  }

  Future<Map<String, dynamic>> clearImageAnnotations({
    required Map<String, dynamic> datasetPayload,
    required String fileName,
  }) {
    return request(
      'clear_image_annotations',
      {
        ...datasetPayload,
        'file_name': fileName,
      },
      acceptTypes: ['image_annotations_cleared'],
    );
  }

  Future<Map<String, dynamic>> restoreImageAnnotations({
    required Map<String, dynamic> datasetPayload,
    required String fileName,
    required List<Map<String, dynamic>> annotations,
  }) {
    // Atomic replace of one image's annotations (editor undo/redo).
    return request(
      'restore_image_annotations',
      {
        ...datasetPayload,
        'file_name': fileName,
        'annotations': annotations,
      },
      acceptTypes: ['image_annotations_restored'],
      timeout: const Duration(minutes: 2),
    );
  }

  Future<Map<String, dynamic>> deleteDatasetImage({
    required Map<String, dynamic> datasetPayload,
    required String fileName,
  }) {
    return request(
      'delete_dataset_image',
      {
        ...datasetPayload,
        'file_name': fileName,
      },
      acceptTypes: ['dataset_image_deleted'],
    );
  }

  Future<Map<String, dynamic>> syncExports({
    required Map<String, dynamic> datasetPayload,
    required List<String> exportFormats,
  }) {
    return request(
      'sync_exports',
      {
        ...datasetPayload,
        'export_formats': exportFormats,
      },
      acceptTypes: ['exports_synced'],
      timeout: const Duration(minutes: 5),
    );
  }

  Future<Map<String, dynamic>> removeExportFormat({
    required Map<String, dynamic> datasetPayload,
    required String format,
  }) {
    return request(
      'remove_export_format',
      {
        ...datasetPayload,
        'format': format,
      },
      acceptTypes: ['export_format_removed'],
    );
  }

  Future<Map<String, dynamic>> addCategory({
    required Map<String, dynamic> datasetPayload,
    required String name,
    String? categoryKind,
  }) {
    return request(
      'add_category',
      {
        ...datasetPayload,
        'name': name,
        if (categoryKind != null) 'category_kind': categoryKind,
      },
      acceptTypes: ['category_added'],
    );
  }

  Future<Map<String, dynamic>> renameCategory({
    required Map<String, dynamic> datasetPayload,
    required int categoryId,
    required String name,
  }) {
    return request(
      'rename_category',
      {
        ...datasetPayload,
        'category_id': categoryId,
        'name': name,
      },
      acceptTypes: ['category_renamed'],
    );
  }

  Future<Map<String, dynamic>> setCategoryColor({
    required Map<String, dynamic> datasetPayload,
    required int categoryId,
    required String colorHex,
  }) {
    return request(
      'set_category_color',
      {
        ...datasetPayload,
        'category_id': categoryId,
        'color': colorHex,
      },
      acceptTypes: ['category_color_updated'],
    );
  }

  Future<Map<String, dynamic>> deleteCategory({
    required Map<String, dynamic> datasetPayload,
    required int categoryId,
  }) {
    return request(
      'delete_category',
      {
        ...datasetPayload,
        'category_id': categoryId,
      },
      acceptTypes: ['category_deleted'],
    );
  }

  void dispose() {
    disconnect();
  }
}

/// Decodes an event only when it belongs to the active request and type set.
Map<String, dynamic>? decodeCorrelatedWebSocketEvent(
  dynamic raw, {
  required String requestId,
  required Set<String> acceptedTypes,
}) {
  final event = jsonDecode(raw as String) as Map<String, dynamic>;
  if (event['request_id'] != requestId) {
    return null;
  }
  final type = event['type'] as String?;
  if (type == null || !acceptedTypes.contains(type)) {
    return null;
  }
  return event;
}

/// Owns one short-lived WebSocket command stream from connect through close.
class EphemeralWebSocketStream {
  const EphemeralWebSocketStream({
    required WebSocketChannelFactory connect,
    required RequestIdFactory nextRequestId,
  })  : _connect = connect,
        _nextRequestId = nextRequestId;

  final WebSocketChannelFactory _connect;
  final RequestIdFactory _nextRequestId;

  Stream<Map<String, dynamic>> run({
    required String command,
    required Map<String, dynamic> payload,
    required Set<String> progressTypes,
    required Set<String> terminalTypes,
    required Duration timeout,
    required String timeoutMessage,
    String? connectionErrorPrefix,
  }) async* {
    final requestId = _nextRequestId();
    late WebSocketChannel channel;
    try {
      channel = _connect();
    } catch (error) {
      if (connectionErrorPrefix == null) {
        rethrow;
      }
      yield {
        'type': 'error',
        'message': '$connectionErrorPrefix$error',
      };
      return;
    }

    final controller = StreamController<Map<String, dynamic>>();
    final acceptedTypes = {...progressTypes, ...terminalTypes};
    var finished = false;

    void finish(Map<String, dynamic> event) {
      if (finished) {
        return;
      }
      finished = true;
      if (!controller.isClosed) {
        controller.add(event);
        unawaited(controller.close());
      }
    }

    final subscription = channel.stream.listen(
      (raw) {
        try {
          final event = decodeCorrelatedWebSocketEvent(
            raw,
            requestId: requestId,
            acceptedTypes: acceptedTypes,
          );
          if (event == null || finished || controller.isClosed) {
            return;
          }
          final type = event['type'] as String;
          if (terminalTypes.contains(type)) {
            finish(event);
          } else {
            controller.add(event);
          }
        } catch (error) {
          finish({
            'type': 'error',
            'message': 'Invalid backend payload: $error',
          });
        }
      },
      onError: (Object error) {
        finish({'type': 'error', 'message': error.toString()});
      },
      onDone: () {
        if (!finished) {
          finish({
            'type': 'error',
            'message': 'Backend connection closed',
          });
        }
      },
    );

    channel.sink.add(jsonEncode({
      'request_id': requestId,
      'command': command,
      'payload': payload,
    }));

    try {
      yield* controller.stream.timeout(
        timeout,
        onTimeout: (_) {
          finish({'type': 'error', 'message': timeoutMessage});
        },
      );
    } finally {
      await subscription.cancel();
      await channel.sink.close();
    }
  }
}
