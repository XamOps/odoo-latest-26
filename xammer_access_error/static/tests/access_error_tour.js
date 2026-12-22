/** @odoo-module **/
import { registry } from "@web/core/registry";

registry.category("web_tour.tours").add("xammer_access_error_tour", {
    steps: () => [
        {
            content: "The generic access dialog is shown",
            trigger: ".o_xammer_access_error",
            run() {
                const text = document.querySelector(".o_xammer_access_error").innerText;
                if (!text.includes("You don't have permission to view this content.")) {
                    throw new Error("generic message expected, got: " + text);
                }
                if (/top-secret|ir\.config_parameter|\(id=|Blame/i.test(text)) {
                    throw new Error("technical details must not be visible: " + text);
                }
                if (document.querySelector(".o_xammer_access_error_details")) {
                    throw new Error("a regular user must not get the details toggle");
                }
            },
        },
    ],
});
