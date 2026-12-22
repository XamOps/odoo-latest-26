/** @odoo-module **/
import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { browser } from "@web/core/browser/browser";
import { useService } from "@web/core/utils/hooks";
import { DEFAULT_PERIOD, formatPeriod, formatUpdated, friendlyError, periodRange } from "../core/utils";
import { XdNav } from "./dashboard_nav";
import { XdHeader } from "./dashboard_header";
import { XdDateFilter } from "./date_filter";
import { XdFilterBar } from "./filter_bar";
import { XdWidgetCard } from "./widget_card";
import { XdEmptyState, XdErrorState, XdLoadingState } from "./states";
// Registers the widget bodies in the "xammer_dashboard.widgets" registry.
import "./kpi_card";
import "./chart_container";
import "./data_table";

const COLLAPSE_KEY = "xammer_dashboard.nav_collapsed";

/**
 * Client action `xammer_dashboard.main`. All data and access control come from the server.
 * A routing action may pass `params.dashboard_id`. It is only a preference: the dashboard must be
 * one the server returns for this user, otherwise the first authorized dashboard is shown.
 */
export class XammerDashboard extends Component {
    static template = "xammer_dashboard.Dashboard";
    static components = { XdNav, XdHeader, XdDateFilter, XdFilterBar, XdWidgetCard, XdEmptyState, XdErrorState, XdLoadingState };
    static props = { "*": true };

    setup() {
        this.orm = useService("orm");
        this.requestId = 0;
        this.state = useState({
            loading: true, // navigation
            error: null,
            dashboards: [],
            dashboardId: this.props.action?.params?.dashboard_id || false,
            sectionId: false,
            section: null,
            sectionLoading: false,
            sectionError: null,
            generatedAt: null,
            params: {}, // provider filters (search, selections, page), reset with the section
            collapsed: browser.localStorage.getItem(COLLAPSE_KEY) === "1",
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
    get periodLabel() {
        return formatPeriod(this.state.dateFrom, this.state.dateTo);
    }
    get updated() {
        return formatUpdated(this.state.generatedAt);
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
            this.state.error = friendlyError(error).message;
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
                filters: {
                    date_from: this.state.dateFrom,
                    date_to: this.state.dateTo,
                    params: this.state.params,
                },
            });
            if (request === this.requestId) {
                this.state.section = section;
                this.state.generatedAt = section.generated_at;
            }
        } catch (error) {
            if (request === this.requestId) {
                // The previous section stays, so the filters remain visible and can be cleared.
                this.state.sectionError = friendlyError(error);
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
        this.state.params = {};
        return this.loadSection();
    }

    toggleNav() {
        this.state.collapsed = !this.state.collapsed;
        browser.localStorage.setItem(COLLAPSE_KEY, this.state.collapsed ? "1" : "0");
    }

    /** Provider filters: a change goes back to the first page. */
    onParamsChange(changes) {
        const params = { ...this.state.params };
        for (const [name, value] of Object.entries(changes)) {
            if (value === null || value === undefined || value === "" || value === false) {
                delete params[name];
            } else {
                params[name] = value;
            }
        }
        if (!("page" in changes)) {
            delete params.page;
        }
        this.state.params = params;
        return this.loadSection();
    }

    onFilterValue(name, value) {
        return this.onParamsChange({ [name]: value });
    }

    resetParams() {
        this.state.params = {};
        return this.loadSection();
    }

    onFilterChange({ period, dateFrom, dateTo }) {
        Object.assign(this.state, { period, dateFrom, dateTo });
        delete this.state.params.page;
        return this.loadSection();
    }

    refresh() {
        return this.loadNavigation();
    }
}

registry.category("actions").add("xammer_dashboard.main", XammerDashboard);
