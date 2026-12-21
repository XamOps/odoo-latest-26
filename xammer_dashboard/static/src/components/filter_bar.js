/** @odoo-module **/
import { Component, onWillUnmount } from "@odoo/owl";

const SEARCH_DELAY = 300;

/**
 * Filter controls declared by the data providers of the current section (see
 * XammerDashboardProvider._get_filter_definitions). It only displays definitions and reports
 * value changes; the provider decides what they mean.
 */
export class XdFilterBar extends Component {
    static template = "xammer_dashboard.XdFilterBar";
    static props = {
        definitions: Array,
        params: Object,
        onChange: Function, // (name, value)
        onReset: Function,
    };

    setup() {
        this.timer = null;
        onWillUnmount(() => clearTimeout(this.timer));
    }

    get hasActiveFilters() {
        return this.props.definitions.some((d) => {
            const value = this.props.params[d.name];
            return value !== undefined && value !== null && value !== "" && value !== false;
        });
    }

    value(definition) {
        const value = this.props.params[definition.name];
        return value === undefined || value === null ? "" : value;
    }

    onSelect(definition, ev) {
        const raw = ev.target.value;
        const numeric = definition.options.length && typeof definition.options[0].value === "number";
        this.props.onChange(definition.name, raw === "" ? null : numeric ? Number(raw) : raw);
    }

    onToggle(definition, ev) {
        this.props.onChange(definition.name, ev.target.checked || null);
    }

    onSearch(definition, ev) {
        const text = ev.target.value.trim();
        clearTimeout(this.timer);
        this.timer = setTimeout(() => this.props.onChange(definition.name, text || null), SEARCH_DELAY);
    }
}
