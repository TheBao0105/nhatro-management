/// The gateway owns the route map and redirects a deep link to its service.
/// Keep the browser hostname so all service frames share one gateway session.
Uri? serviceWebEntry(Uri current, String gatewayAddress) {
  const local = {'localhost', '127.0.0.1', '::1'};
  const web = {'http', 'https'};
  final gateway = Uri.tryParse(gatewayAddress);
  if (gateway == null ||
      !web.contains(current.scheme) ||
      !web.contains(gateway.scheme) ||
      !local.contains(current.host) ||
      !local.contains(gateway.host) ||
      current.path.startsWith('/_app/') ||
      current.userInfo.isNotEmpty ||
      current.path.startsWith('//')) {
    return null;
  }
  final target = current.replace(scheme: gateway.scheme, port: gateway.port);
  return target.origin == current.origin ? null : target;
}
