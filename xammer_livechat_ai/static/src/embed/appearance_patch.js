/**
 * AI Chatbot Appearance on the visitor widget. The theme payload comes with the channel options
 * (im_livechat.channel._get_channel_infos); without a theme every patch falls back to the native behaviour.
 */
import { LivechatButton } from "@im_livechat/embed/common/livechat_button";
import { ChatHub } from "@mail/core/common/chat_hub";
import { ChatWindow } from "@mail/core/common/chat_window";
import { Composer } from "@mail/core/common/composer";
import { Message } from "@mail/core/common/message";
import { onMounted, useRef } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { session } from "@web/session";
import {
    applyAppearance,
    prefersReducedMotion,
    resolveImages,
} from "@xammer_livechat_ai/appearance/apply_appearance";

let resolved;
/** @returns {Object|undefined} the theme of the channel, image URLs resolved against the Odoo server */
export function getXammerAppearance() {
    const raw = session.livechatData?.options?.xammer_appearance;
    if (!raw) {
        return undefined;
    }
    if (resolved?.raw !== raw) {
        resolved = { raw, value: resolveImages(raw) };
    }
    return resolved.value;
}

/**
 * Shadow hosts of the Live Chat widget. The website boot passes the host id as env.rootId; the external-site boot
 * (and some Odoo editions) do not, so the widget roots created by boot_helpers.makeRoot are found by class too.
 */
function getLivechatHosts(env) {
    const byId = env.rootId && document.getElementById(env.rootId);
    return byId ? [byId] : [...document.querySelectorAll(".o-livechat-root")];
}

patch(ChatHub.prototype, {
    setup() {
        super.setup(...arguments);
        const appearance = getXammerAppearance();
        if (appearance) {
            const apply = () => getLivechatHosts(this.env).forEach((host) => applyAppearance(host, appearance));
            apply(); // before the first paint when the host already exists
            onMounted(apply); // external boot: the host is certain to exist once mounted
        }
    },
});

patch(LivechatButton.prototype, {
    get xmAppearance() {
        return getXammerAppearance();
    },
    get xmAriaLabel() {
        return this.xmAppearance ? _t("Open the chat") : undefined;
    },
    get xmIconClass() {
        return this.xmAppearance?.launcher_icon || "fa-commenting";
    },
    get xmIconUrl() {
        return this.xmAppearance?.images?.launcher_icon || false;
    },
    get xmNotificationText() {
        return this.xmAppearance?.texts?.welcome_text || this.livechatService.options.button_text;
    },
    get xmShowNotification() {
        const mode = this.xmAppearance?.flags?.notification_mode;
        if (mode === "always") {
            return Boolean(this.xmNotificationText);
        }
        if (mode === "never") {
            return false;
        }
        return this.store.livechat_rule?.action === "display_button_and_text";
    },
});

patch(ChatWindow.prototype, {
    setup() {
        super.setup(...arguments);
        this.xmRootRef = useRef("xmRoot");
    },
    get xmAppearance() {
        return getXammerAppearance();
    },
    /** Branded header while the chatbot answers; after a handover the operator's name and picture are kept. */
    get xmBranded() {
        return Boolean(this.xmAppearance && this.thread?.chatbot && !this.thread.chatbot.forwarded);
    },
    get xmHeaderLogo() {
        return (this.xmBranded && this.xmAppearance.images?.logo) || false;
    },
    get xmShowHeaderAvatar() {
        return !this.xmAppearance || this.xmAppearance.flags?.header_show_logo !== false;
    },
    get xmSubtitle() {
        const texts = this.xmAppearance?.texts || {};
        const showStatus = this.xmAppearance?.flags?.show_status;
        return [showStatus ? texts.status_text : "", texts.subtitle].filter(Boolean).join(" · ");
    },
    /**
     * Plays the closing animation, then runs the native close. Returns a promise resolved once the native close is
     * done: native callers await it (e.g. "New Session" closes the window before opening a new conversation).
     */
    close(options) {
        const duration = this.xmAppearance?.close_ms || 0;
        const el = this.xmRootRef?.el;
        if (!duration || !el || prefersReducedMotion()) {
            return super.close(...arguments);
        }
        if (this.xmClosing) {
            return this.xmClosing;
        }
        el.classList.add("o-xm-closing");
        this.xmClosing = new Promise((resolve) => setTimeout(resolve, duration))
            .then(() => super.close(options))
            .finally(() => {
                // The native close may keep the window (feedback panel): make it visible again.
                this.xmClosing = undefined;
                el.classList.remove("o-xm-closing");
            });
        return this.xmClosing;
    },
});

patch(Message.prototype, {
    get authorAvatarUrl() {
        const avatar = getXammerAppearance()?.images?.ai_avatar;
        const botPartner = this.message.thread?.chatbot?.script?.operator_partner_id;
        if (avatar && botPartner && this.message.author?.eq?.(botPartner)) {
            return avatar;
        }
        return super.authorAvatarUrl;
    },
});

patch(Composer.prototype, {
    get placeholder() {
        const placeholder = getXammerAppearance()?.texts?.input_placeholder;
        if (placeholder && !this.props.placeholder && this.thread?.channel_type === "livechat") {
            return placeholder;
        }
        return super.placeholder;
    },
});
