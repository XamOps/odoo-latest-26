/** @odoo-module **/
import { Component } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { XdEmptyState, XdErrorState } from "./states";

/**
 * Card around one widget. Picks the body component from the "xammer_dashboard.widgets"
 * registry, so a new widget type is added by registering a component, not by editing this one.
 * Entries: {component, span}. Payload keys are documented in models/provider.py.
 */
export class XdWidgetCard extends Component {
    static template = "xammer_dashboard.XdWidgetCard";
    static components = { XdEmptyState, XdErrorState };
    static props = { widget: Object };

    get definition() {
        const widgets = registry.category("xammer_dashboard.widgets");
        return widgets.contains(this.props.widget.widget_type)
            ? widgets.get(this.props.widget.widget_type)
            : null;
    }
    get spanClass() {
        return `o_xd_span_${this.definition?.span || "table"}`;
    }
    get isSample() {
        return Boolean(this.props.widget.data?.is_sample);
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
