/** @odoo-module **/
import { loadBundle } from "@web/core/assets";
import { deserializeDate, deserializeDateTime, formatDate, formatDateTime } from "@web/core/l10n/dates";
import { formatFloat, formatInteger, formatMonetary } from "@web/views/fields/formatters";

/** Chart.js is Odoo's own bundled copy (web.chartjs_lib, also used by graph views). */
export const chartLib = {
    async load() {
        if (!window.Chart) {
            await loadBundle("web.chartjs_lib");
        }
        return Boolean(window.Chart);
    },
};

/** Subtle, accessible palette (indigo, teal, amber, rose, sky, violet, lime, slate). */
export const PALETTE = ["#4f46e5", "#0d9488", "#d97706", "#e11d48", "#0284c7", "#7c3aed", "#65a30d", "#475569"];

export function formatValue(value, type, currencyId) {
    if (value === null || value === undefined || value === false || value === "") {
        return type === "number" || type === "currency" || type === "percent" ? "0" : "";
    }
    switch (type) {
        case "currency":
            return formatMonetary(value, { currencyId, digits: [false, 0] });
        case "number":
            return formatInteger(value);
        case "percent":
            return `${formatFloat(value, { digits: [false, 1] })} %`;
        case "date":
            return formatDate(deserializeDate(value));
        case "datetime":
            return formatDateTime(deserializeDateTime(value));
        default:
            return String(value);
    }
}

const { DateTime } = luxon;

export const PERIODS = [
    { key: "this_week", label: "This week" },
    { key: "this_month", label: "This month" },
    { key: "last_30", label: "Last 30 days" },
    { key: "this_quarter", label: "This quarter" },
    { key: "this_year", label: "This year" },
    { key: "last_year", label: "Last year" },
    { key: "custom", label: "Custom range" },
];

/** Resolve a period preset to ISO dates (local calendar). */
export function periodRange(key, now = DateTime.local()) {
    const today = now.startOf("day");
    let from = today.startOf("year");
    let to = today;
    if (key === "this_week") {
        from = today.startOf("week");
    } else if (key === "this_month") {
        from = today.startOf("month");
    } else if (key === "last_30") {
        from = today.minus({ days: 29 });
    } else if (key === "this_quarter") {
        from = today.startOf("quarter");
    } else if (key === "last_year") {
        from = today.minus({ years: 1 }).startOf("year");
        to = from.endOf("year").startOf("day");
    }
    return { dateFrom: from.toISODate(), dateTo: to.toISODate() };
}
