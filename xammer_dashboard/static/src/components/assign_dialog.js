/** @odoo-module **/
import { Component, onWillStart, useState } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";

/**
 * Assigns a record to a user through the standard ORM write: the user's own access rights and
 * record rules decide whether it works. Nothing is bypassed.
 */
export class XdAssignDialog extends Component {
    static template = "xammer_dashboard.XdAssignDialog";
    static components = { Dialog };
    static props = {
        record: Object, // {model, id, name, user_id}
        onDone: { type: Function, optional: true },
        close: Function,
    };

    setup() {
        this.orm = useService("orm");
        this.state = useState({ users: [], userId: this.props.record.user_id ? String(this.props.record.user_id) : "", saving: false, error: "" });
        onWillStart(async () => {
            this.state.users = await this.orm.searchRead(
                "res.users",
                [["share", "=", false]],
                ["name"],
                { order: "name", limit: 200 }
            );
        });
    }

    async save() {
        this.state.saving = true;
        this.state.error = "";
        try {
            await this.orm.write(this.props.record.model, [this.props.record.id], {
                user_id: this.state.userId ? Number(this.state.userId) : false,
            });
        } catch {
            this.state.saving = false;
            this.state.error = _t("You are not allowed to assign this record.");
            return;
        }
        this.props.onDone?.();
        this.props.close();
    }
}
