(() => {
  const config = document.getElementById('soa-frame-config');
  const topology = config ? JSON.parse(config.textContent) : null;
  if (topology) {
    window.soaServiceOrigin = (key) =>
      Object.hasOwn(topology.origins, key) ? topology.origins[key] : '';
  }

  if (window.parent === window || !document.referrer) return;
  const parentOrigin = new URL(document.referrer).origin;
  if (topology) {
    const { origins, owners } = topology;
    window.soaOpenServicePage = (path) => {
      const route = new URL(path, location.origin);
      if (route.origin !== location.origin) return false;
      const section = route.pathname.split('/')[1];
      if (!Object.hasOwn(owners, section)) return false;
      if (new URL(origins[owners[section]]).origin === parentOrigin) return false;
      window.parent.postMessage({ route: path }, parentOrigin);
      return true;
    };
  }

  window.addEventListener('flutter-first-frame', () => {
    window.parent.postMessage({ ready: true }, parentOrigin);
  }, { once: true });

  function reportRoute() {
    const path = location.pathname.slice('/_app'.length) + location.search + location.hash;
    window.parent.postMessage({ route: path }, parentOrigin);
  }

  for (const method of ['pushState', 'replaceState']) {
    const update = history[method];
    history[method] = function (...args) {
      update.apply(this, args);
      reportRoute();
    };
  }
  window.addEventListener('popstate', reportRoute);
  window.addEventListener('hashchange', reportRoute);
  reportRoute();
})();
