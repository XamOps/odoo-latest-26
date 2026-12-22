/** @odoo-module **/
import { Component, useEffect, useRef, useState, onWillUnmount } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { PALETTE, formatValue, loadChartLib, recordsAction } from "../core/utils";
import { XdErrorState, XdLoadingState } from "./states";

/**
 * Chart.js canvas for a chart widget.
 * Payload: {chart_type: "line"|"bar", labels, datasets: [{label, data}], segments?: [{model, name, domain}]}.
 */
export class XdChartContainer extends Component {
    static template = "xammer_dashboard.XdChartContainer";
    static components = { XdErrorState, XdLoadingState };
    static props = {
        data: Object,
        title: { type: String, optional: true },
        params: { type: Object, optional: true },
        setParams: { type: Function, optional: true },
        reload: { type: Function, optional: true },
    };

    setup() {
        this.canvas = useRef("canvas");
        this.actionService = useService("action");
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
                        backgroundColor: isLine ? `${color}14` : `${color}d9`,
                        borderWidth: isLine ? 2 : 0,
                        borderRadius: isLine ? 0 : 4,
                        fill: isLine && datasets.length === 1,
                        tension: 0.35,
                        pointRadius: isLine ? 2 : 0,
                        pointHoverRadius: 4,
                        maxBarThickness: 36,
                    };
                }),
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                animation: false,
                interaction: { mode: "index", intersect: false },
                // Bars (one per label) can open the records they count: payload `segments`.
                onClick: (_event, elements) => {
                    const link = this.props.data.segments?.[elements[0]?.index];
                    if (link) {
                        this.actionService.doAction(recordsAction(link));
                    }
                },
                onHover: (event, elements) => {
                    const clickable = Boolean(this.props.data.segments?.[elements[0]?.index]);
                    event.native.target.style.cursor = clickable ? "pointer" : "default";
                },
                plugins: {
                    legend: {
                        display: datasets.length > 1,
                        position: "bottom",
                        labels: { boxWidth: 8, usePointStyle: true, color: "#475569" },
                    },
                    tooltip: {
                        callbacks: {
                            label: (ctx) => `${ctx.dataset.label}: ${formatValue(ctx.parsed.y)}`,
                        },
                    },
                },
                scales: {
                    x: {
                        grid: { display: false },
                        ticks: {
                            color: "#64748B",
                            // Daily series may skip labels; categories (bars) must all be shown.
                            autoSkip: isLine,
                            autoSkipPadding: 12,
                            maxRotation: isLine ? 0 : 35,
                        },
                    },
                    y: {
                        beginAtZero: true,
                        grid: { color: "#E5E9F2" },
                        ticks: { color: "#64748B", precision: 0, callback: (value) => formatValue(value) },
                    },
                },
            },
        });
    }
}

registry.category("xammer_dashboard.widgets").add("chart", { component: XdChartContainer, span: "chart" });
