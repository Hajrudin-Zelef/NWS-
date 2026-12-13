const SW_VERSION = 'v71';
const STATIC_CACHE = `websearch-static-${SW_VERSION}`;
const RUNTIME_CACHE = `websearch-runtime-${SW_VERSION}`;

const STATIC_ASSETS = [
  '/admin/index.html',
  '/admin/login.html',
  '/admin/styles.css',
  '/admin/nws-theme.css',
  '/admin/js/nws-shell.js',
  '/admin/utils.js',
  '/admin/js/init.js',
  '/admin/js/apikeys.js',
  '/admin/vendor/lucide.js',
  '/admin/vendor/marked.min.js',
  '/admin/img/icon-192.png',
  '/admin/img/icon-512.png',
  '/admin/img/icon-512-maskable.png',
  '/admin/img/icon-180.png',
  '/admin/img/brand-mark.png',
  '/admin/img/brand-logo-512.png',
  '/admin/img/favicon-32.png',
  '/admin/manifest.json'
];

self.addEventListener('install', event => {
  event.waitUntil(
    caches.open(STATIC_CACHE)
      .then(cache => cache.addAll(STATIC_ASSETS))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys().then(keys =>
      Promise.all(
        keys
          .filter(key => key !== STATIC_CACHE && key !== RUNTIME_CACHE)
          .map(key => caches.delete(key))
      )
    ).then(() => self.clients.claim())
  );
});

function isStaticAsset(url) {
  return /\.(css|js|png|svg|jpg|jpeg|webp|woff2?)$/.test(new URL(url).pathname);
}

self.addEventListener('fetch', event => {
  const req = event.request;
  if (req.method !== 'GET') return;
  if (req.url.includes('/api/')) return;
  // Allow login.html to be fetched normally (will be cached as static asset)

  // Stale-while-revalidate pour assets statiques : on sert le cache tout de
  // suite, mais on refetch en arriere-plan. Un deploy est donc visible au
  // deuxieme chargement, sans bump de SW_VERSION.
  if (isStaticAsset(req.url)) {
    event.respondWith(
      caches.match(req).then(cached => {
        const network = fetch(req)
          .then(res => {
            if (res.status === 200) {
              const clone = res.clone();
              caches.open(STATIC_CACHE).then(cache => cache.put(req, clone));
            }
            return res;
          })
          .catch(() => cached);
        return cached || network;
      })
    );
    return;
  }

  // Network-first pour pages HTML / navigation
  event.respondWith(
    fetch(req)
      .then(res => {
        if (res.status === 200) {
          const clone = res.clone();
          caches.open(RUNTIME_CACHE).then(cache => cache.put(req, clone));
        }
        return res;
      })
      .catch(() =>
        caches.match(req).then(cached => {
          if (cached) return cached;
          if (req.mode === 'navigate') {
            return caches.match('/admin/index.html');
          }
          return new Response('Offline', { status: 503 });
        })
      )
  );
});

self.addEventListener('push', event => {
  const data = event.data ? event.data.json() : {};
  const options = {
    body: data.body || 'Nouvelle notification',
    icon: '/admin/img/icon-192.png',
    badge: '/admin/img/icon-192.png',
    vibrate: [100, 50, 100],
    data: { url: data.url || '/admin/index.html' }
  };
  event.waitUntil(
    self.registration.showNotification(data.title || 'WebSearch Agent', options)
  );
});

self.addEventListener('notificationclick', event => {
  event.notification.close();
  event.waitUntil(clients.openWindow(event.notification.data.url));
});

self.addEventListener('message', event => {
  if (event.data === 'skipWaiting') self.skipWaiting();
});
