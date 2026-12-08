import { ChatbotStep } from "@im_livechat/core/common/chatbot_step_model";
import { patch } from "@web/core/utils/patch";

/** Step types added by xammer_livechat_ai. Both wait for the visitor's message, like native question steps. */
export const XAMMER_STEP_TYPES = ["xammer_ai", "xammer_contact"];

patch(ChatbotStep.prototype, {
    get expectAnswer() {
        return XAMMER_STEP_TYPES.includes(this.step_type) || super.expectAnswer;
    },
});
