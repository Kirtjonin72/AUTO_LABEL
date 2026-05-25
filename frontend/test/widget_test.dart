import 'package:autolabel/app.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  testWidgets('App boots', (tester) async {
    await tester.pumpWidget(const AutolabelApp());
    expect(find.textContaining('AUTO'), findsWidgets);
  });
}
