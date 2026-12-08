import { LivechatService } from "@im_livechat/embed/common/livechat_service";
import { patch } from "@web/core/utils/patch";

patch(LivechatService.prototype, {
    /**
     * The server refuses a new conversation with a user error when the visitor reached the daily limit.
     * Show that message instead of an error dialog, and do not open a conversation.
     */
    async _createThread() {
        try {
            return await super._createThread(...arguments);
        } catch (error) {
            const data = error?.data;
            if (data?.name === "odoo.exceptions.UserError" && data.message) {
                this.notificationService.add(data.message, { type: "warning", sticky: false });
                return undefined;
            }
            throw error;
        }
    },
});
