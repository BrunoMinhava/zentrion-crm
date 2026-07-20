// Zentrion Service Worker — Web Push notifications
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", e => e.waitUntil(clients.claim()));

self.addEventListener("push", event => {
    let data = { title: "Zentrion", body: "Tens um evento pendente!" };
    try { data = event.data.json(); } catch (_e) {}

    event.waitUntil(
        self.registration.showNotification(data.title || "Zentrion", {
            body: data.body || "",
            icon: "/dashboard/icon-192.svg",
            requireInteraction: true,
            tag: data.tag || "cal",
            data: { url: "/dashboard/" }
        })
    );
});

self.addEventListener("notificationclick", event => {
    event.notification.close();
    event.waitUntil(
        clients.matchAll({ type: "window", includeUncontrolled: true }).then(list => {
            for (const c of list) {
                if (c.url.startsWith(self.location.origin) && "focus" in c) return c.focus();
            }
            return clients.openWindow("/dashboard/");
        })
    );
});
