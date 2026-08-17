import 'dart:convert';
import 'dart:math';

import 'package:autolabel/services/local_backend_auth.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('uses a non-empty token from the process environment', () {
    expect(
      LocalBackendAuth.tokenForEnvironment(
        const {'AUTOLABEL_BACKEND_TOKEN': '  shared-dev-token  '},
      ),
      'shared-dev-token',
    );
  });

  test('generates a secure-length token when environment token is empty', () {
    final token = LocalBackendAuth.tokenForEnvironment(
      const {'AUTOLABEL_BACKEND_TOKEN': '  '},
      random: Random(42),
    );

    expect(token, hasLength(43));
    expect(token, isNot(contains('=')));
  });

  test('launch token is stable in memory and suitably long', () {
    final first = LocalBackendAuth.token;
    final second = LocalBackendAuth.token;

    expect(second, equals(first));
    expect(first.length, greaterThanOrEqualTo(43));
    expect(first, isNot(contains('=')));
  });

  test('request IDs are unique fixed-width random values', () {
    final ids = List.generate(100, (_) => LocalBackendAuth.nextRequestId());

    expect(ids.toSet(), hasLength(ids.length));
    expect(ids.every((id) => id.length == 32), isTrue);
    expect(ids.every((id) => RegExp(r'^[0-9a-f]+$').hasMatch(id)), isTrue);
  });

  test('health challenges are random fixed-width values', () {
    final challenges = List.generate(
      100,
      (_) => LocalBackendAuth.nextHealthChallenge(),
    );

    expect(challenges.toSet(), hasLength(challenges.length));
    expect(challenges.every((challenge) => challenge.length == 64), isTrue);
    expect(
      challenges.every(
        (challenge) => RegExp(r'^[0-9a-f]+$').hasMatch(challenge),
      ),
      isTrue,
    );
  });

  test('health proof matches the backend HMAC-SHA256 format', () {
    final proof = LocalBackendAuth.healthProof(
      token: 'test-token',
      challenge: 'a' * 64,
    );

    expect(
      proof,
      '2e412aa4fa6b3e54ac18529a07999483a8c2b137a76a3455ff4c205119acd815',
    );
  });

  test('health verification rejects legacy and forged responses', () {
    const token = 'test-token';
    final challenge = 'a' * 64;
    final proof = LocalBackendAuth.healthProof(
      token: token,
      challenge: challenge,
    );

    expect(
      LocalBackendAuth.verifiesHealthResponse(
        body: jsonEncode({
          'status': 'ok',
          'challenge': challenge,
          'proof': proof,
        }),
        token: token,
        challenge: challenge,
      ),
      isTrue,
    );
    expect(
      LocalBackendAuth.verifiesHealthResponse(
        body: jsonEncode({'status': 'ok'}),
        token: token,
        challenge: challenge,
      ),
      isFalse,
    );
    expect(
      LocalBackendAuth.verifiesHealthResponse(
        body: jsonEncode({
          'status': 'ok',
          'challenge': challenge,
          'proof': '0' * 64,
        }),
        token: token,
        challenge: challenge,
      ),
      isFalse,
    );
    expect(
      LocalBackendAuth.verifiesHealthResponse(
        body: jsonEncode({
          'status': 'ok',
          'challenge': 'b' * 64,
          'proof': proof,
        }),
        token: token,
        challenge: challenge,
      ),
      isFalse,
    );
  });
}
