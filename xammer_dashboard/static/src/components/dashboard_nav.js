/** @odoo-module **/
import { Component } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";

/**
 * Sidebar. Dashboards are grouped under their category; the sections of the selected
 * dashboard are nested below it. It can collapse to an icon rail.
 */
export class XdNav extends Component {
    static template = "xammer_dashboard.XdNav";
    static props = {
        dashboards: Array,
        dashboardId: [Number, { value: false }],
        sectionId: [Number, { value: false }],
        collapsed: Boolean,
        onSelect: Function, // (dashboardId, sectionId)
        onToggle: Function,
    };

    /** [{name, dashboards: [...]}] in the order dashboards come from the server. */
    get categories() {
        const groups = new Map();
        for (const dashboard of this.props.dashboards) {
            const name = dashboard.category || _t("Dashboards");
            if (!groups.has(name)) {
                groups.set(name, { name, dashboards: [] });
            }
            groups.get(name).dashboards.push(dashboard);
        }
        return [...groups.values()];
    }
}
