import { beforeEach, describe, expect, test } from "@odoo/hoot";
import { click, queryAll, queryAllTexts, queryFirst, queryText } from "@odoo/hoot-dom";
import { animationFrame } from "@odoo/hoot-mock";
import { contains, getService, makeMockEnv, makeServerError, mountWithCleanup, onRpc, patchWithCleanup } from "@web/../tests/web_test_helpers";
import { user } from "@web/core/user";
import { defineMailModels } from "@mail/../tests/mail_test_helpers";

import { CrmProDashboard } from "@crm_dashboard_landing/dashboard/crm_pro_dashboard";
import { chartLib, periodRange } from "@crm_dashboard_landing/dashboard/utils";

describe.current.tags("desktop");
defineMailModels();

const EMPTY_CHART = { labels: [], datasets: [] };

function payload({ won = 3 } = {}) {
    const kpi = (value, domain = [["type", "=", "opportunity"]]) => ({ value, domain });
    return {
        range: { date_from: "2026-01-01", date_to: "2026-12-31" },
        currency_id: 1,
        kpis: {
            total_leads: kpi(12), new_leads: kpi(5), opportunities: kpi(9),
            won: kpi(won, [["won_status", "=", "won"]]), lost: { value: 1, domain: [["won_status", "=", "lost"]], context: { active_test: false } },
            expected_revenue: kpi(15000), won_revenue: kpi(4200), conversion_rate: kpi(75),
        },
        charts: {
            opportunities_by_stage: { labels: ["New", "Qualified"], datasets: [
                { key: "count", label: "Count", data: [2, 4] }, { key: "revenue", label: "Revenue", data: [100, 900] }] },
            monthly_leads: { labels: ["Jan 2026"], datasets: [{ key: "leads", label: "Created", data: [7] }] },
            won_lost: EMPTY_CHART, revenue_trend: EMPTY_CHART, salesperson_performance: EMPTY_CHART,
            team_performance: EMPTY_CHART, lead_sources: EMPTY_CHART, leads_by_stage: EMPTY_CHART,
            activity_status: { labels: ["Overdue", "Today", "Planned"], datasets: [{ key: "activities", label: "Activities", data: [1, 2, 3] }] },
        },
        tables: {
            recent_leads: [],
            recent_opportunities: [
                { id: 11, name: "Big Deal", customer: "Acme", stage: "Qualified", salesperson: "Mitchell", expected_revenue: 900, probability: 50 },
                { id: 12, name: "Small Deal", customer: "Beta", stage: "New", salesperson: "Mitchell", expected_revenue: 100, probability: 10 },
            ],
            recent_won: [], upcoming_activities: [], sales_teams: [],
            top_salespersons: [{ id: 7, name: "Mitchell", won_count: 3, lost_count: 1, win_rate: 75, won_revenue: 4200, open_count: 2, pipeline_revenue: 1000 }],
        },
        options: { teams: [{ id: 1, name: "Sales" }], users: [{ id: 7, name: "Mitchell" }] },
    };
}

let calls;
let actions;
let failRpc;

async function mountDashboard({ groups = [] } = {}) {
    patchWithCleanup(user, { hasGroup: async (group) => groups.includes(group) });
    patchWithCleanup(chartLib, { load: async () => true });
    const env = await makeMockEnv();
    patchWithCleanup(getService("action"), {
        doAction(action) {
            actions.push(action);
        },
    });
    await mountWithCleanup(CrmProDashboard, { env, props: {} });
    await animationFrame();
}

beforeEach(() => {
    calls = [];
    actions = [];
    failRpc = false;
    onRpc("crm.lead", "get_crm_pro_dashboard", ({ args }) => {
        calls.push(args[0]);
        if (failRpc) {
            throw makeServerError({ message: "boom" });
        }
        return payload({ won: calls.length === 1 ? 3 : 8 });
    });
});

test("crm_pro_dashboard: sidebar shows only permitted sections, overview active", async () => {
    await mountDashboard();
    expect(".o_crm_pro_sidebar").toHaveCount(1);
    expect(queryAll(".o_crm_pro_nav_item").map((el) => el.dataset.section)).toEqual(
        ["overview", "opportunities", "pipeline", "activities", "performance", "teams", "reports"]);
    expect(".o_crm_pro_nav_item[data-section=overview]").toHaveClass("active");
    expect(".o_crm_pro_nav_item.active").toHaveCount(1);
    expect(".o_crm_pro_title").toHaveText("Dashboard");
    expect(".o_crm_pro_user_chip").toHaveCount(1);
});

test("crm_pro_dashboard: managers with leads enabled also get Leads and Settings", async () => {
    await mountDashboard({ groups: ["sales_team.group_sale_manager", "crm.group_use_lead"] });
    const sections = queryAll(".o_crm_pro_nav_item").map((el) => el.dataset.section);
    expect(sections).toInclude("leads");
    expect(sections).toInclude("settings");
    await click(".o_crm_pro_nav_item[data-section=settings]");
    await animationFrame();
    expect(actions).toEqual(["crm.crm_config_settings_action"]);
    expect(".o_crm_pro_nav_item[data-section=overview]").toHaveClass("active");
});

