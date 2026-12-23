# Xammer Careers API

Public JSON API that lets the React website **xammer.com** show the jobs HR publishes in Odoo Recruitment and
send applications straight into Recruitment. Depends only on `hr_recruitment` and `utm` (Community).

## HR: publish a job

1. Recruitment > Configuration > Job Positions (or the Recruitment dashboard) > open or create the job.
2. Fill the native fields: **Job Position**, **Department**, **Employment Type**, **Job Location** (empty = Remote),
   **Job Description**.
3. In **Xammer.com Careers**: switch **Show on Xammer.com** on; optionally **Experience** ("2-4 years"),
   **Location on Xammer.com** ("Delhi / Remote", overrides the job location) and **Application Deadline**.
4. Save. The job appears on xammer.com within a minute (listing cache, `cache_max_age`).

A job is on the site only while: *Show on Xammer.com* is on, the job is **active** (archiving = closing the
position), the deadline (if set) is today or later, and its company is allowed (`company_ids`, empty = all).

Applications arrive as normal applicants on the job, first stage, source **Xammer.com Careers** (filter on it),
resume attached, cover letter in the chatter, privacy consent (date, IP, policy URL) on the form. Stages,
recruiters, interviews, refusal and hiring are untouched native Recruitment.

Emails (native, configurable in Recruitment):
* candidate acknowledgement: email template of the first stage (default "Recruitment: Application
  Acknowledgement" on stage *New*);
* recruiter: followers of the job with the "New Applicant" notification (the job's recruiter by default).

## Configuration (Settings > Technical > System Parameters)

| Key (`xammer_recruitment_api.` + ...) | Default | Meaning |
|---|---|---|
| `allowed_origins` | `https://xammer.com,https://www.xammer.com` | Websites allowed to call the API (CORS) and to submit applications |
| `captcha_provider` | `turnstile` | `turnstile`, `recaptcha` (v3) or `none` (**testing only**) |
| `captcha_secret` | empty | Captcha **secret** key. Better in odoo.conf: `xammer_careers_captcha_secret = ...` (wins) |
| `recaptcha_min_score` | `0.5` | Minimum reCAPTCHA v3 score |
| `max_resume_mb` | `5` | Resume size limit (hard cap 10) |
| `rate_limit_ip_per_hour` | `10` | Applications per visitor address per hour (0 = off) |
| `rate_limit_email_per_day` | `5` | Applications per email per day (0 = off) |
| `cache_max_age` | `60` | Seconds browsers/CDN may cache job lists |
| `privacy_policy_url` | `https://xammer.com/privacy-policy` | Stored with each consent |
| `company_ids` | empty | Comma-separated company ids whose jobs are public; empty = all |
| `timezone` | `Asia/Kolkata` | Calendar used for the application deadline |

With `captcha_provider` set and no secret, applications are **refused** (HTTP 503) rather than accepted unprotected.

## Server requirements

* `proxy_mode = True` in odoo.conf (Odoo behind nginx): the visitor's real IP is used for rate limiting and consent.
* nginx: `client_max_body_size 12m;` (or more) on the Odoo server block, so 5 MB resumes reach Odoo.
* nginx must not add its own `Access-Control-*` headers for `/api/v1/jobs` (Odoo sends them).
* The domain must resolve to the right database (`dbfilter`), as for the rest of Odoo.
* Optional second rate limit in nginx:
  ```nginx
  limit_req_zone $binary_remote_addr zone=careers_apply:10m rate=6r/m;
  location ~ ^/api/v1/jobs/\d+/apply$ { limit_req zone=careers_apply burst=3 nodelay; proxy_pass http://odoo; }
  ```

## API

Base: `https://<odoo host>/api/v1/jobs`. JSON, UTF-8. No cookies, no API key.

| Method | Path | Notes |
|---|---|---|
| GET | `/api/v1/jobs` | `q`, `department_id`, `employment_type_id`, `location`, `page` (1+), `limit` (1-50, default 20) |
| GET | `/api/v1/jobs/<id>` | 404 for unpublished, closed, expired or unknown jobs (same answer) |
| GET | `/api/v1/jobs/departments` | Departments with visible jobs, with `job_count` |
| GET | `/api/v1/jobs/locations` | Location labels with visible jobs (use the `name` as `location` filter) |
| GET | `/api/v1/jobs/employment-types` | Employment types with visible jobs |
| POST | `/api/v1/jobs/<id>/apply` | `multipart/form-data`, see below |

Envelope: `{"success": true, "data": ..., "meta": {...}}` or
`{"success": false, "error": {"code": "...", "message": "...", "fields": {"<field>": "..."}}}`.

Job (list items have no `description`; `summary` is plain text, 220 characters):

```json
{
  "id": 94, "slug": "devops-engineer-ci-cd-94", "title": "DevOps Engineer - CI/CD",
  "department": {"id": 26, "name": "Cloud Engineering"}, "location": "Delhi / Hybrid",
  "employment_type": {"id": 1, "name": "Permanent"}, "experience": "2-5 years",
  "summary": "Build CI/CD pipelines with GitHub Actions and Terraform. Kubernetes",
  "published_date": "2026-12-23", "deadline": null,
  "description": "<p>Build CI/CD pipelines with <b>GitHub Actions</b> and Terraform.</p><ul><li>Kubernetes</li></ul>"
}
```

`description` is sanitized by Odoo (no scripts, event handlers or styles).

### Apply

Fields: `name`*, `email`*, `phone`*, `resume`* (file: PDF, DOC or DOCX, checked by extension **and** content),
`cover_letter`, `linkedin_url` (linkedin.com), `consent`* (`true`), `captcha_token`* (unless provider `none`),
`website` (honeypot: leave empty, hide it).

```js
const data = new FormData(form);               // or data.append(...)
data.append('consent', 'true');
data.append('captcha_token', turnstileToken);
const response = await fetch(`${API}/94/apply`, { method: 'POST', body: data }); // no Content-Type header
const body = await response.json();
```

Success (also returned for a duplicate application, which is logged on the existing applicant instead):
`200 {"success": true, "data": {"message": "Thank you! Your application has been received. ..."}}`

| HTTP | `error.code` | When |
|---|---|---|
| 400 | `invalid_parameter` | Bad query parameter on a GET |
| 400 | `captcha_failed` | Captcha token missing, invalid or expired (get a new token) |
| 403 | `origin_not_allowed` | Request not sent from an allowed website |
| 404 | `not_found` | Job not visible |
| 413 / 422 | `validation_error` | `error.fields` lists each bad field (`resume` 413 when too large) |
| 429 | `rate_limited` | Too many applications; `Retry-After` header |
| 503 | `service_unavailable` | Captcha secret not configured |
| 500 | `server_error` | Unexpected; details only in the Odoo log |

### Captcha flow (Cloudflare Turnstile)

1. Create a Turnstile widget for xammer.com in Cloudflare. **Site key** -> React
   (`REACT_APP_TURNSTILE_SITE_KEY`); **secret key** -> Odoo (`xammer_careers_captcha_secret` in odoo.conf, or the
   `captcha_secret` parameter).
2. React renders the widget and sends its token as `captcha_token`. Odoo verifies it with Cloudflare.
3. A token is single-use: after an error, reset the widget.

reCAPTCHA v3 works the same way with `captcha_provider = recaptcha` and the reCAPTCHA keys.

## Tests

`odoo-bin -d <scratch db> -i xammer_recruitment_api --test-tags /xammer_recruitment_api --stop-after-init`
