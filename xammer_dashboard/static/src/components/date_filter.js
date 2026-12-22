/** @odoo-module **/
import { Component, useState } from "@odoo/owl";
import { PERIODS, periodRange } from "../core/utils";

/**
 * Generic date filter. Emits {period, dateFrom, dateTo} through onChange.
 * It knows nothing about what is being filtered.
 */
export class XdDateFilter extends Component {
    static template = "xammer_dashboard.XdDateFilter";
    static props = {
        period: String,
        dateFrom: String,
        dateTo: String,
        onChange: Function,
    };

    setup() {
        this.periods = PERIODS;
        this.state = useState({ invalid: false });
    }

    onPeriodChange(ev) {
        const period = ev.target.value;
        this.state.invalid = false;
        if (period === "custom") {
            this.props.onChange({ period, dateFrom: this.props.dateFrom, dateTo: this.props.dateTo });
        } else {
            this.props.onChange({ period, ...periodRange(period) });
        }
    }

    onDateChange(field, ev) {
        const next = { period: "custom", dateFrom: this.props.dateFrom, dateTo: this.props.dateTo };
        next[field] = ev.target.value;
        if (!next.dateFrom || !next.dateTo || next.dateFrom > next.dateTo) {
            this.state.invalid = true;
            return;
        }
        this.state.invalid = false;
        this.props.onChange(next);
    }
}
