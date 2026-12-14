# Xammer AI Live Chat (`xammer_livechat_ai`)

AI chatbot for the **native Odoo 19 Community Live Chat**. Visitors chat in the normal website Live Chat widget;
answers come from Google Gemini, called from the Odoo server; contact details become a native CRM lead; operators
take over with native Live Chat handover.

## Requirements

- Odoo 19.0 Community. Depends on `website_livechat` and `crm_livechat` (they pull in `website`, `im_livechat`, `crm`).
- Python package `requests` (already an Odoo core requirement).
- A paid-tier Gemini API key (Google AI Studio). Free-tier prompts may be used by Google and have low rate limits.
- Outbound HTTPS from the Odoo server to `generativelanguage.googleapis.com`.

## Setup

1. **API key (server file only).** In the Odoo configuration file, section `[options]`:

   ```ini
   xammer_gemini_api_key = <your key>
   ```

   Restart Odoo. Odoo logs one warning naming the unknown option `xammer_gemini_api_key`; that is expected and the
   value is never logged. Keep the file at mode 600 and out of Git. The key is never stored in the database or sent
   to the browser.
2. Install **Xammer AI Live Chat** (Apps).
3. **Settings > Xammer AI** (administrators): check *Gemini API Key Configured*, set the model (default
   `gemini-3.8-flash`), timeout (default 20 s), your token prices (for cost estimates), daily conversations per
   visitor (default 3). Click *Test Connection*.
4. **Live Chat > Configuration > Xammer AI Knowledge**: fill in the company profile, business information, services,
   FAQs (with keywords), custom instructions, and visitor-facing texts.
5. **Live Chat > Configuration > Chatbots > Xammer Assistant**: review the steps. Then in **Live Chat > Channels >
   your channel > Rules**, add a rule with *Chatbot = Xammer Assistant* (and the URL regex of your pages). Make sure
   the website uses that channel (Website settings > Live Chat).

## Seeded script

| Seq | Step | Role |
|---|---|---|
| 10 | Text | Welcome |
| 20 | AI Answer | Answers from the knowledge. Contact capture after 3 answers, on quote/callback/demo/human requests, or when the team must follow up. Max 15 AI calls per conversation |
| 30 | Contact Capture | Name, email, phone, company, service (validated, mandatory, resumes after refresh) |
| 40 | Create Lead & Forward | Native: one lead (deduplicated), assigned to a sales team member and forwarded if available |
| 50 | AI Answer | Continues after the details were captured |
| 60 | Forward to Operator | Native handover when the visitor asks for a person later |
| 70 | AI Answer | Continues when no operator was available |

## Behaviour

- **AI turn:** last 20 messages + company profile + services + the best-matching FAQs (keyword retrieval, top N) are
  sent to Gemini; one structured call returns the reply and flags. Replies are escaped and posted as plain text by
  the chatbot partner.
- **Failures** (timeout, rate limit, bad key, network, invalid answer): the visitor gets the *AI Unavailable Reply*;
  after 2 consecutive failures, or on a contact/human request, the chat moves to contact capture. Every failure is
  logged.
- **Handover:** when an operator joins, the AI stops immediately (the widget is notified) and never answers again in
  that conversation. The conversation is not closed.
- **Limits:** AI calls per conversation (step setting, default 15): further messages get the limit text and contact
  capture, never another AI call. New conversations per visitor per rolling 24 h (setting, default 3): enforced when
  the session is created, keyed on the website visitor (fallback: guest cookie), serialized against concurrent
  requests; the visitor sees the *Daily Limit Message*.
- **Retries:** each visitor message is processed once (unique turn per message). Odoo's automatic request retries
  reuse the stored answer instead of calling Gemini again.

## Reporting

- **Live Chat > Reporting > AI Conversations**: conversations, AI responses, unanswered questions, failures, leads,
  operator handovers, by channel and date; tokens and estimated cost for administrators.
- **Live Chat > Reporting > AI Responses**: every turn with status, knowledge match, reply; tokens/cost (admins).
- **CRM**: filter *From Live Chat AI*; the lead's *Live Chat AI* tab shows the required service and the conversation.
- Native Live Chat reports keep working (bot vs. agent handling, outcome, ratings).

## Contact form

During the *Contact Capture (Xammer)* step the chat shows a form (name, email, phone, company, service; services
from the knowledge profile as a dropdown) under the current question. Visitors can fill in the form or answer the
questions one by one; the form stays prefilled with what they already typed. The server validates the form with the
same rules and error texts as the typed answers, stores the details, and posts them as the visitor's message, so the
script continues exactly as after typed answers (lead creation, handover, AI).

- Turn it off per step: chatbot step > *Show Contact Form*.
- Routes: `/xammer_livechat_ai/contact/form` and `/contact/submit` (visitor's own conversation only), plus
  `/xammer_livechat_ai/cors/...` variants with the guest token for sites that embed the widget (e.g. xammer.com).
- Live chat conversations show messages in posting order (a step can post an AI reply, an intro and a question in
  one request).

## Chat widget appearance

**Live Chat > Configuration > AI Chatbot Appearance** themes the native Live Chat widget (no separate widget).

1. Open the *Xammer* theme (created at install, dark Xammer palette) or create one.
2. Pick the channels in *Used by Channels* (or set *AI Chatbot Appearance* on the channel, Options tab).
   A channel without a theme keeps the native Odoo look.
3. Adjust the tabs: branding, launcher, header, messages, background, typography, input, forms, interactive
   elements (quick replies, cards, validation), layout, effects. The preview on the right follows unsaved
   changes (desktop / tablet / mobile; conversation / form / launcher).
4. Save. Visitors get the new theme on their next page load.

- **Theme mode**: *Dark* and *Light* apply the Xammer palettes; changing any colour switches to *Custom*.
  *Re-apply Palette* restores the palette colours, *Reset to Default* restores the whole Xammer theme.
- **Validation**: colours must be hex (`#1f2833`), sizes stay in safe ranges, texts cannot contain `<` or `>`, and
  text/icon colour pairs must meet WCAG 2.1 contrast (4.5:1 text, 3:1 icons/buttons). The *Accessibility* tab
  lists every ratio. Animations are skipped for visitors who ask to reduce motion.
- **How it works**: the theme is sent with the channel options; the widget sets it as CSS variables on its shadow
  host and `static/src/embed/appearance.scss` reads them. Images are served by
  `/xammer_livechat_ai/appearance/<id>/<field>` (public, also for external sites).
- **Limits**: the font must be loaded by the page that shows the chat (otherwise the next font of the stack is
  used). A custom launcher position (left side or other offsets) fixes the launcher: visitors cannot drag it.
  After a handover the header shows the operator instead of the chatbot name and logo.

## Access

| Role | Knowledge | AI logs | Tokens / cost | Settings | Chat appearance |
|---|---|---|---|---|---|
| Administrator (Settings) | edit | read, delete | yes | yes | edit |
| Live Chat Administrator | edit | read | no | no | edit |
| Live Chat User (operator) | read | no | no | no | no |
| Website visitor | via the chatbot only | no | no | no | sees the theme |

## Rollback

Remove the Xammer Assistant chatbot from the channel rule (Live Chat returns to operators/native scripts), or
uninstall the module (its steps are removed; leads and conversations stay).

## Production notes

Run Odoo with `workers >= 2` (plus the gevent port for the bus) and `limit_time_real` above the AI timeout: each AI
answer occupies a worker for up to the timeout.
