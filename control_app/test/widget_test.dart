import 'package:flutter_test/flutter_test.dart';
import 'package:ali_tube_control/models.dart';
import 'package:ali_tube_control/updater.dart';

void main() {
  test('formatBytes formats sizes cleanly', () {
    expect(formatBytes(0), '0 B');
    expect(formatBytes(512), '512 B');
    expect(formatBytes(1024 * 1024), '1.0 MB');
  });

  test('isNewerVersion compares semantic versions accurately', () {
    expect(isNewerVersion('1.0.1', '1.0.0'), isTrue);
    expect(isNewerVersion('v1.2.0', '1.1.9'), isTrue);
    expect(isNewerVersion('2.0.0', '1.9.9'), isTrue);
    expect(isNewerVersion('1.0.0', '1.0.0'), isFalse);
    expect(isNewerVersion('0.9.9', '1.0.0'), isFalse);
  });
}
