/** @odoo-module **/
import { Component, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { formatValue } from "../core/utils";
import { XdAssignDialog } from "./assign_dialog";

const PAGE_SIZE = 10;

/**
 * Table widget. Payload:
 *   columns: [{key, label, type}]   type: text | number | badge | actions
 *   rows:    [{<key>: value | {text, tone, sub}, _record: {model, id, name}, _actions: [...]}]
 *   pagination (optional): {total, page, page_size}  -> pages are served by the provider
 * A cell can be a plain value or {text, tone, sub}; tone is success | warning | danger | info | muted.
 * Without ``pagination`` the rows are paged and sorted in the browser.
 */
export class XdDataTable extends Component {
    static template = "xammer_dashboard.XdDataTable";
    static props = {
        data: Object,
        title: { type: String, optional: true },
        params: { type: Object, optional: true },
        setParams: { type: Function, optional: true },
        reload: { type: Function, optional: true },
    };

    setup() {
        this.state = useState({ sortKey: null, sortDir: 1, page: 0 });
        this.pageSize = PAGE_SIZE;
        this.action = useService("action");
        this.dialog = useService("dialog");
        this.rowActions = {
            open: { label: _t("Open lead"), icon: "fa-external-link", run: (row) => this.openRecord(row) },
            activities: { label: _t("Activities"), icon: "fa-calendar-check-o", run: (row) => this.openActivities(row) },
            assign: { label: _t("Assign"), icon: "fa-user-plus", run: (row) => this.assign(row) },
        };
    }

    // ------------------------------------------------------------ server-side pages
    get serverPaged() {
        return Boolean(this.props.data.pagination);
    }
    get total() {
        return this.serverPaged ? this.props.data.pagination.total : this.props.data.rows.length;
    }
    get size() {
        return this.serverPaged ? this.props.data.pagination.page_size : this.pageSize;
    }
    get currentPage() {
        return this.serverPaged ? this.props.data.pagination.page - 1 : Math.min(this.state.page, this.pageCount - 1);
    }
    get pageCount() {
        return Math.max(1, Math.ceil(this.total / this.size));
    }

    // ------------------------------------------------------------ rows
    get sortedRows() {
        const { sortKey, sortDir } = this.state;
        const rows = [...this.props.data.rows];
        if (!sortKey || this.serverPaged) {
            return rows;
        }
        const numeric = this.props.data.columns.find((c) => c.key === sortKey)?.type === "number";
        const plain = (value) => (value && typeof value === "object" ? value.text : value);
        return rows.sort((a, b) => {
            const [x, y] = [plain(a[sortKey]), plain(b[sortKey])];
            const result = numeric ? (Number(x) || 0) - (Number(y) || 0) : String(x ?? "").localeCompare(String(y ?? ""));
            return result * sortDir;
        });
    }
    get rows() {
        if (this.serverPaged) {
            return this.props.data.rows;
        }
        const start = this.currentPage * this.size;
        return this.sortedRows.slice(start, start + this.size);
    }
    get showPager() {
        return this.total > this.size;
    }
    get pagerText() {
        const start = this.currentPage * this.size;
        return `${start + 1}-${Math.min(start + this.size, this.total)} / ${this.total}`;
    }
    goToPage(delta) {
        const page = Math.min(Math.max(this.currentPage + delta, 0), this.pageCount - 1);
        if (this.serverPaged) {
            this.props.setParams?.({ page: page + 1 });
        } else {
            this.state.page = page;
        }
    }

    // ------------------------------------------------------------ sorting
    isSortable(column) {
        return !this.serverPaged && column.type !== "actions";
    }
    sortBy(column) {
        this.state.page = 0;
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

    // ------------------------------------------------------------ cells
    cell(row, column) {
        const value = row[column.key];
        if (value && typeof value === "object") {
            return { text: value.text ?? "", tone: value.tone || "", sub: value.sub || "" };
        }
        return { text: formatValue(value, column.type === "number" ? "number" : "text"), tone: "", sub: "" };
    }
    actionsOf(row) {
        return (row._actions || []).filter((name) => this.rowActions[name]).map((name) => ({ name, ...this.rowActions[name] }));
    }

    // ------------------------------------------------------------ row actions
    openRecord(row) {
        const { model, id } = row._record;
        return this.action.doAction({
            type: "ir.actions.act_window",
            res_model: model,
            res_id: id,
            views: [[false, "form"]],
            target: "current",
        });
    }
    openActivities(row) {
        const { model, id, name } = row._record;
        return this.action.doAction({
            type: "ir.actions.act_window",
            name: _t("Activities: %s", name),
            res_model: "mail.activity",
            domain: [["res_model", "=", model], ["res_id", "=", id]],
            views: [[false, "list"], [false, "form"]],
            target: "current",
        });
    }
    assign(row) {
        this.dialog.add(XdAssignDialog, { record: row._record, onDone: () => this.props.reload?.() });
    }
}

registry.category("xammer_dashboard.widgets").add("table", { component: XdDataTable, span: "table" });
