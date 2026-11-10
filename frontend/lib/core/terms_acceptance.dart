import 'dart:convert';
import 'dart:io';

import 'package:autolabel/core/project_paths.dart';
import 'package:path/path.dart' as p;

/// Remembers that this install accepted the current terms.
class TermsAcceptance {
  TermsAcceptance._();

  /// Bump when the terms change enough that the user should accept again.
  static const version = '1';

  static File get _file =>
      File(p.join(ProjectPaths.appSupportRoot(), 'terms_accepted.json'));

  static bool get isAccepted {
    try {
      if (!_file.existsSync()) {
        return false;
      }
      final decoded = jsonDecode(_file.readAsStringSync());
      return decoded is Map && decoded['version'] == version;
    } catch (_) {
      return false;
    }
  }

  static Future<void> accept() async {
    await _file.parent.create(recursive: true);
    await _file.writeAsString(
      jsonEncode({
        'version': version,
        'accepted_at': DateTime.now().toUtc().toIso8601String(),
      }),
    );
  }
}
