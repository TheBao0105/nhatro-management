import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_web_plugins/url_strategy.dart';
import 'package:go_router/go_router.dart';
import 'package:provider/provider.dart';

import 'core/auth/role_access.dart';
import 'core/navigation/service_port_navigation.dart';
import 'core/theme/app_theme.dart';
import 'features/account/presentation/accounts_page.dart';
import 'features/account/presentation/my_personal_profile_page.dart';
import 'features/account/presentation/settings_page.dart';
import 'features/auth/presentation/forbidden_page.dart';
import 'features/auth/presentation/login_page.dart';
import 'features/auth/presentation/register_page.dart';
import 'features/billing/presentation/billing_page.dart';
import 'features/contract/presentation/contract_page.dart';
import 'features/dashboard/presentation/dashboard_page.dart';
import 'features/maintenance/presentation/maintenance_page.dart';
import 'features/notification/presentation/notification_page.dart';
import 'features/property/presentation/property_page.dart';
import 'features/system/presentation/system_page.dart';
import 'features/tenant_portal/presentation/my_bills_page.dart';
import 'features/tenant_portal/presentation/my_contracts_page.dart';
import 'features/tenant_portal/presentation/my_profile_page.dart';
import 'features/tenant_portal/presentation/my_room_page.dart';
import 'features/room/presentation/room_create_page.dart';
import 'features/room/presentation/room_detail_page.dart';
import 'features/room/presentation/room_page.dart';
import 'features/tenant/presentation/tenant_page.dart';
import 'shared/providers/auth_provider.dart';
import 'shared/layouts/main_layout.dart';
import 'shared/services/app_data_repository.dart';

void main() {
  // Enter the service shell before restoring a session on a temporary Flutter port.
  if (enterServiceWeb()) return;
  usePathUrlStrategy();
  runApp(const NhaTroManagerApp());
}

class NhaTroManagerApp extends StatefulWidget {
  /// Cho phép test truyền sẵn provider (không gọi mạng khi khởi tạo).
  final AuthProvider? authProvider;
  final AppDataRepository? repository;

  const NhaTroManagerApp({super.key, this.authProvider, this.repository});

  @override
  State<NhaTroManagerApp> createState() => _NhaTroManagerAppState();
}

class _NhaTroManagerAppState extends State<NhaTroManagerApp> {
  late final AuthProvider _auth = widget.authProvider ?? AuthProvider();
  late final AppDataRepository _repository = widget.repository ?? AppDataRepository();
  AuthStatus? _lastStatus;
  String? _lastRole;
  String? _requestedPage;
  Timer? _noticeTimer;

  @override
  void initState() {
    super.initState();
    _auth.addListener(_onAuthChanged);
    if (widget.repository == null) {
      _noticeTimer = Timer.periodic(const Duration(minutes: 1), (_) {
        if (_auth.isAuthenticated && WidgetsBinding.instance.lifecycleState == AppLifecycleState.resumed) {
          _repository.refreshNotices();
        }
      });
    }
    if (widget.authProvider == null) {
      _auth.restoreSession();
    } else {
      _onAuthChanged();
    }
  }

  /// Đăng nhập -> đồng bộ dữ liệu thật qua Gateway; đăng xuất -> xóa dữ liệu phiên.
  void _onAuthChanged() {
    final status = _auth.status;
    final role = _auth.role;
    if (status == _lastStatus && role == _lastRole) return;
    final roleChanged = _lastStatus == AuthStatus.authenticated &&
        status == AuthStatus.authenticated && _lastRole != role;
    _lastStatus = status;
    _lastRole = role;
    if (roleChanged && widget.repository == null) {
      _requestedPage = null;
      _repository.resetAfterLogout();
    }
    if (status == AuthStatus.authenticated) {
      if (widget.repository != null) _repository.syncWithBackend();
    } else if (status == AuthStatus.unauthenticated) {
      _requestedPage = null;
      _repository.resetAfterLogout();
    }
  }

