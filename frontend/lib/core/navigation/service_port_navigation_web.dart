import 'dart:async';
import 'dart:js_interop';

import 'package:http/http.dart' as http;

import '../constants/api_constants.dart';

@JS('location.assign')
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

const _loopbackHosts = {'localhost', '127.0.0.1', '::1'};
const _gatewayPages = {'/', '/system', '/forbidden'};

FutureOr<String?> navigateToServicePort(Uri route, bool Function() isCurrent) {
  final current = Uri.base;
  if (route.hasScheme ||
      route.hasAuthority ||
      current.path.startsWith('/_app/') ||
      !_loopbackHosts.contains(current.host) ||
      _gatewayPages.contains(route.path)) {
    return null;
  }

  final gateway = Uri.tryParse(ApiConstants.gatewayAddress);
  if (gateway == null ||
      !_loopbackHosts.contains(gateway.host) ||
      !{'http', 'https'}.contains(gateway.scheme)) {
    return null;
  }

  // Keep the hostname the user opened to use the same Gateway browser session.
  final browserGateway = gateway.replace(host: current.host, path: '/');
  if (browserGateway.origin == current.origin) return null;
  return _navigateViaGateway(gateway, browserGateway, route, isCurrent);
}

Future<String?> _navigateViaGateway(
  Uri gateway,
  Uri browserGateway,
  Uri route,
  bool Function() isCurrent,
) async {
  final http.Response response;
  try {
    // The API-only Gateway returns JSON at /; the port-based Web mode serves the shell.
    response = await http.get(gateway.resolve('/')).timeout(
          const Duration(milliseconds: 1500),
        );
  } on TimeoutException {
    return null;
  } on http.ClientException {
    return null;
  }

  if (isCurrent() &&
      response.statusCode == 200 &&
      response.body.contains('id="soa-config"')) {
    _assignLocation(browserGateway.resolveUri(route).toString().toJS);
  }
  return null;
}
