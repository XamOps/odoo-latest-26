/** @odoo-module **/
import { Component } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { formatValue } from "../core/utils";

/** Body of a KPI widget. Payload: {value, format, prefix, suffix, trend, hint, icon}. */
export class XdKpiCard extends Component {
    static template = "xammer_dashboard.XdKpiCard";
    static props = {
        data: Object,
        title: { type: String, optional: true },
        params: { type: Object, optional: true },
        setParams: { type: Function, optional: true },
        reload: { type: Function, optional: true },
    };

    get display() {
        const { value, format, prefix, suffix } = this.props.data;
        return `${prefix || ""}${formatValue(value, format)}${suffix || ""}`;
    }
    get hasTrend() {
        return typeof this.props.data.trend === "number";
    }
    get trendDirection() {
        const trend = this.props.data.trend;
        return trend > 0 ? "up" : trend < 0 ? "down" : "flat";
    }
    get trendIcon() {
        return { up: "fa-arrow-up", down: "fa-arrow-down", flat: "fa-minus" }[this.trendDirection];
    }
    get trendText() {
        return formatValue(Math.abs(this.props.data.trend), "percent");
    }
}

registry.category("xammer_dashboard.widgets").add("kpi", { component: XdKpiCard, span: "kpi" });
