/** @odoo-module **/
import { registry } from "@web/core/registry";

function check(condition, message) {
    if (!condition) {
        throw new Error(message);
    }
}
const count = (selector) => document.querySelectorAll(selector).length;

registry.category("web_tour.tours").add("xammer_dashboard_empty_tour", {
    steps: () => [
        {
            content: "A user without any authorized dashboard sees the empty state",
            trigger: ".o_xd .o_xd_state_empty",
            run() {
                check(count(".o_xd_nav") === 0, "no navigation expected");
                check(count(".o_xd_widget") === 0, "no widget expected");
            },
        },
    ],
});
