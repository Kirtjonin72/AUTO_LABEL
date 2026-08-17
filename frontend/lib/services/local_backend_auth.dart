import 'dart:convert';
import 'dart:io';
import 'dart:math';

import 'package:crypto/crypto.dart';

class LocalBackendAuth {
  LocalBackendAuth._();

  static final Random _random = Random.secure();

  /// Reuses a manually supplied token or generates one for this launch.
  ///
  /// The generated value is kept only in this Flutter process and is passed to
  /// the backend process through its environment.
  static final String token = tokenForEnvironment(Platform.environment);

  static String tokenForEnvironment(
    Map<String, String> environment, {
    Random? random,
  }) {
    final configured = environment['AUTOLABEL_BACKEND_TOKEN']?.trim() ?? '';
    if (configured.isNotEmpty) {
      return configured;
    }
    final source = random ?? Random.secure();
    return base64Url
        .encode(List<int>.generate(32, (_) => source.nextInt(256)))
        .replaceAll('=', '');
  }

  static String nextRequestId() {
    final bytes = List<int>.generate(16, (_) => _random.nextInt(256));
    return bytes.map((byte) => byte.toRadixString(16).padLeft(2, '0')).join();
  }

  static String nextHealthChallenge({Random? random}) {
    final source = random ?? _random;
    final bytes = List<int>.generate(32, (_) => source.nextInt(256));
    return bytes.map((byte) => byte.toRadixString(16).padLeft(2, '0')).join();
  }

  static String healthProof({
    required String token,
    required String challenge,
  }) {
    return Hmac(
      sha256,
      utf8.encode(token),
    ).convert(utf8.encode(challenge)).toString();
  }

  static bool verifiesHealthResponse({
    required String body,
    required String token,
    required String challenge,
  }) {
    try {
      final decoded = jsonDecode(body);
      if (decoded is! Map<String, dynamic> ||
          decoded['status'] != 'ok' ||
          decoded['challenge'] != challenge ||
          decoded['proof'] is! String) {
        return false;
      }
      final expected = healthProof(token: token, challenge: challenge);
      return _constantTimeEquals(decoded['proof'] as String, expected);
    } on FormatException {
      return false;
    }
  }

  static bool _constantTimeEquals(String actual, String expected) {
    var difference = actual.length ^ expected.length;
    final comparisons =
        actual.length > expected.length ? actual.length : expected.length;
    for (var index = 0; index < comparisons; index++) {
      final actualCode = index < actual.length ? actual.codeUnitAt(index) : 0;
      final expectedCode =
          index < expected.length ? expected.codeUnitAt(index) : 0;
      difference |= actualCode ^ expectedCode;
    }
    return difference == 0;
  }
}
