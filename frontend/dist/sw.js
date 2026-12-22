// Çevrimdışı kabuk: yalnızca derlenmiş statik dosyalar önbelleğe alınır. /api/ asla önbelleğe alınmaz.
const V = 'vetri-v1'
const SHELL = ['/', '/manifest.webmanifest', '/icon-192.png']

self.addEventListener('install', e => { e.waitUntil(caches.open(V).then(c => c.addAll(SHELL)).then(() => self.skipWaiting())) })
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(k => Promise.all(k.filter(x => x !== V).map(x => caches.delete(x)))).then(() => self.clients.claim()))
})
self.addEventListener('fetch', e => {
  const r = e.request, u = new URL(r.url)
  if (r.method !== 'GET' || u.origin !== location.origin || u.pathname.startsWith('/api/') || u.pathname === '/sw.js') return
  if (r.mode === 'navigate') {   // sayfa: önce ağ (güncel sürüm), ağ yoksa önbellek
    e.respondWith(fetch(r).then(x => { if (x.ok) caches.open(V).then(c => c.put('/', x.clone())); return x }).catch(() => caches.match('/')))
    return
  }
  if (u.pathname.startsWith('/assets/')) {   // adı içerik özeti taşıyan dosyalar: önce önbellek
    e.respondWith(caches.match(r).then(h => h || fetch(r).then(x => { if (x.ok) caches.open(V).then(c => c.put(r, x.clone())); return x })))
  }
})
