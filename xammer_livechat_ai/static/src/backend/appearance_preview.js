/**
 * Live preview of an AI Chatbot Appearance in its form view.
 *
 * The preview renders a copy of the widget DOM inside a shadow root that loads the real widget stylesheet
 * (/im_livechat/assets_embed.css, which includes static/src/embed/appearance.scss) and receives the same payload
 * as the website (field preview_payload, recomputed by the server on every change). What is shown is therefore
 * produced by the same CSS variables and rules as the visitor widget.
 */
import { Component, onMounted, onWillUnmount, useEffect, useRef, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { renderToElement } from "@web/core/utils/render";
import { url } from "@web/core/utils/urls";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
import { applyAppearance } from "@xammer_livechat_ai/appearance/apply_appearance";

const DEVICES = {
    desktop: { width: 0, height: 0 }, // computed from the window size
    tablet: { width: 768, height: 900 },
    mobile: { width: 375, height: 700 },
};

const px = (value, fallback) => parseInt(value, 10) || fallback;

export class AppearancePreview extends Component {
    static template = "xammer_livechat_ai.AppearancePreview";
    static props = { ...standardFieldProps };

    setup() {
        this.hostRef = useRef("host");
        this.wrapperRef = useRef("wrapper");
        this.state = useState({ device: "desktop", scene: "chat", available: 0 });
        this.devices = [
            { id: "desktop", label: _t("Desktop"), icon: "fa-desktop" },
            { id: "tablet", label: _t("Tablet"), icon: "fa-tablet" },
            { id: "mobile", label: _t("Mobile"), icon: "fa-mobile" },
        ];
        this.scenes = [
            { id: "chat", label: _t("Conversation") },
            { id: "form", label: _t("Form") },
            { id: "closed", label: _t("Launcher") },
        ];
        onMounted(() => {
            this.shadow = this.hostRef.el.attachShadow({ mode: "open" });
            const link = document.createElement("link");
            link.rel = "stylesheet";
            link.href = url("/im_livechat/assets_embed.css");
            this.container = document.createElement("div");
            this.shadow.append(link, this.container);
            this.resizeObserver = new ResizeObserver(() => {
                this.state.available = this.wrapperRef.el?.clientWidth || 0;
            });
            this.resizeObserver.observe(this.wrapperRef.el);
            this.renderPreview();
        });
        onWillUnmount(() => this.resizeObserver?.disconnect());
        useEffect(
            () => this.renderPreview(),
            () => [this.payload, this.state.device, this.state.scene]
        );
    }

    get payload() {
        return this.props.record.data[this.props.name] || null;
    }

    get frameSize() {
        const vars = this.payload?.vars || {};
        if (this.state.device !== "desktop") {
            return DEVICES[this.state.device];
        }
        const windowWidth = px(vars["--xm-window-width"], 380);
        const windowHeight = px(vars["--xm-window-height"], 600);
        const launcher = px(vars["--xm-launcher-size"], 56) + px(vars["--xm-launcher-offset-x"], 25);
        return { width: windowWidth + launcher + 60, height: windowHeight + 40 };
    }

    get scale() {
        const available = this.state.available || this.frameSize.width;
        return Math.min(1, available / this.frameSize.width);
    }

    get frameStyle() {
        const { width, height } = this.frameSize;
        return `width: ${width}px; height: ${height}px; transform: scale(${this.scale});`;
    }

    get stageStyle() {
        return `height: ${Math.ceil(this.frameSize.height * this.scale)}px;`;
    }

    setDevice(device) {
        this.state.device = device;
    }

    setScene(scene) {
        this.state.scene = scene;
    }

    renderPreview() {
        if (!this.shadow) {
            return;
        }
        const payload = this.payload;
        applyAppearance(this.hostRef.el, payload);
        if (!payload) {
            this.container.replaceChildren();
            return;
        }
        const texts = payload.texts || {};
        const subtitle = [payload.flags?.show_status ? texts.status_text : "", texts.subtitle]
            .filter(Boolean)
            .join(" · ");
        this.container.replaceChildren(
            renderToElement("xammer_livechat_ai.AppearancePreviewWidget", {
                p: payload,
                scene: this.state.scene,
                device: this.state.device,
                subtitle,
                defaultAvatar: url("/xammer_livechat_ai/static/img/xammer_mark.png"),
                visitorAvatar: url("/mail/static/src/img/smiley/avatar.jpg"),
            })
        );
    }
}

export const appearancePreview = {
    component: AppearancePreview,
    supportedTypes: ["json"],
};

registry.category("fields").add("xammer_appearance_preview", appearancePreview);
