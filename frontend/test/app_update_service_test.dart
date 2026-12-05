import 'package:autolabel/services/app_update_service.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('newer release versions compare as greater', () {
    expect(compareAppVersions('v0.1.2', '0.1.1'), greaterThan(0));
    expect(compareAppVersions('0.1.1', 'v0.1.1'), 0);
    expect(compareAppVersions('0.1.0', '0.1.1'), lessThan(0));
  });
}
