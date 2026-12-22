/** @odoo-module **/
import { registry } from "@web/core/registry";

function check(condition, message) {
    if (!condition) {
        throw new Error(message);
    }
}
const kpi = (title) =>
    [...document.querySelectorAll(".o_xd_widget_kpi")].find((card) =>
        card.querySelector(".o_xd_card_title")?.textContent.trim() === title
    );
const kpiValue = (title) => kpi(title)?.querySelector(".o_xd_kpi_value")?.textContent.trim();
const setDate = (selector, value) => {
    const input = document.querySelector(selector);
    input.value = value;
    input.dispatchEvent(new Event("change", { bubbles: true }));
};

registry.category("web_tour.tours").add("xammer_marketing_dashboard_tour", {
    steps: () => [
        {
            content: "Open the Marketing dashboard",
            trigger: ".o_xd_nav_dashboard",
            run() {
                const button = [...document.querySelectorAll(".o_xd_nav_dashboard")].find((b) =>
                    b.textContent.trim() === "Marketing"
                );
                check(button, "Marketing dashboard expected in the sidebar");
                button.click();
            },
        },
        {
            content: "Open the Overview section",
            trigger: ".o_xd_nav_section",
            run() {
                const section = [...document.querySelectorAll(".o_xd_nav_section")].find((b) =>
                    b.textContent.trim() === "Overview"
                );
                check(section, "Overview section expected");
                section.click();
            },
        },
        {
            content: "The default period (this month) has no lead from 2020",
            trigger: ".o_xd_widget_kpi .o_xd_card_title:contains('New Marketing Leads')",
            run() {
                check(kpiValue("New Marketing Leads") === "0", "New Marketing Leads is 0 this month, got " + kpiValue("New Marketing Leads"));
                check([...document.querySelectorAll(".o_xd_nav_category_title")].some((t) =>
                          t.textContent.includes("Marketing")), "Marketing category in the sidebar");
            },
        },
        {
            content: "Switch to a custom range",
            trigger: ".o_xd_period",
            run: "select custom",
        },
        {
            content: "Start of January 2020",
            trigger: ".o_xd_date_from",
            run() {
                setDate(".o_xd_date_from", "2020-01-01");
            },
        },
        {
            content: "End of January 2020",
            trigger: ".o_xd_date_to",
            run() {
                setDate(".o_xd_date_to", "2020-01-31");
            },
        },
        {
            content: "The KPI now counts the January 2020 lead: the filter changed the data",
            // The previous value (0) is replaced once the new data arrives.
            trigger: ".o_xd_period_label:contains('2020')",
            async run() {
                // The label changes at once; the data follows after the server answers.
                await waitUntil(() => kpiValue("New Marketing Leads") === "1",
                                "New Marketing Leads is 1 in January 2020, got " + kpiValue("New Marketing Leads"));
                check(document.querySelector(".o_xd_period_label").textContent.includes("2020"), "period label");
            },
        },
    ],
});

/** Polls until `condition()` holds (the table reloads asynchronously). */
async function waitUntil(condition, message, timeout = 5000) {
    const started = Date.now();
    while (!condition()) {
        if (Date.now() - started > timeout) {
            throw new Error(message);
        }
        await new Promise((resolve) => setTimeout(resolve, 50));
    }
}
const rows = () => [...document.querySelectorAll(".o_xd_widget_table tbody tr")];
const change = (selector, value) => {
    const element = document.querySelector(selector);
    element.value = value;
    element.dispatchEvent(new Event("change", { bubbles: true }));
};

