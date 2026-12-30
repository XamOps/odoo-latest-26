import { registry } from "@web/core/registry";

// Sends a test notification from the bell and checks it appears in real time (bus), without reload.
registry.category("web_tour.tours").add("xammer_notification_bell", {
    steps: () => [
        { trigger: ".o-xammer-notif-bell", run: "click" },
        { trigger: ".o-xammer-notif-panel button:contains(Send test)", run: "click" },
        { trigger: ".o-xammer-notif-counter:contains(1)" },
        { trigger: ".o_notification:contains(Test notification)" },
        { trigger: ".o-xammer-notif-item.o-unread:contains(Test notification)" },
        { trigger: ".o-xammer-notif-panel button:contains(Mark all as read)", run: "click" },
        { trigger: ".o-xammer-notif-item:not(.o-unread):contains(Test notification)" },
    ],
});
