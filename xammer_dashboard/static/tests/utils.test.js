/** @odoo-module **/
import { describe, expect, test } from "@odoo/hoot";
import { makeMockEnv } from "@web/../tests/web_test_helpers";
import { DEFAULT_PERIOD, formatValue, friendlyError, periodRange } from "@xammer_dashboard/core/utils";

const { DateTime } = luxon;

describe.current.tags("desktop");

test("xammer_dashboard periodRange resolves presets from a fixed date", () => {
    const now = DateTime.fromISO("2026-05-17T10:00:00");
    expect(periodRange("this_month", now)).toEqual({ dateFrom: "2026-05-01", dateTo: "2026-05-17" });
    expect(periodRange("last_30", now)).toEqual({ dateFrom: "2026-04-18", dateTo: "2026-05-17" });
    expect(periodRange("this_quarter", now)).toEqual({ dateFrom: "2026-04-01", dateTo: "2026-05-17" });
    expect(periodRange("this_year", now)).toEqual({ dateFrom: "2026-01-01", dateTo: "2026-05-17" });
    expect(periodRange("last_year", now)).toEqual({ dateFrom: "2025-01-01", dateTo: "2025-12-31" });
    expect(DEFAULT_PERIOD).toBe("this_month");
});

test("xammer_dashboard formatValue handles numbers, percents, text and empty values", async () => {
    await makeMockEnv();
    expect(formatValue(null)).toBe("");
    expect(formatValue("n/a")).toBe("n/a");
    expect(formatValue(1284)).toBe("1,284");
    expect(formatValue(3.84, "percent")).toBe("3.8 %");
});

test("xammer_dashboard friendlyError never exposes technical details", async () => {
    await makeMockEnv();
    const access = friendlyError({
        data: { name: "odoo.exceptions.AccessError", message: "Sorry, X (id=67) can't read 'documents.document'" },
    });
    expect(access.code).toBe("access");
    expect(access.message).not.toMatch(/documents|id=67/);
    const user = friendlyError({ data: { name: "odoo.exceptions.UserError", message: "Invalid date filter." } });
    expect(user.message).toBe("Invalid date filter.");
    const server = friendlyError({ data: { name: "builtins.KeyError", message: "Traceback: secret" } });
    expect(server.message).not.toMatch(/Traceback|secret/);
});
