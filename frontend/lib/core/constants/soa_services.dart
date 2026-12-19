import 'package:flutter/material.dart';

import '../../shared/models/system_health_model.dart';
import '../auth/role_access.dart';
import '../navigation/service_port_navigation.dart';
import 'api_constants.dart';

/// Danh mục service dùng cho giao diện. Cổng lấy từ cấu hình Gateway lúc chạy.
class SoaServiceConfig {
  final String id;
  final String name;
  final String shortName;
  final String database;
  final String route;
  final String gatewayPrefix;
  final IconData icon;

  const SoaServiceConfig({
    required this.id,
    required this.name,
    required this.shortName,
    required this.database,
    required this.route,
    required this.gatewayPrefix,
    required this.icon,
  });

  /// Đường dẫn REST qua Gateway, ví dụ http://127.0.0.1:8000/api/properties/
  String get gatewayEndpoint => '${ApiConstants.baseUrl}/$gatewayPrefix/';

  int? portFor(SystemHealth? health) {
    final reported = health?.service(id)?.port;
    return configuredServicePort(id) ?? (reported != null && reported > 0 ? reported : null);
  }
}

class SoaServices {
  SoaServices._();

  static const identity = SoaServiceConfig(
    id: 'identity',
    name: 'Identity & Auth Service',
    shortName: 'Identity',
    database: 'nhatro_identity_db',
    route: '/settings',
    gatewayPrefix: 'auth',
    icon: Icons.verified_user_outlined,
  );

  static const property = SoaServiceConfig(
    id: 'property',
    name: 'Property & Maintenance Service',
    shortName: 'Property',
    database: 'nhatro_property_db',
    route: '/properties',
    gatewayPrefix: 'properties',
    icon: Icons.apartment_outlined,
  );

  static const tenant = SoaServiceConfig(
    id: 'tenant',
    name: 'Tenant Management Service',
    shortName: 'Tenant',
    database: 'nhatro_tenant_db',
    route: '/tenants',
    gatewayPrefix: 'tenants',
    icon: Icons.people_outline_rounded,
  );

  static const contract = SoaServiceConfig(
    id: 'contract',
    name: 'Contract Management Service',
    shortName: 'Contract',
    database: 'nhatro_contract_db',
    route: '/contracts',
    gatewayPrefix: 'contracts',
    icon: Icons.description_outlined,
  );

  static const billing = SoaServiceConfig(
    id: 'billing',
    name: 'Billing & Notification Service',
    shortName: 'Billing',
    database: 'nhatro_billing_db',
    route: '/bills',
    gatewayPrefix: 'billing/invoices',
    icon: Icons.receipt_long_outlined,
  );

  static const List<SoaServiceConfig> all = [
    identity,
    property,
    tenant,
    contract,
    billing,
  ];

  static SoaServiceConfig? forRoute(String location) {
    final root = location.split('/').take(2).join('/');
    return switch (root) {
      RoleAccess.accounts || RoleAccess.settings || RoleAccess.myPersonalProfile || '/login' || '/register' => identity,
      RoleAccess.properties || RoleAccess.rooms || RoleAccess.myRoom || RoleAccess.maintenance => property,
      RoleAccess.tenants || RoleAccess.myProfile => tenant,
      RoleAccess.contracts || RoleAccess.myContracts => contract,
      RoleAccess.bills || RoleAccess.myBills || RoleAccess.notifications => billing,
      _ => null,
    };
  }
}