registry.category("web_tour.tours").add("xammer_marketing_tracking_tour", {
    steps: () => [
        {
            content: "Open the Marketing dashboard",
            trigger: ".o_xd_nav_dashboard",
            run() {
                const button = [...document.querySelectorAll(".o_xd_nav_dashboard")].find((b) =>
                    b.textContent.trim() === "Marketing"
                );
                check(button, "Marketing dashboard expected in the sidebar");
                button.click();
            },
        },
        {
            content: "Overview is the first section and the landing page; Website is marked Coming soon",
            trigger: ".o_xd_nav_section.active",
            run() {
                const sections = [...document.querySelectorAll(".o_xd_nav_section")].map((b) => b.textContent.trim());
                check(sections[0] === "Overview", "first section: " + sections[0]);
                check(document.querySelector(".o_xd_nav_section.active").textContent.trim() === "Overview",
                      "Overview opens first");
                const website = [...document.querySelectorAll(".o_xd_nav_section")].find((b) =>
                    b.textContent.includes("Website"));
                check(website && website.querySelector(".o_xd_badge_soon"), "Website has a Coming soon badge");
            },
        },
        {
            content: "Open Lead Tracking",
            trigger: ".o_xd_nav_section",
            run() {
                [...document.querySelectorAll(".o_xd_nav_section")]
                    .find((b) => b.textContent.trim() === "Lead Tracking")
                    .click();
            },
        },
        {
            content: "Lead Tracking: six KPI cards and the paginated table",
            trigger: ".o_xd_widget_table .o_xd_pager_text:contains('1-20 / 26')",
            run() {
                check(document.querySelector(".o_xd_title").textContent === "Lead Tracking", "section title");
                check(document.querySelectorAll(".o_xd_widget_kpi").length === 6, "6 KPI cards");
                check(kpiValue("Marketing Leads") === "26", "total from CRM, got " + kpiValue("Marketing Leads"));
                check(kpiValue("Website Leads") === "25", "website leads, got " + kpiValue("Website Leads"));
                check(kpiValue("Website Chatbot Leads") === "1", "chatbot leads, got " + kpiValue("Website Chatbot Leads"));
                check(rows().length === 20, "20 rows on the first page");
                const headers = [...document.querySelectorAll(".o_xd_widget_table thead th")].map((th) => th.textContent.trim());
                check(headers.join("|") === "Lead Name|Email|Phone|Lead Source|Created Date|CRM Status|Assigned To|Next Activity|Actions",
                      "columns, got " + headers.join("|"));
                check(document.querySelectorAll(".o_xd_filters select").length === 3, "source, status and assignee filters");
            },
        },
        {
            content: "Odoo's dark mode must not make the title or the filters unreadable",
            trigger: ".o_xd_title",
            run() {
                // What Odoo's dark mode does: light headings, dark light-on-dark form controls.
                const style = document.createElement("style");
                style.textContent = `
                    html body h1, html body h2, html body h3 { color: #fff; }
                    .form-select, .form-control { background-color: #212529; color: #dee2e6; border-color: #495057; }
                    .btn-light { background-color: #2b3035; color: #fff; border-color: #495057; }`;
                document.head.appendChild(style);
                const css = (selector, property) => getComputedStyle(document.querySelector(selector))[property];
                try {
                    check(css(".o_xd_title", "color") === "rgb(13, 17, 23)", "title color: " + css(".o_xd_title", "color"));
                    check(css(".o_xd_card_title", "color") !== "rgb(255, 255, 255)", "card title is not white");
                    check(css(".o_xd_filters select", "color") === "rgb(13, 17, 23)",
                          "select text: " + css(".o_xd_filters select", "color"));
                    check(css(".o_xd_filters select", "backgroundColor") === "rgb(255, 255, 255)",
                          "select background: " + css(".o_xd_filters select", "backgroundColor"));
                    check(css(".o_xd_date_filter select", "color") === "rgb(13, 17, 23)", "period select text");
                    check(css(".o_xd_refresh", "backgroundColor") === "rgb(255, 255, 255)",
                          "refresh background: " + css(".o_xd_refresh", "backgroundColor"));
                    check(css(".o_xd_refresh", "color") === "rgb(13, 17, 23)", "refresh text");
                } finally {
                    style.remove();
                }
            },
        },
        {
            content: "Next page",
            trigger: ".o_xd_pager_next",
            run: "click",
        },
        {
            content: "The last page holds the remaining 6 leads",
            trigger: ".o_xd_pager_text:contains('21-26 / 26')",
            run() {
                check(rows().length === 6, "6 rows on page two");
            },
        },
        {
            content: "Filter by source: website chatbot",
            trigger: "select[name=filter_source]",
            run() {
                const option = [...document.querySelectorAll("select[name=filter_source] option")].find(
                    (o) => o.textContent.trim() === "Website Chatbot");
                check(option, "Website Chatbot is a Marketing source option");
                change("select[name=filter_source]", option.value);
            },
        },
        {
            content: "Cards and table follow the filter",
            trigger: ".o_xd_widget_table .o_xd_table tbody tr:only-child",
            run() {
                check(rows().length === 1, "one chatbot lead");
                check(rows()[0].textContent.includes("Website Chatbot"), "source column says Website Chatbot");
                check(kpiValue("Marketing Leads") === "1", "total follows the filter");
                check(kpiValue("Website Leads") === "0", "website leads follow the filter");
                check(document.querySelector(".o_xd_filters_reset"), "a clear filters button");
            },
        },
        {
            content: "Clear the filters",
            trigger: ".o_xd_filters_reset",
            run: "click",
        },
        {
            content: "Everything is back",
            trigger: ".o_xd_widget_table .o_xd_pager_text:contains('1-20 / 26')",
        },
        {
            content: "Search by email",
            trigger: "input[name=filter_q]",
            run() {
                const input = document.querySelector("input[name=filter_q]");
                input.value = "tour.web@example.test";
                input.dispatchEvent(new Event("input", { bubbles: true }));
            },
        },
        {
            content: "One lead matches, unassigned and without follow-up",
            trigger: ".o_xd_widget_table .o_xd_table tbody tr:only-child",
            run() {
                check(rows()[0].textContent.includes("Tour website lead"), "the searched lead");
                check(rows()[0].textContent.includes("Unassigned"), "unassigned label");
                check(rows()[0].textContent.includes("No follow-up"), "no follow-up indicator");
                check(kpiValue("Unassigned Leads") === "1", "unassigned card follows the search");
            },
        },
        {
            content: "Assign the lead",
            trigger: ".o_xd_row_action[data-action=assign]",
            run: "click",
        },
        {
            content: "Pick a salesperson and save",
            trigger: ".o_xd_assign_dialog .o_xd_assign_user",
            async run() {
                const select = document.querySelector(".o_xd_assign_dialog .o_xd_assign_user");
                check(select.options.length > 1, "users to choose from");
                window.__xdAssignee = select.options[1].textContent.trim();
                select.value = select.options[1].value;
                select.dispatchEvent(new Event("change", { bubbles: true }));
                document.querySelector(".o_xd_assign_save").click();
                await waitUntil(
                    () => rows().length === 1 && rows()[0].textContent.includes(window.__xdAssignee),
                    "the table shows the new assignee"
                );
                await waitUntil(() => kpiValue("Unassigned Leads") === "0", "unassigned card after assigning");
                check(!rows()[0].textContent.includes("Unassigned"), "no unassigned label left");
            },
        },
        {
            content: "Open the original CRM lead",
            trigger: ".o_xd_row_action[data-action=open]",
            run: "click",
        },
        {
            content: "The CRM form of the same lead opens",
            trigger: ".o_form_view .o_field_widget[name=name]",
            async run() {
                const field = () => document.querySelector(".o_form_view .o_field_widget[name=name]");
                const text = () => field().querySelector("input, textarea")?.value || field().textContent;
                await waitUntil(() => text().includes("Tour website lead"), "the lead form of the clicked row");
            },
        },
        {
            content: "Back to the dashboard through the breadcrumb",
            trigger: ".o_breadcrumb .o_back_button, .o_breadcrumb .breadcrumb-item:not(.active)",
            run: "click",
        },
        {
            content: "Select the Marketing dashboard again (the screen restarts on the first dashboard)",
            trigger: ".o_xd_nav_dashboard",
            run() {
                [...document.querySelectorAll(".o_xd_nav_dashboard")]
                    .find((b) => b.textContent.trim() === "Marketing")
                    .click();
            },
        },
        {
            content: "Back to Lead Tracking",
            trigger: ".o_xd_nav_section",
            run() {
                [...document.querySelectorAll(".o_xd_nav_section")]
                    .find((b) => b.textContent.trim() === "Lead Tracking")
                    .click();
            },
        },
        {
            content: "Open the activities of the first lead",
            trigger: ".o_xd_widget_table .o_xd_row_action[data-action=activities]",
            run: "click",
        },
        {
            content: "The activity list of that lead opens",
            trigger: ".o_list_view, .o_view_nocontent",
        },
    ],
});
