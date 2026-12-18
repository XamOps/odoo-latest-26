/** @odoo-module **/
import { Component } from "@odoo/owl";

/** Sidebar: dashboards, with the sections of the selected dashboard nested below it. */
export class XdNav extends Component {
    static template = "xammer_dashboard.XdNav";
    static props = {
        dashboards: Array,
        dashboardId: [Number, { value: false }],
        sectionId: [Number, { value: false }],
        onSelect: Function, // (dashboardId, sectionId)
    };
}
