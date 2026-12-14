/**
 * Applies an AI Chatbot Appearance payload (built by xammer.livechat.appearance._get_appearance_payload) to the
 * host element of the Live Chat shadow root. Only CSS custom properties and data attributes are set; every style
 * rule lives in static/src/embed/appearance.scss. Shared by the visitor widget and the backend live preview.
 */

import { url } from "@web/core/utils/urls";

const APPLIED = Symbol("xmAppliedAppearance");

/**
 * Image paths of the payload are relative to the Odoo server; resolve them against the server origin
 * (session.origin is the Odoo server on external sites). Data URIs (preview) are kept as they are.
 */
export function resolveImages(payload) {
    if (!payload?.images) {
        return payload;
    }
    const images = {};
    for (const [key, value] of Object.entries(payload.images)) {
        images[key] = typeof value === "string" && value.startsWith("/") ? url(value) : value;
    }
    return { ...payload, images };
}

const cssUrl = (value) => (value ? `url(${JSON.stringify(value)})` : "none");

/**
 * @param {HTMLElement} host
 * @param {Object|null|undefined} payload
 */
export function applyAppearance(host, payload) {
    if (!host) {
        return;
    }
    const previous = host[APPLIED] || { vars: [], attrs: [] };
    for (const name of previous.vars) {
        host.style.removeProperty(name);
    }
    for (const name of previous.attrs) {
        host.removeAttribute(name);
    }
    if (!payload) {
        host[APPLIED] = undefined;
        return;
    }
    const vars = { ...payload.vars, "--xm-chat-bg-img": cssUrl(payload.images?.chat_bg) };
    for (const [name, value] of Object.entries(vars)) {
        if (name.startsWith("--xm-") && value !== undefined && value !== null && value !== false) {
            host.style.setProperty(name, String(value));
        }
    }
    for (const [name, value] of Object.entries(payload.attrs || {})) {
        if (name.startsWith("data-xm-")) {
            host.setAttribute(name, String(value));
        }
    }
    host[APPLIED] = { vars: Object.keys(vars), attrs: Object.keys(payload.attrs || {}) };
}

export function prefersReducedMotion() {
    return Boolean(window.matchMedia?.("(prefers-reduced-motion: reduce)").matches);
}
