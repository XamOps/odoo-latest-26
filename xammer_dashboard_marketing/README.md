# Xammer Dashboard - Marketing

First department dashboard on `xammer_dashboard`. Data comes from installed Community apps only
(CRM, UTM, Website). Provider key: `marketing`. Widget configuration is `{"metric": "<name>"}`.

## Install / upgrade

    odoo-bin -c config/odoo.conf -d <db> -i xammer_dashboard_marketing
    odoo-bin -c config/odoo.conf -d <db> -u xammer_dashboard,xammer_dashboard_marketing

The dashboard and its widgets are noupdate data: edit them in Dashboards > Configuration.

## Access

* Group **Marketing Dashboard** (implies Dashboard User). The Marketing dashboard is authorized for this group;
  Dashboard Administrators see every dashboard.
* The provider also refuses users who are neither Marketing Dashboard nor Dashboard Administrator.
* Figures use the user's own rights and record rules. Give marketing users **Sales / User** (own documents:
  only their leads; all documents: every lead). Sales users can also read website visitors through `website_crm`.
  Without these rights the widgets show "not allowed to see this data".

## Metrics

| Metric | Type | Source | Definition |
|---|---|---|---|
| leads_total | KPI | crm.lead | Created up to the end of the period, lost leads included |
| leads_new | KPI | crm.lead | Created in the period (trend vs previous period) |
| leads_qualified | KPI | crm.lead | Created in the period and `type = opportunity` |
| leads_converted | KPI | crm.lead | Created in the period and `won_status = won` |
| conversion_rate | KPI | crm.lead | converted / new, percent (no value when there are no new leads) |
| website_visitors | KPI | website.visitor | Visitors first seen in the period |
| website_page_views | KPI | website.track | Tracked page views in the period |
| leads_over_time | line chart | crm.lead | New and converted leads per day (month above 92 days) |
| leads_by_source | bar chart | crm.lead, utm.source | Top 10 sources in the period; no source = "Not tracked" |
| lead_status | bar chart | crm.lead | Stage of leads created in the period, lost ones as "Lost" |
| website_traffic | line chart | website.visitor, website.track | New visitors and page views per bucket |
| recent_leads | table | crm.lead | Latest leads of the period (`limit` 1-50, default 10) |

If the CRM "Leads" feature is off, every record is an opportunity, so Qualified equals New.

## Lead tracking (section "Lead Tracking")

Source comes from the lead's **UTM medium**, set when the lead is created. Nothing is deduced from names or text.

| Source | Medium | Set by |
|---|---|---|
| Website | `utm.utm_medium_website` ("Website") | `website_crm`, on every website form lead |
| Website Chatbot | `xammer_livechat_ai.utm_medium_website_chatbot` | `xammer_livechat_ai`, on every chatbot lead (older ones are backfilled by its 19.0.1.4.0 migration) |
| Other | anything else, including no medium | the actual medium or source name is shown under "Other" |

Every card, chart and the table apply the same filters (period, source, status = CRM stage, assignee, unassigned only, search
on name/email/phone), so they always describe the same leads. Leads are read as the user: record rules apply.

| Metric | Type | Definition |
|---|---|---|
| tracking_total | KPI | Leads created in the selection (lost ones included) |
| tracking_website / tracking_chatbot | KPI | Same, from that source |
| tracking_unassigned | KPI | No salesperson (`user_id`) |
| tracking_in_progress | KPI | Open (`won_status = pending`) and not in the first stage |
| tracking_converted | KPI | `won_status = won` |
| tracking_by_source / by_stage / by_assignee / over_time | charts | Same selection |
| tracking_leads | table | 20 per page: name, email, phone, source, created, stage, salesperson, next activity, actions |

Row actions: open the CRM lead, open its activities, assign (only offered when the user may write the lead; the assignment is a
standard ORM write, so CRM rights decide).

## Not available yet

* Leads created by the chatbot before 19.0.1.4.0 that have no conversation link or AI flag stay under "Other".
* Email marketing (sent, opened, clicked): `mass_mailing` is not installed.
* Google Analytics, Search Console, LinkedIn and other social, external email platforms, marketing automation,
  campaign attribution: planned for later phases.
* Website figures cover only what Odoo Website itself tracks (visitors and tracked pages).
