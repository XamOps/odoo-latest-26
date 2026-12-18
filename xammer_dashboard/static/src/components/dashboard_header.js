/** @odoo-module **/
import { Component } from "@odoo/owl";

/** Title bar. The default slot receives the filters. */
export class XdHeader extends Component {
    static template = "xammer_dashboard.XdHeader";
    static props = {
        title: String,
        subtitle: { type: String, optional: true },
        description: { type: String, optional: true },
        loading: { type: Boolean, optional: true },
        onRefresh: { type: Function, optional: true },
        slots: { type: Object, optional: true },
    };
}
