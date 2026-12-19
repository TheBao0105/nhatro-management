import 'dart:convert';
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:nhatro_frontend/core/constants/api_constants.dart';
import 'package:nhatro_frontend/features/auth/presentation/login_page.dart';
import 'package:nhatro_frontend/shared/providers/auth_provider.dart';
import 'package:nhatro_frontend/shared/services/api_client.dart';
import 'package:provider/provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  for (final width in [360.0, 1280.0]) {
    testWidgets('Protected Dev accounts at $width show owner IDs and wait for approval', (tester) async {
      SharedPreferences.setMockInitialValues({});
      tester.view.physicalSize = Size(width, 740);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final previous = ApiClient.httpClient;
      addTearDown(() => ApiClient.httpClient = previous);
      final auth = AuthProvider();
      final approval = Completer<http.Response>();
      final posts = <String>[];
      const accounts = [
        {'username': 'admin', 'role': 'ADMIN', 'id': 1, 'requires_confirmation': true},
        {'username': 'chutro1', 'role': 'LANDLORD'},
        {'username': 'khach1', 'role': 'TENANT'},
        {'username': 'qn_demo_chu1', 'name': 'TEST OWNER', 'role': 'LANDLORD', 'id': 11, 'requires_confirmation': true},
        {'username': 'qn_demo_chu2', 'name': 'TEST OWNER1', 'role': 'LANDLORD', 'id': 15, 'requires_confirmation': true},
      ];
      ApiClient.httpClient = MockClient((request) async {
        if (request.method == 'GET') return http.Response(jsonEncode({'test_accounts': accounts}), 200);
        posts.add(request.body);
        return approval.future;
      });
      await tester.pumpWidget(ChangeNotifierProvider.value(
        value: auth,
        child: const MaterialApp(home: LoginPage()),
      ));
      await tester.pumpAndSettle();
      expect(find.text('admin (ADMIN)'), findsOneWidget);
      expect(find.text('TEST OWNER · #11'), findsOneWidget);
      expect(find.byIcon(Icons.lock_outline), findsNWidgets(3));
      final button = find.text('TEST OWNER1 · #15');
      await tester.ensureVisible(button);
      await tester.tap(button);
      await tester.pump();
      expect(find.textContaining('Chọn Yes'), findsOneWidget);
      expect(auth.isAuthenticated, isFalse);
      expect(posts, ['{"username":"qn_demo_chu2"}']);
      approval.complete(http.Response('{}', 401));
      await tester.pumpAndSettle();
      expect(auth.isAuthenticated, isFalse);
      expect(find.textContaining('Chọn Yes'), findsNothing);
      expect(tester.takeException(), isNull);
    });

    testWidgets('Dev login at $width sends only username and saves JWT', (tester) async {
      SharedPreferences.setMockInitialValues({});
      tester.view.physicalSize = Size(width, 740);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final previous = ApiClient.httpClient;
      addTearDown(() => ApiClient.httpClient = previous);
      final auth = AuthProvider();
      final attempts = <http.Request>[];
      const account = {'username': 'khach1', 'role': 'TENANT'};
      ApiClient.httpClient = MockClient((request) async {
        if (request.method == 'GET') {
          return http.Response(jsonEncode({
            'test_accounts': [
              account,
              {'username': 'old', 'role': 'TENANT', 'password': 'obsolete'},
            ],
          }), 200);
        }
        attempts.add(request);
        if (attempts.length == 1) return http.Response('{}', 401);
        return http.Response(jsonEncode({'access': 'access-test', 'refresh': 'refresh-test', 'user': account}), 200);
      });
      await tester.pumpWidget(ChangeNotifierProvider.value(
        value: auth,
        child: const MaterialApp(home: LoginPage()),
      ));
      await tester.pumpAndSettle();
      expect(find.text('old (TENANT)'), findsNothing);
      final button = find.text('khach1 (TENANT)');
      await tester.ensureVisible(button);
      await tester.tap(button);
      await tester.pumpAndSettle();
      expect(find.textContaining('Đăng nhập nhanh không khả dụng'), findsOneWidget);
      expect(auth.isAuthenticated, isFalse);
      await tester.ensureVisible(button);
      await tester.tap(button);
      await tester.pumpAndSettle();
      expect(attempts, hasLength(2));
      for (final request in attempts) {
        expect(request.url.toString(), ApiConstants.testUsers);
        expect(jsonDecode(request.body), {'username': 'khach1'});
        expect(request.headers.containsKey('Authorization'), isFalse);
      }
      expect(auth.isAuthenticated, isTrue);
      expect(auth.role, 'TENANT');
      expect(await ApiClient.getRefreshToken(), 'refresh-test');
      expect(await ApiClient.getSavedUser(), account);
      expect(tester.takeException(), isNull);
    });
  }
}
