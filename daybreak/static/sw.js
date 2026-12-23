// Device state and writes must always reach the server.
self.addEventListener('install', (event) => event.waitUntil(self.skipWaiting()))
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()))
self.addEventListener('fetch', (event) => {
  if (event.request.mode === 'navigate')
    event.respondWith(
      fetch(event.request).catch(
        () =>
          new Response(
            '<meta name="viewport" content="width=device-width"><title>Daybreak</title><body style="font:18px system-ui;padding:2rem;background:#faf9f6"><h2>Daybreak is offline</h2>Connect to your home network and <a href="/">try again</a>.</body>',
            { headers: { 'Content-Type': 'text/html' } },
          ),
      ),
    )
})
