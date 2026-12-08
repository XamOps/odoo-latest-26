/** @odoo-module **/
import { Component, onWillUpdateProps, useState } from "@odoo/owl";
import { formatValue } from "./utils";

/** Sortable, filterable, paginated table. Rows are opened through props.onOpen. */
export class CrmProTable extends Component {
    static template = "crm_dashboard_landing.CrmProTable";
    static props = {
        title: String,
        icon: { type: String, optional: true },
        columns: Array,
        rows: Array,
        currencyId: { type: Number, optional: true },
        search: { type: String, optional: true },
        pageSize: { type: Number, optional: true },
        emptyText: { type: String, optional: true },
        onOpen: { type: Function, optional: true },
        rowKey: { type: String, optional: true },
        testId: { type: String, optional: true },
    };
    static defaultProps = { pageSize: 8, search: "", emptyText: "No records for this period.", rowKey: "id" };

    setup() {
        this.state = useState({ sortKey: null, sortAsc: true, page: 0 });
        onWillUpdateProps((next) => {
            if (next.rows !== this.props.rows || next.search !== this.props.search) {
                this.state.page = 0;
            }
        });
    }

    get filteredRows() {
        const term = (this.props.search || "").trim().toLowerCase();
        let rows = this.props.rows;
        if (term) {
            const keys = this.props.columns.filter((c) => !c.type || c.type === "text").map((c) => c.key);
            rows = rows.filter((row) => keys.some((k) => String(row[k] || "").toLowerCase().includes(term)));
        }
        const { sortKey, sortAsc } = this.state;
        if (sortKey) {
            rows = [...rows].sort((a, b) => {
                const x = a[sortKey] ?? "";
                const y = b[sortKey] ?? "";
                const cmp = typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y));
                return sortAsc ? cmp : -cmp;
            });
        }
        return rows;
    }

    get pageCount() {
        return Math.max(1, Math.ceil(this.filteredRows.length / this.props.pageSize));
    }

    get pageRows() {
        const start = this.state.page * this.props.pageSize;
        return this.filteredRows.slice(start, start + this.props.pageSize);
    }

    sortBy(key) {
        if (this.state.sortKey === key) {
            this.state.sortAsc = !this.state.sortAsc;
        } else {
            this.state.sortKey = key;
            this.state.sortAsc = true;
        }
        this.state.page = 0;
    }

    goTo(page) {
        this.state.page = Math.min(Math.max(page, 0), this.pageCount - 1);
    }

    cell(row, column) {
        return formatValue(row[column.key], column.type, this.props.currencyId);
    }
}
