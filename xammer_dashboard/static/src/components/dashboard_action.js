/** @odoo-module **/
import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { DEFAULT_PERIOD, periodRange } from "../core/utils";
import { XdNav } from "./dashboard_nav";
import { XdHeader } from "./dashboard_header";
import { XdDateFilter } from "./date_filter";
import { XdWidgetCard } from "./widget_card";
import { XdEmptyState, XdErrorState, XdLoadingState } from "./states";
// Registers the widget bodies in the "xammer_dashboard.widgets" registry.
import "./kpi_card";
import "./chart_container";
import "./data_table";

/** Client action `xammer_dashboard.main`. All data and access control come from the server. */
export class XammerDashboard extends Component {
    static template = "xammer_dashboard.Dashboard";
    static components = { XdNav, XdHeader, XdDateFilter, XdWidgetCard, XdEmptyState, XdErrorState, XdLoadingState };
    static props = { "*": true };

    setup() {
        this.orm = useService("orm");
        this.requestId = 0;
        this.state = useState({
            loading: true, // navigation
            error: null,
            dashboards: [],
            dashboardId: false,
            sectionId: false,
            section: null,
            sectionLoading: false,
            sectionError: null,
            ...this.initialFilters(),
        });
        onWillStart(() => this.loadNavigation());
    }

    initialFilters() {
        return { period: DEFAULT_PERIOD, ...periodRange(DEFAULT_PERIOD) };
    }

    get dashboard() {
        return this.state.dashboards.find((d) => d.id === this.state.dashboardId);
    }
    get sectionSummary() {
        return this.dashboard?.sections.find((s) => s.id === this.state.sectionId);
    }
    get title() {
        return this.sectionSummary?.name || this.dashboard?.name || "";
    }
    get subtitle() {
        return this.sectionSummary ? this.dashboard.name : "";
    }
    get description() {
        return this.sectionSummary?.description || this.dashboard?.description || "";
    }

    async loadNavigation() {
        this.state.loading = true;
        this.state.error = null;
        try {
            const dashboards = await this.orm.call("xammer.dashboard", "get_navigation", []);
            this.state.dashboards = dashboards;
            const current = dashboards.find((d) => d.id === this.state.dashboardId) || dashboards[0];
            this.state.dashboardId = current?.id || false;
            const section = current?.sections.find((s) => s.id === this.state.sectionId) || current?.sections[0];
            this.state.sectionId = section?.id || false;
        } catch (error) {
            this.state.error = error.data?.message || error.message || String(error);
        } finally {
            this.state.loading = false;
        }
        await this.loadSection();
    }

    async loadSection() {
        const sectionId = this.state.sectionId;
        const request = ++this.requestId;
        this.state.sectionError = null;
        if (!sectionId) {
            this.state.section = null;
            this.state.sectionLoading = false;
            return;
        }
        this.state.sectionLoading = true;
        try {
            const section = await this.orm.call("xammer.dashboard.section", "get_section_data", [sectionId], {
                filters: { date_from: this.state.dateFrom, date_to: this.state.dateTo },
            });
            if (request === this.requestId) {
                this.state.section = section;
            }
        } catch (error) {
            if (request === this.requestId) {
                this.state.section = null;
                this.state.sectionError = error.data?.message || error.message || String(error);
            }
        } finally {
            if (request === this.requestId) {
                this.state.sectionLoading = false;
            }
        }
    }

    onSelect(dashboardId, sectionId) {
        if (dashboardId === this.state.dashboardId && sectionId === this.state.sectionId) {
            return;
        }
        this.state.dashboardId = dashboardId;
        this.state.sectionId = sectionId;
        this.state.section = null;
        return this.loadSection();
    }

    onFilterChange({ period, dateFrom, dateTo }) {
        Object.assign(this.state, { period, dateFrom, dateTo });
        return this.loadSection();
    }

    refresh() {
        return this.loadNavigation();
    }
}

registry.category("actions").add("xammer_dashboard.main", XammerDashboard);
