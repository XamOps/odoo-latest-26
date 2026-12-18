/** @odoo-module **/
import { loadBundle } from "@web/core/assets";
import { _t } from "@web/core/l10n/translation";
import { formatFloat, formatInteger } from "@web/views/fields/formatters";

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
