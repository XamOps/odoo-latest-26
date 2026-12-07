/** @odoo-module **/
import { Component, onMounted, onPatched, onWillUnmount, useRef } from "@odoo/owl";
import { PALETTE, formatValue } from "./utils";

/**
 * One Chart.js chart. props.data = {labels, datasets: [{key, label, data}]} from the server.
 * props.series selects which datasets to draw (default: all).
 */
export class CrmProChart extends Component {
    static template = "crm_dashboard_landing.CrmProChart";
    static props = {
        title: String,
        subtitle: { type: String, optional: true },
        type: String, // bar | line | doughnut | pie | horizontalBar
        data: Object,
        series: { type: Array, optional: true },
        format: { type: String, optional: true }, // number | currency
        currencyId: { type: Number, optional: true },
        chartAvailable: Boolean,
        stacked: { type: Boolean, optional: true },
        testId: { type: String, optional: true },
    };
    static defaultProps = { format: "number" };

    setup() {
        this.canvas = useRef("canvas");
        this.chart = null;
        onMounted(() => this.draw());
        onPatched(() => this.draw());
        onWillUnmount(() => this.destroy());
    }

    get datasets() {
        const all = this.props.data?.datasets || [];
        return this.props.series ? all.filter((d) => this.props.series.includes(d.key)) : all;
    }

    get isEmpty() {
        return !this.datasets.some((d) => d.data.some((v) => Number(v) !== 0));
    }

    destroy() {
        if (this.chart) {
            this.chart.destroy();
            this.chart = null;
        }
    }

    draw() {
        this.destroy();
        const Chart = window.Chart;
        if (!Chart || !this.canvas.el || this.isEmpty) {
            return;
        }
        const circular = ["doughnut", "pie"].includes(this.props.type);
        const horizontal = this.props.type === "horizontalBar";
        const fmt = (v) => formatValue(v, this.props.format, this.props.currencyId);
        const datasets = this.datasets.map((d, i) => {
            const color = PALETTE[i % PALETTE.length];
            return {
                label: d.label,
                data: d.data,
                backgroundColor: circular ? this.props.data.labels.map((_l, j) => PALETTE[j % PALETTE.length]) : color + (this.props.type === "line" ? "22" : "cc"),
                borderColor: circular ? "#ffffff" : color,
                borderWidth: circular ? 2 : this.props.type === "line" ? 2 : 0,
                borderRadius: this.props.type.includes("ar") ? 4 : 0,
                fill: this.props.type === "line",
                tension: 0.35,
                pointRadius: this.props.type === "line" ? 3 : 0,
                maxBarThickness: 36,
            };
        });
        const scales = circular
            ? {}
            : {
                  x: { stacked: this.props.stacked, grid: { display: horizontal }, ticks: horizontal ? { callback: fmt } : {} },
                  y: {
                      stacked: this.props.stacked,
                      beginAtZero: true,
                      grid: { color: "#eef0f4", display: !horizontal },
                      ticks: horizontal ? {} : { callback: fmt, precision: 0 },
                  },
              };
        this.chart = new Chart(this.canvas.el, {
            type: horizontal ? "bar" : this.props.type,
            data: { labels: this.props.data.labels, datasets },
            options: {
                indexAxis: horizontal ? "y" : "x",
                maintainAspectRatio: false,
                responsive: true,
                animation: false,
                cutout: this.props.type === "doughnut" ? "68%" : undefined,
                plugins: {
                    legend: { display: circular || datasets.length > 1, position: "bottom", labels: { boxWidth: 10, usePointStyle: true } },
                    tooltip: {
                        callbacks: {
                            label: (ctx) => {
                                const value = circular ? ctx.parsed : horizontal ? ctx.parsed.x : ctx.parsed.y;
                                return `${circular ? ctx.label : ctx.dataset.label}: ${fmt(value)}`;
                            },
                        },
                    },
                },
                scales,
            },
        });
    }
}
