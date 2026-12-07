/** @odoo-module **/
import { Component, onWillStart, useState } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";
import { imageUrl } from "@web/core/utils/urls";
import { CrmProChart } from "./chart_card";
import { CrmProTable } from "./data_table";
import { PERIODS, chartLib, formatValue, periodRange } from "./utils";

const COLLAPSE_KEY = "crm_dashboard_landing.sidebar_collapsed";

export const SECTIONS = [
    { key: "overview", label: _t("Dashboard"), icon: "fa-tachometer" },
    { key: "leads", label: _t("Leads"), icon: "fa-user-plus", group: "crm.group_use_lead" },
    { key: "opportunities", label: _t("Opportunities"), icon: "fa-handshake-o" },
    { key: "pipeline", label: _t("Pipeline Analysis"), icon: "fa-filter" },
    { key: "activities", label: _t("Activities"), icon: "fa-calendar-check-o" },
    { key: "performance", label: _t("Sales Performance"), icon: "fa-line-chart" },
    { key: "teams", label: _t("Sales Teams"), icon: "fa-users" },
    { key: "reports", label: _t("Reports"), icon: "fa-bar-chart" },
    { key: "settings", label: _t("Settings"), icon: "fa-cog", group: "sales_team.group_sale_manager",
      action: "crm.crm_config_settings_action" },
];

export const REPORTS = [
    { key: "pipeline", label: _t("Pipeline Analysis"), icon: "fa-filter", action: "crm.crm_opportunity_report_action",
      description: _t("Opportunities by stage, salesperson and period.") },
    { key: "leads", label: _t("Leads Analysis"), icon: "fa-user-plus", action: "crm.crm_opportunity_report_action_lead",
      description: _t("Lead volume and quality over time."), group: "crm.group_use_lead" },
    { key: "forecast", label: _t("Forecast"), icon: "fa-calendar", action: "crm.action_opportunity_forecast",
      description: _t("Expected revenue by expected closing date.") },
    { key: "activities", label: _t("Activities Analysis"), icon: "fa-tasks", action: "crm.crm_activity_report_action",
      description: _t("Completed and planned activities.") },
];

const KPI_DEFS = [
    { key: "total_leads", label: _t("Total Leads"), icon: "fa-inbox", type: "number", hint: _t("Open leads") },
    { key: "new_leads", label: _t("New Leads"), icon: "fa-user-plus", type: "number", hint: _t("Created in period") },
    { key: "opportunities", label: _t("Total Opportunities"), icon: "fa-handshake-o", type: "number", hint: _t("Created in period") },
    { key: "won", label: _t("Won Opportunities"), icon: "fa-trophy", type: "number", hint: _t("Closed in period") },
    { key: "lost", label: _t("Lost Opportunities"), icon: "fa-times-circle", type: "number", hint: _t("Closed in period") },
    { key: "expected_revenue", label: _t("Expected Revenue"), icon: "fa-money", type: "currency", hint: _t("Open, created in period") },
    { key: "won_revenue", label: _t("Won Revenue"), icon: "fa-line-chart", type: "currency", hint: _t("Closed in period") },
    { key: "conversion_rate", label: _t("Conversion Rate"), icon: "fa-percent", type: "percent", hint: _t("Won ÷ (won + lost)") },
];

const SECTION_KPIS = {
    overview: KPI_DEFS.map((k) => k.key),
    leads: ["total_leads", "new_leads", "opportunities", "conversion_rate"],
    opportunities: ["opportunities", "won", "lost", "expected_revenue"],
    pipeline: ["expected_revenue", "won_revenue", "won", "conversion_rate"],
    performance: ["won_revenue", "won", "lost", "conversion_rate"],
    teams: ["won_revenue", "expected_revenue", "won", "conversion_rate"],
};

