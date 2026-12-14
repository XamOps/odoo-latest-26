/**
 * Live chat conversations: show messages in posting order.
 *
 * A chatbot step can post several bot messages in one request (AI reply, intro, question). The widget adds the
 * step's own message from the request response and the others when they arrive on the bus, so they could show up
 * out of order. Sorting by id restores the order they were posted in (temporary ids follow the last real id).
 */
import { Thread } from "@mail/core/common/thread";
import { patch } from "@web/core/utils/patch";

patch(Thread.prototype, {
    get orderedMessages() {
        const messages = super.orderedMessages;
        if (this.props.thread?.channel_type !== "livechat") {
            return messages;
        }
        const ascending = [...messages].sort((a, b) => a.id - b.id);
        return this.props.order === "asc" ? ascending : ascending.reverse();
    },
});
