import 'dart:js_interop';

import '../constants/api_constants.dart';
import 'service_web_entry.dart';

@JS('location.replace')
external void _assignLocation(JSString url);

@JS('soaOpenServicePage')
external JSFunction? get _openServicePage;

@JS('soaServiceOrigin')
external JSFunction? get _serviceOrigin;

int? configuredServicePort(String key) {
  final origin = _serviceOrigin?.callAsFunction(null, key.toJS) as JSString?;
  final uri = Uri.tryParse(origin?.toDart ?? '');
  return uri != null && uri.host.isNotEmpty ? uri.port : null;
}

bool get serviceHandoffAvailable => _openServicePage != null;

bool handOffServicePage(Uri route) {
  final open = _openServicePage;
  return open != null && (open.callAsFunction(null, route.toString().toJS) as JSBoolean).toDart;
}

bool enterServiceWeb() {
  const enabled = bool.fromEnvironment('SERVICE_PORT_NAVIGATION', defaultValue: true);
  if (!enabled || _serviceOrigin != null) return false;
  final target = serviceWebEntry(Uri.base, ApiConstants.gatewayAddress);
  if (target == null) return false;
  _assignLocation(target.toString().toJS);
  return true;
}
