import 'package:autolabel/services/websocket_service.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  group('decodeCorrelatedWebSocketEvent', () {
    const acceptedTypes = {'agent_progress', 'agent_result', 'error'};

    test('returns a matching request event', () {
      final event = decodeCorrelatedWebSocketEvent(
        '{"request_id":"request-1","type":"agent_progress","current":3}',
        requestId: 'request-1',
        acceptedTypes: acceptedTypes,
      );

      expect(event, isNotNull);
      expect(event!['current'], 3);
    });

    test('ignores an event for another request', () {
      final event = decodeCorrelatedWebSocketEvent(
        '{"request_id":"request-2","type":"agent_progress"}',
        requestId: 'request-1',
        acceptedTypes: acceptedTypes,
      );

      expect(event, isNull);
    });

    test('ignores an unsupported event type', () {
      final event = decodeCorrelatedWebSocketEvent(
        '{"request_id":"request-1","type":"pong"}',
        requestId: 'request-1',
        acceptedTypes: acceptedTypes,
      );

      expect(event, isNull);
    });

    test('rejects an invalid payload', () {
      expect(
        () => decodeCorrelatedWebSocketEvent(
          'not-json',
          requestId: 'request-1',
          acceptedTypes: acceptedTypes,
        ),
        throwsA(isA<FormatException>()),
      );
    });
  });

  test('reports a synchronous connection failure when configured', () async {
    final stream = EphemeralWebSocketStream(
      connect: () => throw StateError('offline'),
      nextRequestId: () => 'request-1',
    ).run(
      command: 'run_agent',
      payload: const {},
      progressTypes: const {'agent_progress'},
      terminalTypes: const {'agent_result', 'error'},
      timeout: const Duration(seconds: 1),
      timeoutMessage: 'timed out',
      connectionErrorPrefix: 'Could not connect: ',
    );

    expect(
      await stream.single,
      {
        'type': 'error',
        'message': 'Could not connect: Bad state: offline',
      },
    );
  });
}
