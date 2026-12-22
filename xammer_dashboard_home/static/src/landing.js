/** @odoo-module **/
import { registry } from "@web/core/registry";

/**
 * Client action behind the Dashboards application icon. The decision is made on the server
 * (xammer.dashboard.get_landing_action, with the user's own rights); Odoo then opens whatever
 * action it returns: a Xammer dashboard, or the native Odoo dashboards.
 */
registry.category("actions").add("xammer_dashboard_home.landing", async (env) => {
    return env.services.orm.call("xammer.dashboard", "get_landing_action", []);
});
