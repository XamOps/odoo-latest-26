/** @odoo-module **/
import { Component, useEffect, useRef, useState, onWillUnmount } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { PALETTE, formatValue, loadChartLib } from "../core/utils";
import { XdErrorState, XdLoadingState } from "./states";

/**
 * Chart.js canvas for a chart widget.
 * Payload: {chart_type: "line"|"bar", labels, datasets: [{label, data}]}.
 */
export class XdChartContainer extends Component {
    static template = "xammer_dashboard.XdChartContainer";
    static components = { XdErrorState, XdLoadingState };
    static props = { data: Object, title: { type: String, optional: true } };

    setup() {
        this.canvas = useRef("canvas");
        this.chart = null;
        this.state = useState({ status: "loading" }); // loading | ready | error
        this.loadLibrary();
        useEffect(
            () => {
                if (this.state.status === "ready") {
                    this.draw();
                }
                return () => this.destroy();
            },
            () => [this.state.status, this.props.data]
        );
        onWillUnmount(() => this.destroy());
    }

    async loadLibrary() {
        try {
            this.state.status = (await loadChartLib()) ? "ready" : "error";
        } catch {
            this.state.status = "error";
        }
    }

    destroy() {
        if (this.chart) {
            this.chart.destroy();
            this.chart = null;
        }
    }

    draw() {
        this.destroy();
        const { chart_type: type = "line", labels, datasets } = this.props.data;
        if (!this.canvas.el) {
            return;
        }
        const isLine = type === "line";
        this.chart = new window.Chart(this.canvas.el, {
            type,
            data: {
                labels,
                datasets: datasets.map((dataset, i) => {
                    const color = PALETTE[i % PALETTE.length];
                    return {
                        label: dataset.label,
                        data: dataset.data,
                        borderColor: color,
                        backgroundColor: isLine ? `${color}22` : `${color}cc`,
                        borderWidth: isLine ? 2 : 0,
                        borderRadius: isLine ? 0 : 4,
                        fill: isLine,
                        tension: 0.35,
                        pointRadius: isLine ? 3 : 0,
                        maxBarThickness: 36,
                    };
                }),
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                animation: false,
                plugins: {
                    legend: {
                        display: datasets.length > 1,
                        position: "bottom",
                        labels: { boxWidth: 10, usePointStyle: true },
                    },
                    tooltip: {
                        callbacks: {
                            label: (ctx) => `${ctx.dataset.label}: ${formatValue(ctx.parsed.y)}`,
                        },
                    },
                },
                scales: {
                    x: { grid: { display: false } },
                    y: {
                        beginAtZero: true,
                        grid: { color: "#E5E9F2" },
                        ticks: { callback: (value) => formatValue(value) },
                    },
                },
            },
        });
    }
}

registry.category("xammer_dashboard.widgets").add("chart", { component: XdChartContainer, span: "chart" });
