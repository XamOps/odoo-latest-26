import { Component, onWillStart, onWillUnmount, useState } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { useDropdownState } from "@web/core/dropdown/dropdown_hooks";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { deserializeDateTime } from "@web/core/l10n/dates";

const MAX_ITEMS = 15;
const SOUND_MIN_INTERVAL = 3000; // ms between two sounds
const RECENT_WINDOW = 15000; // ms: a push for an event the tab has just shown is suppressed
const SOUNDS = {
    normal: "/mail/static/src/audio/new-message.mp3",
    important: "/mail/static/src/audio/ting.mp3",
    urgent: "/mail/static/src/audio/ting.mp3",
};
const TOAST_TYPE = { normal: "info", important: "warning", urgent: "danger" };

function isFocused() {
    return document.visibilityState === "visible" && document.hasFocus();
}

export class XammerNotificationBell extends Component {
    static components = { Dropdown };
    static props = [];
    static template = "xammer_notification_center.NotificationBell";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.toast = useService("notification");
        this.bus = useService("bus_service");
        this.permission = useState(useService("mail.notification.permission"));
        this.dropdown = useDropdownState();
        this.state = useState({ items: [], unread: 0, prefs: {}, pushActive: false });
        this.recent = new Map();
        this.lastSound = 0;

        this.onBusNotification = (payload) => this.onNew(payload);
        this.onSwMessage = (ev) => this.onServiceWorkerMessage(ev);
        onWillStart(async () => {
            await this.load();
            this.state.pushActive = await this.hasPushSubscription();
        });
        this.bus.subscribe("xammer.notification/new", this.onBusNotification);
        browser.navigator.serviceWorker?.addEventListener("message", this.onSwMessage);
        onWillUnmount(() => {
            this.bus.unsubscribe("xammer.notification/new", this.onBusNotification);
            browser.navigator.serviceWorker?.removeEventListener("message", this.onSwMessage);
        });
    }

    // ------------------------------------------------------------------ data
    async load() {
        const data = await this.orm.call("xammer.notification", "xammer_systray_data", []);
        this.state.items = data.notifications;
        this.state.unread = data.unread;
        this.state.prefs = data.prefs;
    }

    async hasPushSubscription() {
        try {
            const registration = await browser.navigator.serviceWorker?.getRegistration();
            return Boolean(await registration?.pushManager?.getSubscription());
        } catch {
            return false;
        }
    }

    get permissionState() {
        return this.permission.permission;
    }

    formatDate(value) {
        return value ? deserializeDateTime(value).toRelative() : "";
    }

    // ------------------------------------------------------------------ incoming
    onNew(payload) {
        this.state.items = [payload, ...this.state.items.filter((n) => n.id !== payload.id)].slice(0, MAX_ITEMS);
        this.state.unread += 1;
        if (payload.res_model) {
            this.recent.set(`${payload.res_model}:${payload.res_id}`, Date.now());
        }
        if (payload.quiet) {
            return; // quiet hours, working hours or Do Not Disturb: bell only
        }
        if (isFocused()) {
            this.showToast(payload);
        } else if (this.canShowDesktop() && !this.state.pushActive) {
            // No Web Push on this browser: show the desktop notification from the page itself.
            this.showDesktop(payload);
        }
        this.playSound(payload.priority);
    }

    canShowDesktop() {
        return this.state.prefs.desktop && browser.Notification?.permission === "granted";
    }

    showToast(payload) {
        const close = this.toast.add(payload.message || payload.sender || "", {
            title: payload.title,
            type: TOAST_TYPE[payload.priority] || "info",
            sticky: payload.priority === "urgent",
            buttons: payload.res_model
                ? [{ name: _t("Open"), primary: true, onClick: () => { close(); this.open(payload); } }]
                : [],
        });
    }

    showDesktop(payload) {
        try {
            const notification = new browser.Notification(payload.title, {
                body: payload.message || "",
                tag: `xammer-notification-${payload.id}`,
                icon: "/web/static/img/odoo-icon-192x192.png",
                requireInteraction: payload.priority === "urgent",
            });
            notification.onclick = () => {
                window.focus();
                notification.close();
                this.open(payload);
            };
        } catch {
            // some browsers only allow notifications from a service worker: ignore
        }
    }

    playSound(priority) {
        if (!this.state.prefs.sound || Date.now() - this.lastSound < SOUND_MIN_INTERVAL) {
            return;
        }
        this.lastSound = Date.now();
        const audio = new Audio(SOUNDS[priority] || SOUNDS.normal);
        audio.volume = 0.6;
        // Browsers block audio until the user has interacted with the page: fail silently.
        audio.play().catch(() => {});
    }

    /** The service worker asks open tabs whether to show a push; skip it if this tab just showed it. */
    onServiceWorkerMessage({ data = {} }) {
        if (data.type !== "notification-display-request") {
            return;
        }
        const { correlationId, model, res_id } = data.payload || {};
        const seenAt = this.recent.get(`${model}:${res_id}`);
        if (isFocused() && seenAt && Date.now() - seenAt < RECENT_WINDOW) {
            browser.navigator.serviceWorker.controller?.postMessage({
                type: "notification-display-response",
                payload: { correlationId },
            });
        }
    }

    // ------------------------------------------------------------------ actions
    async onBeforeOpen() {
        await this.load();
    }

    async enableDesktop() {
        await this.permission.requestPermission();
        // Odoo subscribes this browser to Web Push once the permission is granted.
        browser.setTimeout(async () => (this.state.pushActive = await this.hasPushSubscription()), 3000);
    }

    async markRead(item) {
        if (!item.is_read) {
            await this.orm.call("xammer.notification", "action_mark_read", [[item.id]]);
            item.is_read = true;
            this.state.unread = Math.max(0, this.state.unread - 1);
        }
    }

    async markAllRead() {
        await this.orm.call("xammer.notification", "action_mark_all_read", []);
        this.state.items.forEach((item) => (item.is_read = true));
        this.state.unread = 0;
    }

    async clear(item) {
        await this.orm.call("xammer.notification", "action_clear", [[item.id]]);
        if (!item.is_read) {
            this.state.unread = Math.max(0, this.state.unread - 1);
        }
        this.state.items = this.state.items.filter((n) => n.id !== item.id);
    }

    async open(item) {
        this.dropdown.close();
        await this.markRead(item);
        if (item.res_model && item.res_id) {
            // Opening goes through the normal form view: record rules still apply.
            await this.action.doAction({
                type: "ir.actions.act_window",
                res_model: item.res_model,
                res_id: item.res_id,
                views: [[false, "form"]],
            });
        }
    }

    async openHistory() {
        this.dropdown.close();
        await this.action.doAction("xammer_notification_center.xammer_notification_action");
    }

    async openPreferences() {
        this.dropdown.close();
        const action = await this.orm.call("res.users", "action_get", []);
        await this.action.doAction(action);
    }

    async sendTest() {
        await this.orm.call("xammer.notification", "xammer_send_test", []);
    }
}

registry.category("systray").add(
    "xammer_notification_center.NotificationBell",
    { Component: XammerNotificationBell },
    { sequence: 26 }
);
