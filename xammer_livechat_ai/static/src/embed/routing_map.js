/**
 * Widget embedded on another site (e.g. xammer.com loading the chat from the Odoo server): send the contact form
 * requests to the CORS routes, with the visitor's guest token, like the native Live Chat routes.
 * The map is only read by im_livechat/embed/cors/boot.js; it has no effect on the Odoo website.
 */
import { registry } from "@web/core/registry";

registry
    .category("discuss.routing_map")
    .add("/xammer_livechat_ai/contact/form", "/xammer_livechat_ai/cors/contact/form")
    .add("/xammer_livechat_ai/contact/submit", "/xammer_livechat_ai/cors/contact/submit");
