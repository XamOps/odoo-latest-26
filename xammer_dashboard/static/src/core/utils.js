/** @odoo-module **/
import { loadBundle } from "@web/core/assets";
import { _t } from "@web/core/l10n/translation";
import { formatFloat, formatInteger } from "@web/views/fields/formatters";
import { deserializeDateTime, formatDate, formatDateTime } from "@web/core/l10n/dates";

const { DateTime } = luxon;

/** Xammer brand palette (blue, violet, cyan, green, amber, red, teal, slate). */
export const PALETTE = [
    "#2563EB",
    "#8B5CF6",
    "#06B6D4",
    "#16A34A",
    "#F59E0B",
    "#EF4444",
    "#0D9488",
    "#64748B",
];

export const PERIODS = [
    { key: "this_month", label: _t("This month") },
    { key: "last_30", label: _t("Last 30 days") },
    { key: "this_quarter", label: _t("This quarter") },
    { key: "this_year", label: _t("This year") },
    { key: "last_year", label: _t("Last year") },
    { key: "custom", label: _t("Custom range") },
];

export const DEFAULT_PERIOD = "this_month";

/** Resolve a period preset to ISO dates (local calendar). */
export function periodRange(key, now = DateTime.local()) {
    const today = now.startOf("day");
    let from = today.startOf("month");
    let to = today;
    if (key === "last_30") {
        from = today.minus({ days: 29 });
    } else if (key === "this_quarter") {
        from = today.startOf("quarter");
    } else if (key === "this_year") {
        from = today.startOf("year");
    } else if (key === "last_year") {
        from = today.minus({ years: 1 }).startOf("year");
        to = from.endOf("year").startOf("day");
    }
    return { dateFrom: from.toISODate(), dateTo: to.toISODate() };
}

/** Display value of a KPI or numeric table cell. */
export function formatValue(value, format = "number") {
    if (value === null || value === undefined || value === false || value === "") {
        return "";
    }
    if (format === "text" || typeof value === "string") {
        return String(value);
    }
    if (format === "percent") {
        return `${formatFloat(value, { digits: [false, 1] })} %`;
    }
    return Number.isInteger(value) ? formatInteger(value) : formatFloat(value, { digits: [false, 1] });
}

/** Chart.js is Odoo's own bundled copy (also used by graph views); loaded on demand. */
export async function loadChartLib() {
    if (!window.Chart) {
        await loadBundle("web.chartjs_lib");
    }
    return Boolean(window.Chart);
}

/**
 * Window action for a provider "records" link: {model, name, domain}. The list is loaded by Odoo
 * with the user's own rights, so the link can only show records the user may read anyway.
 * Archived records are included (lost leads are archived in CRM).
 */
export function recordsAction(link) {
    return {
        type: "ir.actions.act_window",
        name: link.name,
        res_model: link.model,
        domain: link.domain,
        views: [
            [false, "list"],
            [false, "form"],
        ],
        context: { active_test: false },
        target: "current",
    };
}

/** "1 Dec 2026 - 31 Dec 2026" in the user's date format. */
export function formatPeriod(dateFrom, dateTo) {
    if (!dateFrom || !dateTo) {
        return "";
    }
    const [from, to] = [dateFrom, dateTo].map((iso) => DateTime.fromISO(iso));
    return from.equals(to) ? formatDate(from) : `${formatDate(from)} - ${formatDate(to)}`;
}

/** Server UTC timestamp -> short local time ("2:32 PM") and full local date-time for tooltips. */
export function formatUpdated(serverDatetime) {
    if (!serverDatetime) {
        return { short: "", full: "" };
    }
    const value = deserializeDateTime(serverDatetime);
    return { short: value.toLocaleString(DateTime.TIME_SIMPLE), full: formatDateTime(value) };
}

/**
 * Message safe to show to an ordinary user. Technical details (model names, record ids,
 * tracebacks) never reach the screen. Our own UserError messages are written for users.
 */
export function friendlyError(error) {
    const name = error?.data?.name || error?.exceptionName || "";
    if (name.endsWith("AccessError")) {
        return {
            code: "access",
            message: _t("You don't have permission to view this dashboard."),
        };
    }
    if (name.endsWith("UserError") || name.endsWith("ValidationError")) {
        const message = error.data?.message || error.data?.arguments?.[0];
        if (message) {
            return { code: "error", message };
        }
    }
    return {
        code: "error",
        message: _t("The dashboard could not be loaded. Please try again, or contact your administrator."),
    };
}