  void _loadPage(String path) {
    if (widget.repository != null || !_auth.isAuthenticated || path == _requestedPage) return;
    _requestedPage = path;
    final section = path.split('/')[1];
    final sections = <DataSection>{
      DataSection.notifications,
      ...switch (section) {
        '' when RoleAccess.isManager(_auth.role) => {
          DataSection.dashboard, DataSection.properties, DataSection.invoices,
          DataSection.rooms, DataSection.tenants,
        },
        '' => {DataSection.properties, DataSection.rooms, DataSection.contracts,
          DataSection.invoices, DataSection.tenants},
        'rooms' when path != RoleAccess.rooms && path != '${RoleAccess.rooms}/create' =>
          {DataSection.properties, DataSection.rooms, DataSection.contracts, DataSection.tenants},
        'properties' || 'my-room' || 'rooms' => {DataSection.properties, DataSection.rooms},
        'tenants' || 'my-profile' => {DataSection.rooms, DataSection.tenants},
        'contracts' || 'my-contracts' => {DataSection.rooms, DataSection.tenants, DataSection.contracts},
        'bills' => {DataSection.rooms, DataSection.tenants, DataSection.contracts, DataSection.invoices},
        'notifications' when RoleAccess.isManager(_auth.role) => {
          DataSection.rooms, DataSection.tenants,
        },
        'my-bills' => {DataSection.rooms, DataSection.tenants, DataSection.invoices},
        'maintenance' => {DataSection.rooms, DataSection.maintenance, DataSection.maintenanceHistory},
        _ => const <DataSection>{},
      },
    };
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || !_auth.isAuthenticated || _requestedPage != path) return;
      _repository.loadPage(sections, manageNotifications: _auth.isAdmin && section == 'notifications');
    });
  }

  @override
  void dispose() {
    _noticeTimer?.cancel();
    _auth.removeListener(_onAuthChanged);
    super.dispose();
  }

  static GoRoute _page(String path, Widget page) =>
      GoRoute(path: path, builder: (_, _) => MainPageScroll(child: page));

  late final GoRouter _router = GoRouter(
    initialLocation: RoleAccess.home,
    refreshListenable: _auth,
    onEnter: serviceHandoffAvailable ? (_, current, next, router) {
      if (current.uri != next.uri &&
          _auth.isAuthenticated &&
          RoleAccess.canAccess(_auth.role, next.uri.path) &&
          handOffServicePage(next.uri)) {
        return const Block.stop();
      }
      return const Allow();
    } : null,
    redirect: (_, state) {
      final path = state.uri.path;
      // Route cũ -> route chuẩn (giữ tương thích link/bookmark).
      final legacy = RoleAccess.legacyRedirects[path];
      if (legacy != null) return legacy;
      // Trang công khai: đăng nhập và đăng ký (chỉ dành cho người chưa đăng nhập).
      final atPublic = const {'/login', '/register'}.contains(path);
      switch (_auth.status) {
        case AuthStatus.unknown:
          return null; // đang khôi phục phiên
        case AuthStatus.unauthenticated:
          return atPublic
              ? null
              : Uri(path: '/login', queryParameters: {'next': state.uri.toString()}).toString();
        case AuthStatus.authenticated:
          final role = _auth.role;
          if (atPublic) {
            final next = Uri.tryParse(state.uri.queryParameters['next'] ?? '');
            if (next != null &&
                !next.hasScheme &&
                !next.hasAuthority &&
                next.path.startsWith('/') &&
                RoleAccess.canAccess(role, next.path)) {
              return next.toString();
            }
            return RoleAccess.homeFor(role);
          }
          if (RoleAccess.canAccess(role, path)) return null;
          // Trang không thuộc vai trò (vd. gõ thẳng URL) -> báo không có quyền.
          return Uri(path: RoleAccess.forbiddenRoute, queryParameters: {'from': path}).toString();
      }
    },
    routes: [
      GoRoute(
        path: '/login',
        builder: (_, _) => const LoginPage(),
      ),
      GoRoute(
        path: '/register',
        builder: (_, _) => const RegisterPage(),
      ),
      ShellRoute(
        builder: (context, state, child) {
          _loadPage(state.uri.path);
          return MainLayout(currentLocation: state.uri.path, child: child);
        },
        routes: [
          // Dashboard theo vai trò.
          _page(RoleAccess.home, const DashboardPage()),
          // ADMIN
          _page(RoleAccess.accounts, const AccountsPage()),
          _page(RoleAccess.system, const SystemPage()),
          // ADMIN + LANDLORD
          _page(RoleAccess.properties, const PropertyPage()),
          _page(RoleAccess.rooms, const RoomPage()),
          _page('${RoleAccess.rooms}/create', const RoomCreatePage()),
          GoRoute(
            path: '${RoleAccess.rooms}/:id',
            builder: (_, state) => MainPageScroll(
              child: RoomDetailPage(
                roomId: state.pathParameters['id'] ?? '',
              ),
            ),
          ),
          _page(RoleAccess.tenants, const TenantPage()),
          _page(RoleAccess.contracts, const ContractPage()),
          _page(RoleAccess.bills, const BillingPage()),
          // Bảo trì: giữ route/source cho Sprint sau; RoleAccess chưa mở cho vai trò nào.
          _page(RoleAccess.maintenance, const MaintenancePage()),
          // TENANT (chỉ xem dữ liệu của mình)
          _page(RoleAccess.myRoom, const MyRoomPage()),
          _page(RoleAccess.myProfile, const MyProfilePage()),
          _page(RoleAccess.myContracts, const MyContractsPage()),
          _page(RoleAccess.myBills, const MyBillsPage()),
          // Chung
          _page(RoleAccess.notifications, const NotificationPage()),
          _page(RoleAccess.myPersonalProfile, const MyPersonalProfilePage()),
          _page(RoleAccess.settings, const SettingsPage()),
          GoRoute(
            path: RoleAccess.forbiddenRoute,
            builder: (_, state) => MainPageScroll(
              child: ForbiddenPage(attemptedPath: state.uri.queryParameters['from']),
            ),
          ),
        ],
      ),
    ],
  );

  @override
  Widget build(BuildContext context) {
    return MultiProvider(
      providers: [
        ChangeNotifierProvider<AuthProvider>.value(value: _auth),
        ChangeNotifierProvider<AppDataRepository>.value(value: _repository),
      ],
      child: MaterialApp.router(
        title: 'Nhà Trọ Manager — SaaS SOA Platform',
        debugShowCheckedModeBanner: false,
        theme: AppTheme.lightTheme,
        routerConfig: _router,
      ),
    );
  }
}
