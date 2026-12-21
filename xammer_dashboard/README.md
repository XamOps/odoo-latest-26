# Xammer Dashboard

Reusable dashboard framework for Odoo 19 Community (Phase 1). No department integrations.

## Install

    odoo-bin -c config/odoo.conf -d <db> -i xammer_dashboard      # upgrade: -u xammer_dashboard

Menu: **Dashboards > Dashboards** (viewer), **Dashboards > Configuration > Dashboards / Sections / Widgets** (administrators).
The addon installs no dashboards, sections or widgets: they come from addons that provide a data provider (for example `xammer_dashboard_marketing`) or are created by administrators.

## Security

* Groups: *Dashboard User* (read authorized dashboards), *Dashboard Administrator* (configure; implies User).
* A dashboard is visible to users in at least one of its Authorized Groups (implied groups count). With no group, only administrators see it.
* Enforced by ACLs and record rules on dashboard, section and widget. RPC methods `get_navigation` and `get_section_data` run as the calling user.
* Widget configuration is validated JSON data. It is never executed and never reaches SQL.

## Adding a data provider (in another module)

    class MyProvider(models.AbstractModel):
        _name = 'my.dashboard.provider'
        _inherit = ['xammer.dashboard.provider']
        _description = 'My provider'
        _provider_key = 'my_key'
        _provider_label = 'My data'
        @api.model
        def _validate_config(self, widget_type, config): ...
        @api.model
        def _get_data(self, widget_type, config, filters): ...

Do not use `sudo()` in providers. Payload formats are documented in `models/provider.py`.
New widget types: register `{component, span}` in the `xammer_dashboard.widgets` registry.

## Tests

    odoo-bin -c config/odoo.conf -d <scratch db> -i xammer_dashboard --test-tags /xammer_dashboard --stop-after-init

Browser tests need Chrome and the `websocket-client` Python package.

## Manual checklist

- [ ] Install and upgrade without errors.
- [ ] As administrator: create a dashboard, two sections, and one widget of each type; reorder with the handle; archive and restore a dashboard.
- [ ] Invalid widget JSON is rejected with a message.
- [ ] Assign a group to a dashboard: a user in that group sees it, a Dashboard User outside it does not, and a user without Dashboard User gets no Dashboards menu.
- [ ] Opening `/odoo/action-xammer_dashboard.xammer_dashboard_client_action` as an unauthorized user shows the empty state.
- [ ] Resize to desktop (>1200px) and tablet (768-1199px): the grid reflows, and the sidebar becomes a top strip below 992px.
- [ ] Date filter presets and custom range reload the data; a reversed range shows a message.
- [ ] Loading, empty (section without widgets) and error (stop the server, press Refresh) states show.

## Development data and production

* `xammer_dashboard_dev` (optional, never install in production) creates the "Executive Overview" fixtures and enables the
  static fixtures provider through the system parameter `xammer_dashboard.development_data`.
* Without that parameter the static provider is unavailable: it is hidden from the widget form and a widget bound to it shows
  "This widget is not configured". Nothing falls back to fixture data.
* Databases created by an earlier version keep their development records: `xammer_dashboard_dev` adopts them on install.
* Errors shown to users are generic. Technical details stay in the server log.
* `category` on a dashboard groups it in the sidebar. KPI payloads may carry `trend` and `comparison`; only send a trend when
  a real comparison period exists.

## Filters and widget width

* Providers declare extra filter controls with `_get_filter_definitions` (select, toggle, search). The client shows them above
  the section and sends the values in `filters['params']`; the provider validates them. The core only checks their shape.
* A table payload may carry `pagination: {total, page, page_size}` to serve pages from the server, cells may be
  `{text, tone, sub}`, a column of type `badge` renders a status pill, and `actions` renders row buttons
  (`_record` and `_actions` on each row).
* A widget has a `width` (automatic, sixth, quarter, third, half, full).