const C = {
    lead: [
        { key: "name", label: _t("Lead") },
        { key: "customer", label: _t("Contact") },
        { key: "salesperson", label: _t("Salesperson") },
        { key: "source", label: _t("Source") },
        { key: "create_date", label: _t("Created"), type: "datetime" },
    ],
    opportunity: [
        { key: "name", label: _t("Opportunity") },
        { key: "customer", label: _t("Customer") },
        { key: "stage", label: _t("Stage") },
        { key: "salesperson", label: _t("Salesperson") },
        { key: "expected_revenue", label: _t("Expected"), type: "currency" },
        { key: "probability", label: _t("Prob."), type: "percent" },
    ],
    won: [
        { key: "name", label: _t("Opportunity") },
        { key: "customer", label: _t("Customer") },
        { key: "salesperson", label: _t("Salesperson") },
        { key: "expected_revenue", label: _t("Revenue"), type: "currency" },
        { key: "date_closed", label: _t("Won on"), type: "datetime" },
    ],
    activity: [
        { key: "date_deadline", label: _t("Due"), type: "date" },
        { key: "activity_type", label: _t("Type") },
        { key: "summary", label: _t("Summary") },
        { key: "record", label: _t("Lead / Opportunity") },
        { key: "assigned", label: _t("Assigned to") },
    ],
    performer: [
        { key: "name", label: _t("Name") },
        { key: "won_count", label: _t("Won"), type: "number" },
        { key: "lost_count", label: _t("Lost"), type: "number" },
        { key: "win_rate", label: _t("Win rate"), type: "percent" },
        { key: "won_revenue", label: _t("Won revenue"), type: "currency" },
        { key: "open_count", label: _t("Open opp."), type: "number" },
        { key: "pipeline_revenue", label: _t("Pipeline"), type: "currency" },
    ],
};

