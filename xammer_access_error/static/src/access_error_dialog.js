/** @odoo-module **/
import { Dialog } from "@web/core/dialog/dialog";
import { WarningDialog } from "@web/core/errors/error_dialogs";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { useState } from "@odoo/owl";

/**
 * Shown for odoo.exceptions.AccessError instead of Odoo's default dialog.
 * Regular users get a neutral message. System administrators can expand the original
 * message (model, record id, rules) to diagnose the problem.
 */
export class XammerAccessErrorDialog extends WarningDialog {
    static template = "xammer_access_error.AccessErrorDialog";
    static components = { Dialog };

    setup() {
        super.setup();
        this.title = _t("Access restricted");
        this.state = useState({ showDetails: false });
        this.canSeeDetails = Boolean(user.isSystem);
        // The technical message stays available to developers in the browser console.
        console.warn("Access error:", this.message);
    }

    toggleDetails() {
        this.state.showDetails = !this.state.showDetails;
    }
}

registry
    .category("error_dialogs")
    .add("odoo.exceptions.AccessError", XammerAccessErrorDialog, { force: true });
