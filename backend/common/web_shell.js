(() => {
  const { origins, owners } = JSON.parse(document.getElementById('soa-config').textContent);
  const app = document.getElementById('app');
  const loader = document.getElementById('soa-loading');
  const gatewayOrigin = new URL(origins.gateway).origin;

  if (loader) {
    app.addEventListener('load', () => {
      setTimeout(() => { loader.hidden = true; }, 5000);
    }, { once: true });
  }

  window.addEventListener('message', (event) => {
    if (event.source !== app.contentWindow || event.origin !== gatewayOrigin) return;
    if (loader && event.data?.ready === true) loader.hidden = true;
    const path = event.data?.route;
    if (typeof path !== 'string' || !path.startsWith('/')) return;
    const route = new URL(path, gatewayOrigin);
    if (route.origin !== gatewayOrigin) return;
    const section = route.pathname.split('/')[1];
    if (!Object.hasOwn(owners, section)) return;
    const target = new URL(route.pathname + route.search + route.hash, origins[owners[section]]);
    if (target.origin === location.origin) {
      if (location.href !== target.href) history.replaceState(history.state, '', target.href);
    } else {
      location.assign(target.href);
    }
  });
})();
