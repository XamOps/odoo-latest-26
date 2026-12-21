/** @odoo-module **/
import { Component } from "@odoo/owl";

/** Nothing to show. Optional action button. */
export class XdEmptyState extends Component {
    static template = "xammer_dashboard.XdEmptyState";
    static props = {
        title: String,
        message: { type: String, optional: true },
        icon: { type: String, optional: true },
        compact: { type: Boolean, optional: true },
    };
    static defaultProps = { icon: "fa-inbox" };
}

/** Data is being fetched. */
export class XdLoadingState extends Component {
    static template = "xammer_dashboard.XdLoadingState";
    static props = {
        label: { type: String, optional: true },
        compact: { type: Boolean, optional: true },
    };
}

/** Something failed. The retry button is shown when onRetry is given. */
export class XdErrorState extends Component {
    static template = "xammer_dashboard.XdErrorState";
    static props = {
        message: String,
        title: { type: String, optional: true },
        icon: { type: String, optional: true },
        onRetry: { type: Function, optional: true },
        compact: { type: Boolean, optional: true },
    };
}
