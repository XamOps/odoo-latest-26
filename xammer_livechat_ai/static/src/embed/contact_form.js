/**
 * Contact form shown under the current "Contact Capture (Xammer)" question in the chat window.
 *
 * The visitor can fill in the form or keep answering the questions one by one. On submit the server validates
 * every field with the same rules as the typed answers and stores them; the form then posts a short summary as
 * the visitor's message, which moves the chatbot to its next step exactly like a typed answer.
 */
import { Component, markup, onWillStart, useRef, useState } from "@odoo/owl";
import { Message } from "@mail/core/common/message";
import { rpc } from "@web/core/network/rpc";
import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";

function summaryHtml(fields, values) {
    const p = document.createElement("p");
    fields.forEach((field, index) => {
        if (index) {
            p.appendChild(document.createElement("br"));
        }
        p.appendChild(document.createTextNode(`${field.label}: ${values[field.name] || ""}`));
    });
    return markup(p.outerHTML);
}

export class XammerContactForm extends Component {
    static template = "xammer_livechat_ai.ContactForm";
    static props = ["thread", "message"];

    setup() {
        this.state = useState({
            loaded: false,
            enabled: false,
            fields: [],
            values: {},
            errors: {},
            submitting: false,
            generalError: "",
        });
        this.formRef = useRef("form");
        this.uid = `xm-cf-${this.props.message.id}`.replace(/\W/g, "-");
        onWillStart(() => this.load());
    }

    async load() {
        try {
            const result = await rpc("/xammer_livechat_ai/contact/form", { channel_id: this.props.thread.id });
            this.state.enabled = Boolean(result?.enabled);
            this.state.fields = result?.fields || [];
            this.state.values = Object.fromEntries(this.state.fields.map((f) => [f.name, f.value || ""]));
        } catch {
            this.state.enabled = false; // the typed questions keep working
        }
        this.state.loaded = true;
    }

    fieldId(field) {
        return `${this.uid}-${field.name}`;
    }

    placeholder(field) {
        return {
            name: _t("e.g. Rajesh Kumar"),
            email: _t("you@company.com"),
            phone: _t("+91 98765 43210"),
            company: _t("Acme Technologies"),
            service: _t("e.g. Cloud cost optimisation"),
        }[field.name];
    }

    autocomplete(field) {
        return { name: "name", email: "email", phone: "tel", company: "organization" }[field.name] || "off";
    }

    onInput(field, ev) {
        this.state.values[field.name] = ev.target.value;
        if (this.state.errors[field.name]) {
            delete this.state.errors[field.name];
        }
    }

    async onSubmit(ev) {
        ev.preventDefault();
        if (this.state.submitting) {
            return;
        }
        this.state.submitting = true;
        this.state.generalError = "";
        try {
            const result = await rpc("/xammer_livechat_ai/contact/submit", {
                channel_id: this.props.thread.id,
                values: { ...this.state.values },
            });
            if (result?.ok) {
                this.state.enabled = false;
                await this.props.thread.post(summaryHtml(this.state.fields, result.values || this.state.values));
                return;
            }
            if (result?.closed) {
                this.state.enabled = false;
                return;
            }
            this.state.errors = result?.errors || {};
            const first = this.state.fields.find((f) => this.state.errors[f.name]);
            if (first) {
                // inside the widget's shadow root: search from the form, not the document
                this.formRef.el?.querySelector(`#${this.fieldId(first)}`)?.focus();
            }
        } catch {
            this.state.generalError = _t("Something went wrong. Please answer the questions in the chat instead.");
        } finally {
            this.state.submitting = false;
        }
    }
}

Message.components = { ...Message.components, XammerContactForm };

patch(Message.prototype, {
    /** True on the question message of the current contact capture step, while the chatbot is in charge. */
    get xmShowContactForm() {
        const thread = this.props.message.thread;
        const chatbot = thread?.chatbot;
        const step = chatbot?.currentStep;
        return Boolean(
            step?.step_type === "xammer_contact" &&
                step.message?.eq(this.props.message) &&
                !chatbot.forwarded &&
                !thread.livechat_end_dt
        );
    },
});
