/** @odoo-module **/
import { registry } from "@web/core/registry";

function check(condition, message) {
    if (!condition) {
        throw new Error(message);
    }
}
const count = (selector) => document.querySelectorAll(selector).length;

registry.category("web_tour.tours").add("xammer_dashboard_tour", {
    steps: () => [
        {
            content: "The sample dashboard renders its overview section",
            trigger: ".o_xd .o_xd_widget_kpi",
            run() {
                check(count(".o_xd_widget_kpi") === 4, "4 KPI cards expected");
                check(count(".o_xd_widget_chart") === 2, "2 charts expected");
                check(count(".o_xd_badge_sample") === 6, "every widget is labelled as sample data");
            },
        },
        {
            content: "Both charts draw a canvas",
            trigger: ".o_xd_widget_chart canvas",
            run() {
                check(count(".o_xd_widget_chart canvas") === 2, "2 canvases expected");
            },
        },
        {
            content: "The nav lists the sections of the selected dashboard",
            trigger: ".o_xd_nav_section.active",
        },
        {
            content: "Open the details section",
            trigger: ".o_xd_nav_section:not(.active)",
            run: "click",
        },
        {
            content: "The data table renders its rows",
            trigger: ".o_xd_widget_table .o_xd_table tbody tr",
            run() {
                check(count(".o_xd_widget_table tbody tr") === 4, "4 table rows expected");
            },
        },
        {
            content: "Sort the table",
            trigger: ".o_xd_table th .o_xd_sort",
            run: "click",
        },
        {
            content: "Switch the date filter to a custom range",
            trigger: ".o_xd_period",
            run: "select custom",
        },
        {
            content: "The custom date inputs appear",
            trigger: ".o_xd_date_from",
            run() {
                check(count(".o_xd_date_to") === 1, "end date input expected");
            },
        },
        {
            content: "A reversed range is rejected on the client",
            trigger: ".o_xd_date_to",
            run() {
                // The default range ends today, so an end date in 2000 is before the start date.
                this.anchor.value = "2000-01-01";
                this.anchor.dispatchEvent(new Event("change", { bubbles: true }));
            },
        },
        {
            content: "The validation message is shown",
            trigger: ".o_xd_date_invalid",
        },
    ],
});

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
