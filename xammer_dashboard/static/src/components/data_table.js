/** @odoo-module **/
import { Component, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { formatValue } from "../core/utils";

/** Sortable table. Payload: {columns: [{key, label, type}], rows: [{key: value}]}. */
export class XdDataTable extends Component {
    static template = "xammer_dashboard.XdDataTable";
    static props = { data: Object, title: { type: String, optional: true } };

    setup() {
        this.state = useState({ sortKey: null, sortDir: 1 });
    }

    get rows() {
        const { sortKey, sortDir } = this.state;
        const rows = [...this.props.data.rows];
        if (!sortKey) {
            return rows;
        }
        const numeric = this.props.data.columns.find((c) => c.key === sortKey)?.type === "number";
        return rows.sort((a, b) => {
            const [x, y] = [a[sortKey], b[sortKey]];
            const result = numeric ? (Number(x) || 0) - (Number(y) || 0) : String(x ?? "").localeCompare(String(y ?? ""));
            return result * sortDir;
        });
    }

    sortBy(column) {
        if (this.state.sortKey === column.key) {
            this.state.sortDir = -this.state.sortDir;
        } else {
            this.state.sortKey = column.key;
            this.state.sortDir = 1;
        }
    }

    ariaSort(column) {
        if (this.state.sortKey !== column.key) {
            return "none";
        }
        return this.state.sortDir === 1 ? "ascending" : "descending";
    }

    cell(row, column) {
        return formatValue(row[column.key], column.type === "number" ? "number" : "text");
    }
}

registry.category("xammer_dashboard.widgets").add("table", { component: XdDataTable, span: "table" });
