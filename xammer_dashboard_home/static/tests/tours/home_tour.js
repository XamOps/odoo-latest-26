/** @odoo-module **/
import { registry } from "@web/core/registry";

const APP = '.o_app[data-menu-xmlid="spreadsheet_dashboard.spreadsheet_dashboard_menu_root"]';

function check(condition, message) {
    if (!condition) {
        throw new Error(message);
    }
}
const text = (selector) => document.querySelector(selector)?.textContent.trim() || "";
const names = (selector) => [...document.querySelectorAll(selector)].map((el) => el.textContent.trim());

const APP_ITEM = '[data-menu-xmlid="spreadsheet_dashboard.spreadsheet_dashboard_menu_root"]';

/** Opens the applications menu (Community dropdown) when there is one, then clicks the icon. */
function iconSteps() {
    return [
        {
            content: "Open the applications menu",
            trigger: ".o_navbar_apps_menu .dropdown-toggle, .o_home_menu .o_app",
            run() {
                const toggler = document.querySelector(".o_navbar_apps_menu .dropdown-toggle");
                toggler?.click();
            },
        },
        {
            content: "Click the existing Dashboards application icon",
            trigger: `.o_app${APP_ITEM}, .o_navbar_apps_menu ${APP_ITEM}, .dropdown-menu ${APP_ITEM}`,
            run() {
                const apps = [...document.querySelectorAll(".o_app, .o_navbar_apps_menu .dropdown-item")];
                const dashboards = apps.filter((app) => app.textContent.trim() === "Dashboards");
                check(dashboards.length === 1, "exactly one Dashboards icon, found " + dashboards.length);
                document.querySelector(`${APP_ITEM}`).click();
            },
        },
    ];
}

function landsOn(dashboard, others) {
    return [
        ...iconSteps(),
        {
            content: `The ${dashboard} dashboard opens directly`,
            trigger: `.o_xd .o_xd_nav_dashboard.active:contains('${dashboard}')`,
            run() {
                const listed = names(".o_xd_nav_dashboard");
                check(listed.length >= 1, "the sidebar lists the user's dashboards");
                for (const other of others) {
                    check(!listed.some((name) => name.includes(other)), `${other} must not be listed`);
                }
                check(!document.querySelector(".o_spreadsheet_dashboard_action"), "not the native dashboards");
            },
        },
    ];
}

registry.category("web_tour.tours").add("xammer_home_marketing_tour", {
    steps: () => landsOn("Marketing", ["Sales", "Unassigned dashboard"]),
});

registry.category("web_tour.tours").add("xammer_home_sales_tour", {
    steps: () => landsOn("Sales", ["Marketing", "Unassigned dashboard"]),
});

registry.category("web_tour.tours").add("xammer_home_native_tour", {
    steps: () => [
        ...iconSteps(),
        {
            content: "A user with no Xammer dashboard gets the native Odoo dashboards",
            trigger: ".o_spreadsheet_dashboard_action",
            run() {
                check(!document.querySelector(".o_xd"), "no Xammer dashboard for this user");
                check(!names(".o_menu_sections .dropdown-item, .o_menu_sections a, .o_menu_sections button")
                    .some((name) => name.includes("Department Dashboards")), "no Xammer entry in the menu");
            },
        },
    ],
});

registry.category("web_tour.tours").add("xammer_home_admin_tour", {
    steps: () => [
        ...iconSteps(),
        {
            content: "An administrator lands on the dashboards and can switch between all of them",
            trigger: ".o_xd .o_xd_nav_dashboard",
            run() {
                const listed = names(".o_xd_nav_dashboard");
                for (const name of ["Marketing", "Sales", "Unassigned dashboard"]) {
                    check(listed.some((n) => n.includes(name)), `${name} listed for the administrator: ${listed}`);
                }
            },
        },
        {
            content: "The app's top menu keeps the native Dashboards entry and adds ours",
            trigger: ".o_menu_sections",
            run() {
                const entries = names(".o_menu_sections .o_nav_entry, .o_menu_sections a, .o_menu_sections button");
                check(entries.includes("Dashboards"), "native Dashboards entry kept: " + entries);
                check(entries.includes("Department Dashboards"), "Department Dashboards entry: " + entries);
            },
        },
        {
            content: "The native Dashboards entry still opens the native dashboards",
            trigger: ".o_menu_sections",
            run() {
                const native = [...document.querySelectorAll(".o_menu_sections .o_nav_entry, .o_menu_sections a, .o_menu_sections button")]
                    .find((el) => el.textContent.trim() === "Dashboards");
                native.click();
            },
        },
        {
            content: "Native dashboards are displayed",
            trigger: ".o_spreadsheet_dashboard_action",
        },
    ],
});