test("crm_pro_dashboard: KPI cards show server values and open their records", async () => {
    await mountDashboard();
    expect(".o_crm_pro_kpi").toHaveCount(8);
    expect(queryText(".o_crm_pro_kpi[data-kpi=total_leads] .o_crm_pro_kpi_value")).toBe("12");
    expect(queryText(".o_crm_pro_kpi[data-kpi=won] .o_crm_pro_kpi_value")).toBe("3");
    expect(queryText(".o_crm_pro_kpi[data-kpi=conversion_rate] .o_crm_pro_kpi_value")).toInclude("75");
    await click(".o_crm_pro_kpi[data-kpi=lost]");
    expect(actions).toHaveLength(1);
    expect(actions[0].res_model).toBe("crm.lead");
    expect(actions[0].domain).toEqual([["won_status", "=", "lost"]]);
    expect(actions[0].context.active_test).toBe(false);
});

test("crm_pro_dashboard: sidebar navigation switches section and active state", async () => {
    await mountDashboard();
    await click(".o_crm_pro_nav_item[data-section=activities]");
    await animationFrame();
    expect(".o_crm_pro_nav_item[data-section=activities]").toHaveClass("active");
    expect(".o_crm_pro_nav_item[data-section=overview]").not.toHaveClass("active");
    expect(".o_crm_pro_title").toHaveText("Activities");
    expect(queryAllTexts(".o_crm_pro_kpi_static .o_crm_pro_kpi_value")).toEqual(["1", "2", "3"]);
    expect(".o_crm_pro_table[data-table=upcoming_activities]").toHaveCount(1);
    await click(".o_crm_pro_nav_item[data-section=reports]");
    await animationFrame();
    expect(".o_crm_pro_report").toHaveCount(3); // Leads Analysis hidden without the leads group
    await click(".o_crm_pro_report[data-report=pipeline]");
    expect(actions).toEqual(["crm.crm_opportunity_report_action"]);
});

test("crm_pro_dashboard: sidebar collapses", async () => {
    await mountDashboard();
    expect(".o_crm_pro").not.toHaveClass("o_crm_pro_collapsed");
    await click(".o_crm_pro_collapse_btn");
    await animationFrame();
    expect(".o_crm_pro").toHaveClass("o_crm_pro_collapsed");
});

test("crm_pro_dashboard: date filter reloads the data with the new range", async () => {
    await mountDashboard();
    expect(calls).toHaveLength(1);
    expect(calls[0].date_from).toBe(periodRange("this_year").dateFrom);
    await contains(".o_crm_pro_period").select("this_month");
    await animationFrame();
    expect(calls).toHaveLength(2);
    expect(calls[1].date_from).toBe(periodRange("this_month").dateFrom);
    expect(queryText(".o_crm_pro_kpi[data-kpi=won] .o_crm_pro_kpi_value")).toBe("8");
    await contains(".o_crm_pro_team").select("1");
    await animationFrame();
    expect(calls[2].team_id).toBe(1);
    await click(".o_crm_pro_refresh");
    await animationFrame();
    expect(calls).toHaveLength(4);
});

test("crm_pro_dashboard: charts render from data, empty charts show a message", async () => {
    await mountDashboard();
    expect(".o_crm_pro_chart[data-chart=opportunities_by_stage] canvas").toHaveCount(1);
    expect(".o_crm_pro_chart[data-chart=monthly_leads] canvas").toHaveCount(1);
    expect(".o_crm_pro_chart[data-chart=won_lost] canvas").toHaveCount(0);
    expect(".o_crm_pro_chart[data-chart=won_lost] .o_crm_pro_empty").toHaveCount(1);
});

test("crm_pro_dashboard: tables list, search, sort and open records", async () => {
    await mountDashboard();
    const rows = ".o_crm_pro_table[data-table=recent_opportunities] tbody tr";
    expect(queryAllTexts(`${rows} td:first-child`)).toEqual(["Big Deal", "Small Deal"]);
    await click(".o_crm_pro_table[data-table=recent_opportunities] th:first-child");
    await click(".o_crm_pro_table[data-table=recent_opportunities] th:first-child");
    await animationFrame();
    expect(queryAllTexts(`${rows} td:first-child`)).toEqual(["Small Deal", "Big Deal"]);
    await contains(".o_crm_pro_search input").edit("acme", { confirm: false });
    await animationFrame();
    expect(queryAllTexts(`${rows} td:first-child`)).toEqual(["Big Deal"]);
    await click(queryFirst(rows));
    expect(actions[0]).toEqual({ type: "ir.actions.act_window", res_model: "crm.lead", res_id: 11, views: [[false, "form"]] });
});

test("crm_pro_dashboard: server errors are shown with a retry", async () => {
    failRpc = true;
    await mountDashboard();
    expect(".o_crm_pro_error").toHaveCount(1);
    expect(".o_crm_pro_kpi").toHaveCount(0);
});
