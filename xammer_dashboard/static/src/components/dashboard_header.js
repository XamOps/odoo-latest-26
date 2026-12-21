/** @odoo-module **/
import { Component } from "@odoo/owl";

/** Title bar: title, description, period, last update. The default slot receives the filters. */
export class XdHeader extends Component {
    static template = "xammer_dashboard.XdHeader";
    static props = {
        title: String,
        subtitle: { type: String, optional: true },
        description: { type: String, optional: true },
        period: { type: String, optional: true },
        updated: { type: Object, optional: true }, // {short, full}
        loading: { type: Boolean, optional: true },
        onRefresh: { type: Function, optional: true },
        slots: { type: Object, optional: true },
    };
}