export class CrmProDashboard extends Component {
    static template = "crm_dashboard_landing.CrmProDashboard";
    static components = { CrmProChart, CrmProTable };
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.actionService = useService("action");
        this.periods = PERIODS.map((p) => ({ ...p, label: _t(p.label) }));
        this.columns = C;
        this.reports = [];
        this.user = { name: user.name, login: user.login, avatar: imageUrl("res.partner", user.partnerId, "avatar_128") };
        const range = periodRange("this_year");
        this.state = useState({
            section: "overview",
            collapsed: browser.localStorage.getItem(COLLAPSE_KEY) === "1",
            period: "this_year",
            dateFrom: range.dateFrom,
            dateTo: range.dateTo,
            teamId: "",
            userId: "",
            search: "",
            loading: true,
            error: null,
            data: null,
            chartAvailable: false,
            sections: [],
        });
        this.requestId = 0;
        onWillStart(async () => {
            const [available] = await Promise.all([
                chartLib.load().catch(() => false),
                this.loadPermissions(),
                this.load(),
            ]);
            this.state.chartAvailable = available;
        });
    }

    async loadPermissions() {
        const groups = [...new Set([...SECTIONS, ...REPORTS].map((s) => s.group).filter(Boolean))];
        const allowed = {};
        await Promise.all(groups.map(async (g) => (allowed[g] = await user.hasGroup(g))));
        const ok = (item) => !item.group || allowed[item.group];
        this.state.sections = SECTIONS.filter(ok);
        this.reports = REPORTS.filter(ok);
    }

    // ---- data ---------------------------------------------------------------------------
    get filters() {
        return {
            date_from: this.state.dateFrom,
            date_to: this.state.dateTo,
            team_id: this.state.teamId ? Number(this.state.teamId) : false,
            user_id: this.state.userId ? Number(this.state.userId) : false,
        };
    }

    async load() {
        const requestId = ++this.requestId;
        this.state.loading = true;
        this.state.error = null;
        try {
            const data = await this.orm.call("crm.lead", "get_crm_pro_dashboard", [this.filters]);
            if (requestId === this.requestId) {
                this.state.data = data;
            }
        } catch (error) {
            if (requestId === this.requestId) {
                this.state.error = error?.data?.message || error?.message || _t("The dashboard data could not be loaded.");
            }
        } finally {
            if (requestId === this.requestId) {
                this.state.loading = false;
            }
        }
    }

    // ---- header ---------------------------------------------------------------------------
    onPeriodChange(ev) {
        this.state.period = ev.target.value;
        if (this.state.period !== "custom") {
            Object.assign(this.state, periodRange(this.state.period));
            this.load();
        }
    }

    onDateChange(field, ev) {
        if (!ev.target.value) {
            return;
        }
        this.state[field] = ev.target.value;
        this.state.period = "custom";
        if (this.state.dateFrom <= this.state.dateTo) {
            this.load();
        } else {
            this.state.error = _t("The start date must be before the end date.");
        }
    }

    onFilterChange(field, ev) {
        this.state[field] = ev.target.value;
        this.load();
    }

    onSearch(ev) {
        this.state.search = ev.target.value;
    }

    refresh() {
        this.load();
    }

    // ---- navigation -------------------------------------------------------------------------
    get currentSection() {
        return this.state.sections.find((s) => s.key === this.state.section) || SECTIONS[0];
    }

    selectSection(section) {
        if (section.action) {
            this.actionService.doAction(section.action);
            return;
        }
        this.state.section = section.key;
        this.state.search = "";
    }

    toggleSidebar() {
        this.state.collapsed = !this.state.collapsed;
        browser.localStorage.setItem(COLLAPSE_KEY, this.state.collapsed ? "1" : "0");
    }

    openCrm() {
        this.actionService.doAction("crm.action_your_pipeline");
    }

    openReport(report) {
        this.actionService.doAction(report.action);
    }

    // ---- KPI cards and records --------------------------------------------------------------
    get kpis() {
        const keys = SECTION_KPIS[this.state.section] || [];
        const values = this.state.data?.kpis || {};
        return KPI_DEFS.filter((k) => keys.includes(k.key)).map((k) => ({
            ...k,
            display: formatValue(values[k.key]?.value, k.type, this.currencyId),
        }));
    }

    get currencyId() {
        return this.state.data?.currency_id;
    }

    openKpi(kpi) {
        const info = this.state.data?.kpis?.[kpi.key];
        if (!info) {
            return;
        }
        this.actionService.doAction({
            type: "ir.actions.act_window",
            name: kpi.label,
            res_model: "crm.lead",
            views: [[false, "list"], [false, "kanban"], [false, "form"]],
            domain: info.domain,
            context: { ...(info.context || {}), create: false },
        });
    }

    openLead(row) {
        const resId = row.res_id || row.id;
        if (resId) {
            this.actionService.doAction({
                type: "ir.actions.act_window",
                res_model: "crm.lead",
                res_id: resId,
                views: [[false, "form"]],
            });
        }
    }

    openSalesperson(row) {
        if (!row.id) {
            return;
        }
        this.actionService.doAction({
            type: "ir.actions.act_window",
            name: row.name,
            res_model: "crm.lead",
            views: [[false, "kanban"], [false, "list"], [false, "form"]],
            domain: [["type", "=", "opportunity"], ["user_id", "=", row.id]],
        });
    }

    openTeam(row) {
        if (!row.id) {
            return;
        }
        this.actionService.doAction({
            type: "ir.actions.act_window",
            name: row.name,
            res_model: "crm.lead",
            views: [[false, "kanban"], [false, "list"], [false, "form"]],
            domain: [["type", "=", "opportunity"], ["team_id", "=", row.id]],
        });
    }

    isSelected(field, id) {
        return String(id) === this.state[field];
    }

    get teamOptions() {
        return this.state.data?.options?.teams || [];
    }

    get userOptions() {
        return this.state.data?.options?.users || [];
    }

    get activityCounts() {
        return this.chart("activity_status").datasets[0]?.data || [0, 0, 0];
    }

    chart(key) {
        return this.state.data?.charts?.[key] || { labels: [], datasets: [] };
    }

    table(key) {
        return this.state.data?.tables?.[key] || [];
    }
}

registry.category("actions").add("crm_dashboard", CrmProDashboard, { force: true });
