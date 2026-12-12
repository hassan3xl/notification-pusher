/**
 * Internal Notification Widget SDK
 * Drop-in real-time notification client.
 * Handles Socket.IO connections, authenticated subscriptions, unread history hydration,
 * mark-as-read, automatic badge updates, and toast notifications.
 */
(function () {
    const currentScript =
        document.currentScript || document.querySelector('script[src*="notify-widget.js"]');

    if (typeof io === 'undefined') {
        const script = document.createElement('script');
        const customSocketSrc = currentScript ? currentScript.getAttribute('data-socket-src') : null;
        script.src = customSocketSrc || 'https://cdn.socket.io/4.7.5/socket.io.min.js';
        script.async = true;
        script.onload = () => initNotificationWidget(currentScript);
        document.head.appendChild(script);
    } else {
        initNotificationWidget(currentScript);
    }

    function initNotificationWidget(scriptEl) {
        if (!scriptEl) return;

        let defaultOrigin = window.location.origin;
        try {
            if (scriptEl.src) {
                defaultOrigin = new URL(scriptEl.src).origin;
            }
        } catch (_) {
            // fallback to window.location.origin
        }

        const serverUrl = (scriptEl.getAttribute('data-server') || defaultOrigin).replace(/\/$/, '');
        const channel = scriptEl.getAttribute('data-channel');
        const token = scriptEl.getAttribute('data-token');
        const recipient = scriptEl.getAttribute('data-recipient');
        const badgeSelector = scriptEl.getAttribute('data-badge-selector');
        const listSelector = scriptEl.getAttribute('data-list-selector');
        const enableToast = scriptEl.getAttribute('data-toast') !== 'false';
        const loadHistory = scriptEl.getAttribute('data-load-history') !== 'false';

        const socket = io(serverUrl, {
            transports: ['websocket', 'polling'],
        });

        socket.on('connect', () => {
            if (channel) {
                socket.emit('subscribe', { channel, token });
            }
            if (loadHistory && token) {
                hydrateUnreadHistory();
            }
        });

        socket.on('subscribe_error', (err) => {
            console.error('[NotifyWidget] Subscription rejected:', err && err.detail ? err.detail : err);
        });

        socket.on('notification', (data) => {
            if (!matchesRecipient(data)) return;

            dispatchNotificationEvent(data);
            incrementBadges(1);
            prependNotificationToLists(data);

            if (enableToast) {
                showToast(data);
            }
        });

        function matchesRecipient(data) {
            if (!recipient) return true;
            const msgRecipient = data.recipient_id || (data.payload ? data.payload.recipient : null);
            return !msgRecipient || msgRecipient === recipient;
        }

        function dispatchNotificationEvent(data) {
            for (const eventName of ['notify:notification', 'qstack:notification']) {
                document.dispatchEvent(
                    new CustomEvent(eventName, {
                        detail: data,
                        bubbles: true,
                        cancelable: true,
                    })
                );
            }
        }

        async function hydrateUnreadHistory() {
            try {
                const res = await fetch(
                    `${serverUrl}/api/v1/notifications/history?unread_only=true&limit=20`,
                    {
                        headers: { Authorization: `Bearer ${token}` },
                    }
                );
                if (!res.ok) return;
                const items = await res.json();
                const filtered = items.filter(matchesRecipient);
                setBadges(filtered.length);
                if (listSelector) {
                    const lists = document.querySelectorAll(listSelector);
                    lists.forEach((list) => {
                        list.innerHTML = '';
                    });
                    // Render oldest first so newest ends up on top via insertBefore
                    for (let i = filtered.length - 1; i >= 0; i--) {
                        prependNotificationToLists(filtered[i]);
                    }
                }
            } catch (err) {
                console.error('[NotifyWidget] Failed to load unread history:', err);
            }
        }

        async function markAsRead(notificationId, itemEl) {
            if (!token || !notificationId) return;
            try {
                const res = await fetch(`${serverUrl}/api/v1/notifications/${notificationId}/read`, {
                    method: 'POST',
                    headers: { Authorization: `Bearer ${token}` },
                });
                if (res.ok && itemEl) {
                    itemEl.style.opacity = '0.55';
                    incrementBadges(-1);
                }
            } catch (err) {
                console.error('[NotifyWidget] Failed to mark notification read:', err);
            }
        }

        function setBadges(value) {
            if (!badgeSelector) return;
            const safeVal = Math.max(0, value);
            document.querySelectorAll(badgeSelector).forEach((badge) => {
                badge.textContent = String(safeVal);
                badge.style.display = safeVal > 0 ? 'flex' : 'none';
            });
        }

        function incrementBadges(delta) {
            if (!badgeSelector) return;
            document.querySelectorAll(badgeSelector).forEach((badge) => {
                let count = parseInt(badge.textContent || '0', 10);
                if (isNaN(count)) count = 0;
                const next = Math.max(0, count + delta);
                badge.textContent = String(next);
                badge.style.display = next > 0 ? 'flex' : 'none';
            });
        }

        function prependNotificationToLists(data) {
            if (!listSelector) return;
            const lists = document.querySelectorAll(listSelector);
            lists.forEach((list) => {
                const placeholder =
                    list.querySelector('.notify-empty') ||
                    list.querySelector('.qstack-no-notifications') ||
                    list.querySelector('.text-center');
                if (placeholder && placeholder.textContent.toLowerCase().includes('no new')) {
                    placeholder.remove();
                }

                const item = document.createElement('div');
                item.className = 'notify-item';
                item.style.padding = '12px 16px';
                item.style.borderBottom = '1px solid rgba(255,255,255,0.08)';
                item.style.transition = 'all 0.2s ease';
                item.style.cursor = token ? 'pointer' : 'default';

                const titleEl = document.createElement('h4');
                titleEl.style.margin = '0 0 2px 0';
                titleEl.style.fontSize = '14px';
                titleEl.style.fontWeight = '600';
                titleEl.style.color = '#f8fafc';
                titleEl.textContent = data.title;

                const bodyEl = document.createElement('p');
                bodyEl.style.margin = '0';
                bodyEl.style.fontSize = '12px';
                bodyEl.style.color = '#9ca3af';
                bodyEl.textContent = data.body;

                const timeEl = document.createElement('span');
                timeEl.style.marginTop = '4px';
                timeEl.style.display = 'block';
                timeEl.style.fontSize = '10px';
                timeEl.style.color = '#94a3b8';
                timeEl.textContent = new Date(data.created_at || Date.now()).toLocaleTimeString();

                item.appendChild(titleEl);
                item.appendChild(bodyEl);
                item.appendChild(timeEl);

                if (token && data.id) {
                    item.addEventListener('click', () => markAsRead(data.id, item), { once: true });
                }

                list.insertBefore(item, list.firstChild);
            });
        }
    }

    function showToast(data) {
        let container = document.getElementById('notify-toast-container');
        if (!container) {
            container = document.createElement('div');
            container.id = 'notify-toast-container';
            container.style.position = 'fixed';
            container.style.bottom = '24px';
            container.style.right = '24px';
            container.style.zIndex = '99999';
            container.style.display = 'flex';
            container.style.flexDirection = 'column';
            container.style.gap = '12px';
            document.body.appendChild(container);
        }

        const toast = document.createElement('div');
        toast.style.background = 'rgba(30, 41, 59, 0.9)';
        toast.style.backdropFilter = 'blur(12px)';
        toast.style.webkitBackdropFilter = 'blur(12px)';
        toast.style.border = '1px solid rgba(255, 255, 255, 0.1)';
        toast.style.color = '#f8fafc';
        toast.style.padding = '16px 20px';
        toast.style.borderRadius = '12px';
        toast.style.boxShadow = '0 10px 25px -5px rgba(0, 0, 0, 0.4)';
        toast.style.width = '320px';
        toast.style.display = 'flex';
        toast.style.flexDirection = 'column';
        toast.style.gap = '4px';
        toast.style.transform = 'translateY(24px)';
        toast.style.opacity = '0';
        toast.style.transition = 'all 0.35s cubic-bezier(0.16, 1, 0.3, 1)';
        toast.style.fontFamily = 'system-ui, -apple-system, sans-serif';

        const header = document.createElement('div');
        header.style.display = 'flex';
        header.style.justifyContent = 'space-between';
        header.style.alignItems = 'center';

        const title = document.createElement('strong');
        title.style.fontSize = '14px';
        title.style.fontWeight = '600';
        title.style.color = '#818cf8';
        title.textContent = data.title;

        const closeBtn = document.createElement('button');
        closeBtn.innerHTML = '&times;';
        closeBtn.style.background = 'none';
        closeBtn.style.border = 'none';
        closeBtn.style.color = '#94a3b8';
        closeBtn.style.fontSize = '18px';
        closeBtn.style.cursor = 'pointer';
        closeBtn.style.padding = '0';
        closeBtn.style.lineHeight = '1';
        closeBtn.onclick = () => {
            toast.style.transform = 'translateX(120px)';
            toast.style.opacity = '0';
            setTimeout(() => toast.remove(), 350);
        };

        header.appendChild(title);
        header.appendChild(closeBtn);

        const body = document.createElement('p');
        body.style.margin = '0';
        body.style.fontSize = '13px';
        body.style.color = '#e2e8f0';
        body.style.lineHeight = '1.4';
        body.textContent = data.body;

        toast.appendChild(header);
        toast.appendChild(body);
        container.appendChild(toast);

        setTimeout(() => {
            toast.style.transform = 'translateY(0)';
            toast.style.opacity = '1';
        }, 50);

        setTimeout(() => {
            if (toast.parentNode) {
                toast.style.transform = 'translateX(120px)';
                toast.style.opacity = '0';
                setTimeout(() => toast.remove(), 350);
            }
        }, 6000);
    }
})();
