import { Chatbot } from "@im_livechat/core/common/chatbot_model";
import { patch } from "@web/core/utils/patch";
import { XAMMER_STEP_TYPES } from "@xammer_livechat_ai/core/chatbot_step_model_patch";

patch(Chatbot.prototype, {
    /**
     * The native typing indicator only lasts a few hundred milliseconds before the next step is requested.
     * For the AI steps the server waits for Gemini, so keep "typing" visible for the whole request.
     */
    async _goToNextStep() {
        if (!XAMMER_STEP_TYPES.includes(this.currentStep?.step_type)) {
            return super._goToNextStep(...arguments);
        }
        this.isTyping = true;
        try {
            return await super._goToNextStep(...arguments);
        } finally {
            this.isTyping = false;
        }
    },
});
