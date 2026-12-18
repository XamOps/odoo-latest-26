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

## Not available yet

* Email marketing (sent, opened, clicked): `mass_mailing` is not installed.
* Google Analytics, Search Console, LinkedIn and other social, external email platforms, marketing automation,
  campaign attribution: planned for later phases.
* Website figures cover only what Odoo Website itself tracks (visitors and tracked pages).
