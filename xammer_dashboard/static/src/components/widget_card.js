/** @odoo-module **/
import { Component } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { recordsAction } from "../core/utils";
import { XdEmptyState, XdErrorState } from "./states";

/**
 * Card around one widget. Picks the body component from the "xammer_dashboard.widgets"
 * registry, so a new widget type is added by registering a component, not by editing this one.
 * Entries: {component, span}. Payload keys are documented in models/provider.py.
 */
export class XdWidgetCard extends Component {
    static template = "xammer_dashboard.XdWidgetCard";
    static components = { XdEmptyState, XdErrorState };
    static props = {
        widget: Object,
        params: { type: Object, optional: true },
        setParams: { type: Function, optional: true },
        reload: { type: Function, optional: true },
    };

    setup() {
        this.action = useService("action");
    }

    /** KPI cards open the records they count, when the provider sends them. */
    get recordsLink() {
        const { widget_type, data, error } = this.props.widget;
        return widget_type === "kpi" && !error && data?.records ? data.records : null;
    }

    openRecords() {
        if (this.recordsLink) {
            return this.action.doAction(recordsAction(this.recordsLink));
        }
    }

    onKeydown(ev) {
        if (this.recordsLink && (ev.key === "Enter" || ev.key === " ")) {
            ev.preventDefault();
            this.openRecords();
        }
    }

    get definition() {
        const widgets = registry.category("xammer_dashboard.widgets");
        return widgets.contains(this.props.widget.widget_type)
            ? widgets.get(this.props.widget.widget_type)
            : null;
    }
    get spanClass() {
        const { width } = this.props.widget;
        if (width && width !== "auto") {
            return `o_xd_span_${width}`;
        }
        return `o_xd_span_${this.definition?.span || "table"}`;
    }
    get errorTitle() {
        return {
            access: _t("Access restricted"),
            config: _t("Not configured"),
        }[this.props.widget.error_code] || _t("Unavailable");
    }
    get errorIcon() {
        return { access: "fa-lock", config: "fa-cog" }[this.props.widget.error_code] || "fa-exclamation-triangle";
    }
    get isEmpty() {
        const { data } = this.props.widget;
        if (!data) {
            return true;
        }
        if (data.rows) {
            return !data.rows.length;
        }
        if (data.datasets) {
            return !data.labels?.length || !data.datasets.length;
        }
        return data.value === undefined || data.value === null || data.value === "";
    }
}
