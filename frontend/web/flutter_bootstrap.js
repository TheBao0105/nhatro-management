{{flutter_js}}
{{flutter_build_config}}

const frameConfig = document.getElementById('soa-frame-config');
const base = frameConfig && JSON.parse(frameConfig.textContent).assetBase;
_flutter.loader.load({
  config: base ? {
    entrypointBaseUrl: base,
    assetBase: base,
    canvasKitBaseUrl: base + 'canvaskit/',
  } : {},
});
