import 'package:flutter_test/flutter_test.dart';
import 'package:nhatro_frontend/core/navigation/service_web_entry.dart';

void main() {
  const gateway = 'http://127.0.0.1:8000';
  test('Cổng Flutter tạm chuyển tới Gateway, giữ hostname, path, query và fragment', () {
    final current = Uri.parse('http://localhost:60195/contracts?status=ACTIVE#detail');
    expect(serviceWebEntry(current, gateway).toString(), 'http://localhost:8000/contracts?status=ACTIVE#detail');
    expect(serviceWebEntry(current, 'http://localhost:18000')?.port, 18000);
  });

  test('Không chuyển hướng lặp, không chuyển từ hoặc đến host ngoài máy', () {
    for (final address in [
      'http://localhost:8000/contracts',
      'http://localhost:8000/_app/contracts',
      'http://localhost:9000/_app/rooms',
      'https://example.org/contracts',
    ]) {
      expect(serviceWebEntry(Uri.parse(address), gateway), isNull);
    }
    expect(serviceWebEntry(Uri.parse('http://localhost:60195/'), 'https://example.org'), isNull);
  });
}
