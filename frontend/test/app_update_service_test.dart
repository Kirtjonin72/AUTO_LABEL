import 'package:autolabel/services/app_update_service.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('newer release versions compare as greater', () {
    expect(compareAppVersions('v1.2.0', '1.1.0'), greaterThan(0));
    expect(compareAppVersions('1.1.0', 'v1.1.0'), 0);
    expect(compareAppVersions('1.0.0', '1.1.0'), lessThan(0));
  });
}
