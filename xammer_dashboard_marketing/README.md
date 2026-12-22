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

## Which leads are Marketing leads

One rule for every widget: **a lead is a Marketing lead when its UTM Medium is flagged as a Marketing source**
(CRM > Configuration > Marketing Sources, Dashboard Administrators only). Being in CRM, unassigned, created by hand,
assigned to a marketer or having no medium does not make a lead Marketing.

| Medium | Marketing by default | Set by |
|---|---|---|
| Website | yes | `website_crm`, on every website form lead |
| Website Chatbot | yes | `xammer_livechat_ai`, on every chatbot lead |
| Marketing Manual Entry, Marketing Campaign, Marketing Referral | yes | chosen by users in the lead form (Medium field) |
| Manual Entry | no | default for leads created by hand in the CRM form |
| Sales Manual Entry, Phone, Email, ... | no | chosen by users or other modules |
| (none) | no | imports, email gateway, API: nothing is guessed |

Existing leads are not changed. Those without a Marketing medium stay out of the Marketing figures until someone sets
their medium.

## Definitions (all Marketing leads only, lost ones included)

| Figure | Definition |
|---|---|
| Total Marketing Leads | Created up to the end of the period |
| New Marketing Leads / Marketing Leads (Lead Tracking) | Created in the period |
| Qualified Leads | New, and moved past the first CRM pipeline stage (open, won or lost) |
| Converted Leads | New, and marked won (`won_status = won`). Becoming an opportunity is not a conversion |
| Conversion rate | Converted / New |
| Leads In Progress | New, open, past the first stage |
| Status charts | CRM stage, in pipeline order; lost leads grouped under "Lost" |

Overview, Lead Pipeline and Lead Tracking use the same rule and the same period, so their totals match. KPI cards and
the bars of the source, status and salesperson charts open the leads they count (with the user's own CRM rights).

Lead Tracking filters (period, Marketing source, CRM status, salesperson, unassigned only, search on name/email/phone)
apply to its cards, charts and table together.

## Website section (Coming soon)

The section and its code are kept, but it is marked Coming soon: regular users see a notice, Dashboard Administrators a
preview. Reasons, found while checking the figures:

* Odoo counts a page view only for pages and templates with tracking enabled, and never on read-only routes. The
  xammer.com pages served by `xammer_website_core` (read-only route, untracked templates) are therefore not counted at
  all; only `/` and `/contactus` are.
* Visitors without a contact who are inactive for 60 days (`website.visitor.live.days`) are deleted by a scheduled job,
  with their page views, so past periods shrink over time.
* A day without tracked views shows 0, but that can mean "not tracked", not "no traffic".

## Not available yet

* Leads created by the chatbot before 19.0.1.4.0 that have no conversation link or AI flag stay under "Other".
* Leads created before this change without a Marketing medium are not reclassified.
* Email marketing (sent, opened, clicked): `mass_mailing` is not installed.
* Google Analytics, Search Console, LinkedIn and other social, external email platforms, marketing automation,
  campaign attribution: planned for later phases.
* Website figures cover only what Odoo Website itself tracks (visitors and tracked pages).
