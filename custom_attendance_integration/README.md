# Attendance Integration

Synchronizes external attendance into the standard Odoo `hr.attendance` model (stored in Odoo's
PostgreSQL database). Sources are pluggable providers:

| Provider | Use | Code |
|---|---|---|
| Dummy API | local development, tests | `models/attendance_provider_dummy_api.py`, `models/dummy_data.py` |
| SQL Server | real biometric data (`attendanceLogs`), read-only | `models/attendance_provider_sqlserver.py` + `services/sql_server_client.py` |

```
provider._fetch_batch()  ->  validator._normalize()  ->  mapper._map_employees()
    ->  sync service creates/updates hr.attendance (ORM, PostgreSQL)  ->  attendance.sync.log
```

* Mapping: `attendanceLogs.EmployeeId` = **Biometric ID** on the employee form.
* Duplicates: each attendance stores a unique `external_ref` (`<provider code>:<employee>:<check-in UTC>`).
* Access: standard Attendance groups and record rules. Only Attendance Administrators see providers,
  run diagnostics or trigger a sync. Employees see only their own attendance.

## Database isolation

| | Odoo PostgreSQL | Biometric SQL Server |
|---|---|---|
| Used by | Odoo and every module | this module only |
| Configured in | `odoo.conf` (`db_host`, `db_port`, `db_user`, ...) | `SQL_SERVER_*` environment variables / provider form |
| Access | ORM | `services/sql_server_client.py` via pyodbc, `SELECT` only |

* The client has no Odoo import and never uses Odoo's cursor or database settings (checked by a test).
* `pyodbc` is imported only when a SQL Server provider is used, and it is **not** listed in the manifest's
  `external_dependencies`, so Odoo and this module install and run without it (the dummy provider keeps working).
* A failing or unreachable SQL Server only produces a failed sync log; other providers, Odoo and PostgreSQL continue.
* Environment variables are process-wide: any code in the Odoo process could read them. Only this module does.
  Odoo modules are not a security boundary, so keep the SQL login read-only.

## How `attendanceLogs` is interpreted

The table is a **daily summary** (one row per employee per day), not raw punches.

| Column | Used as |
|---|---|
| `AttendanceLogId` | incremental watermark (*Last Source Log ID* on the provider) |
| `EmployeeId` | employee mapping |
| `InTime` / `OutTime` | check-in / check-out (first and last punch of the day) |
| `AttendanceDate` | check: the check-in must fall on this date (configurable) |
| `InDeviceId` / `OutDeviceId` | read, informational |

* `1900-01-01 00:00:00` (or NULL) in both times = no punch (weekly off, absent, holiday): counted as *Skipped*.
* No out time: open attendance ("No Check-Out"). No in time: rejected and logged.
* `PunchRecords` is not used: its in/out labels are inconsistent, so pairing them would be guesswork.
* Only days before today (provider timezone) are read; the source is still recomputing today.
* A row whose check-in is on a different date than `AttendanceDate` is rejected and listed in the sync log.
  Disable *Reject Mismatching Dates* to import such rows.

## Configuration

Template: [`.env.example`](.env.example). Copy it **outside Git**, fill it in, `chmod 600`.
Every `SQL_SERVER_*` variable that is set overrides the matching field of the provider form.

| Variable | Meaning | Default |
|---|---|---|
| `ATTENDANCE_SOURCE` | `sqlserver` or `dummy`: providers run by the scheduled job (unset = all active) | unset |
| `SQL_SERVER_HOST` | private IP / private DNS name of the SQL Server EC2 | field |
| `SQL_SERVER_PORT` | TCP port | `1433` |
| `SQL_SERVER_DATABASE` | database name | field |
| `SQL_SERVER_USERNAME` | read-only login | field |
| `SQL_SERVER_PASSWORD` | password (**environment only**, never stored, never logged) | - |
| `SQL_SERVER_DRIVER` | ODBC driver name | `ODBC Driver 18 for SQL Server` |
| `SQL_SERVER_ENCRYPT` | `yes`/`no` | `yes` |
| `SQL_SERVER_TRUST_CERTIFICATE` | `yes` disables certificate validation (explicit, temporary decision only) | `no` |
| `SQL_SERVER_HOSTNAME_IN_CERTIFICATE` | name expected in the certificate when `SQL_SERVER_HOST` differs (SSH tunnel: `127.0.0.1`) | unset |
| `SSL_CERT_FILE` | OpenSSL trust bundle for this process (public roots + the SQL Server CA/certificate) | OpenSSL default |
| `SQL_SERVER_CONNECTION_TIMEOUT` | login timeout, seconds | `10` |
| `SQL_SERVER_QUERY_TIMEOUT` | query timeout, seconds | `30` |
| `SQL_SERVER_TABLE` | table for the standalone diagnostic (Odoo uses the provider's *Table* field) | `attendanceLogs` |

Read-only login on SQL Server (run by the DBA):

```sql
CREATE LOGIN odoo_ro WITH PASSWORD = '<strong password>', CHECK_POLICY = ON;
USE <attendance database>;
CREATE USER odoo_ro FOR LOGIN odoo_ro;
ALTER ROLE db_datareader ADD MEMBER odoo_ro;
```

## Diagnostics (read-only)

Checks, in order, stopping at the first failure: configuration, DNS, TCP port, ODBC driver, login,
database, table, required columns, SELECT permission, and warns if the login can write.
Messages never contain the password or the quoted username.

* **In Odoo:** *Attendances > Configuration > Sync Providers*, SQL Server provider, **Run Diagnostics**
  (Attendance Administrators only). The report is kept on the provider.
* **Without Odoo** (useful on a new server before deployment):
  ```bash
  set -a; . /path/to/attendance-sql.env; set +a
  python3 custom_attendance_integration/scripts/sqlserver_diagnose.py      # exit code 0 = OK
  ```
  Configuration, DNS and TCP checks work even before pyodbc is installed.

## Driver choice

`pyodbc` + **Microsoft ODBC Driver 18 for SQL Server** (with unixODBC) on both macOS and Linux:
Microsoft-supported, TLS with certificate validation, encryption on by default, same code on both OSes
(the driver is found by name, no paths). Installing `pyodbc` alone is not enough: unixODBC and the
Microsoft driver must be installed on each machine.

Alternatives considered, not adopted: `pymssql` (bundles FreeTDS so no system driver, but weaker TLS
configuration and not Microsoft-supported) and Microsoft's newer `mssql-python` (bundles its driver;
evaluate once it is established in your deployment standard). Switching would only touch
`services/sql_server_client.py`.

## Local macOS setup (Intel, Homebrew)

1. Driver and Python package (needs approval: installs system packages and accepts Microsoft's licence):
   ```bash
   brew install unixodbc
   brew tap microsoft/mssql-release https://github.com/Microsoft/homebrew-mssql-release
   HOMEBREW_ACCEPT_EULA=Y brew install msodbcsql18 mssql-tools18
   odbcinst -q -d                                   # must list [ODBC Driver 18 for SQL Server]
   ~/Developer/project/odoo/odoo19/.venv/bin/pip install pyodbc
   ~/Developer/project/odoo/odoo19/.venv/bin/python -c "import pyodbc; print(pyodbc.drivers())"
   ```
2. Network: the Mac cannot reach the SQL Server's private IP by itself. Use the company VPN / AWS Client
   VPN, or an SSH tunnel through a bastion host in the VPC
   (`ssh -N -L 127.0.0.1:14330:<sql private ip>:1433 <user>@<bastion>`, then `SQL_SERVER_HOST=127.0.0.1`,
   `SQL_SERVER_PORT=14330`). Certificate validation stays on: set `SQL_SERVER_HOSTNAME_IN_CERTIFICATE` to the DNS
   name in the SQL Server certificate (Driver 18 `HostnameInCertificate`).
   Trust store: the driver on macOS loads Homebrew `openssl@3`, whose default store may be empty; point
   `SSL_CERT_FILE` at a bundle of `/usr/local/etc/ca-certificates/cert.pem` plus the SQL Server CA (or its
   certificate if self-signed). SQL Server's auto-generated fallback certificate changes on every restart and cannot
   be validated: configure a real certificate on SQLEXPRESS.
3. Configuration: `~/Developer/project/odoo/odoo19/config/attendance-sql.env` (not tracked by Git), `chmod 600`.
4. Start Odoo with the variables (they apply only to this Odoo process):
   ```bash
   cd ~/Developer/project/odoo/odoo19 && source .venv/bin/activate
   set -a; . config/attendance-sql.env; set +a
   python odoo-bin -c config/odoo.conf -d pixel_local
   ```
5. Verify: `nc -vz <host> <port>`, the standalone diagnostic, then **Run Diagnostics** in Odoo.

## AWS EC2 Linux production

1. Microsoft ODBC Driver 18 (follow Microsoft's page for the exact distribution):
   * Ubuntu:
     ```bash
     curl -fsSL https://packages.microsoft.com/keys/microsoft.asc | sudo tee /etc/apt/trusted.gpg.d/microsoft.asc
     curl -fsSL https://packages.microsoft.com/config/ubuntu/$(lsb_release -rs)/prod.list | sudo tee /etc/apt/sources.list.d/mssql-release.list
     sudo apt-get update && sudo ACCEPT_EULA=Y apt-get install -y msodbcsql18 unixodbc
     ```
   * RHEL-compatible: add `https://packages.microsoft.com/config/rhel/<version>/prod.repo`, then
     `sudo ACCEPT_EULA=Y dnf install -y msodbcsql18 unixODBC`.
   * Check: `odbcinst -q -d`.
2. Python package in Odoo's virtualenv: `/opt/odoo/odoo-venv/bin/pip install pyodbc`.
3. Configuration: `/etc/odoo/attendance-sql.env`, owner `odoo`, mode `600`. In the Odoo systemd unit:
   `EnvironmentFile=/etc/odoo/attendance-sql.env`, then `sudo systemctl daemon-reload`.
4. Network (no public exposure):
   * Both instances in the same VPC (or peered); use the SQL Server's **private** IP.
   * SQL Server EC2 security group: inbound TCP 1433 from the Odoo EC2's security group only. Never `0.0.0.0/0`.
   * Windows Defender Firewall: inbound TCP 1433 from the Odoo EC2's private IP only.
   * SQL Server Configuration Manager > Protocols for SQLEXPRESS: TCP/IP enabled; IPAll: *TCP Dynamic Ports*
     empty, *TCP Port* `1433`; restart the SQLEXPRESS service. Enable *SQL Server and Windows Authentication mode*.
   * TLS: a certificate on SQL Server whose name matches `SQL_SERVER_HOST` and that the Odoo server trusts;
     otherwise `SQL_SERVER_TRUST_CERTIFICATE=yes` on the private network only.
5. Verify from the Odoo EC2: `nc -vz <sql private ip> 1433`, then the standalone diagnostic as the odoo user.
6. Deploy: back up the database, update the addon code, then
   `odoo-bin -c <conf> -d <db> -u custom_attendance_integration --stop-after-init` and
   `sudo systemctl restart odoo`. Then **Run Diagnostics** in Odoo.

## Initial synchronization

1. Set *Biometric ID* on each employee to their `EmployeeId`.
2. Provider: type *SQL Server*, timezone of the devices (e.g. `Asia/Kolkata`), table `attendanceLogs`,
   *Lookback Days* = how far back the first import goes.
3. **Run Diagnostics**, then **Sync Now**. Review the log: *Created*, *Skipped* (non-working days, already
   imported), *Failed* (rejected rows with the reason).
4. Later runs read only rows with `AttendanceLogId` above the watermark. If every row of a run was
   rejected (e.g. mappings missing), the watermark does not move so the rows are retried.
   *Reset Watermark* re-reads the lookback window; existing attendances are not duplicated.
5. Enable the scheduled action *Attendance: synchronize external attendance* when satisfied.

Known limitations: a row rejected in a run where other rows succeeded is not retried automatically (it
stays in the log; fix the cause, then *Reset Watermark*). `AttendanceLogId` is assumed to increase; a
source that rewrites past days in place (same ID) is not re-read after the watermark passed it.

## Local SQL Server for development (macOS, Colima)

A local SQL Server 2022 Developer Edition container replicates `attendanceLogs` with fictional data, so local
development never touches the live server. Secrets and certificates live in `odoo19/config/` (not tracked by Git).

```bash
# 1. Separate Colima profile (does not touch the default profile), then restore your docker context
colima start --profile odoo-mssql --cpu 2 --memory 4 --disk 20 --vm-type vz --arch x86_64
docker context use colima
export DOCKER_CONTEXT=colima-odoo-mssql          # only in this shell

# 2. One-time: local CA + certificate for attendance-sql.local, passwords, mssql.conf (forceencryption, TLS 1.2)
#    in odoo19/config/mssql-local/ (mode 700); copied into the data volume owned by uid 10001.
# 3. Container: published on 127.0.0.1 only, data in volume odoo-mssql-data
docker run -d --name odoo-mssql -e ACCEPT_EULA=Y -e MSSQL_PID=Developer \
  --env-file odoo19/config/mssql-local/sa.env -p 127.0.0.1:14330:1433 \
  -v odoo-mssql-data:/var/opt/mssql --memory 3g mcr.microsoft.com/mssql/server:2022-latest

# 4. Schema, read-only login (db_datareader) and dummy data. Idempotent; refuses non-local hosts.
cd odoo19 && (set -a; . config/attendance-sql.env; . config/mssql-local/sa.env; set +a
  P=../odoo-latest-26/custom_attendance_integration/scripts/local_sqlserver/manage.py
  .venv/bin/python $P setup && .venv/bin/python $P seed)        # later: seed-increment, status

# Stop / start later
docker stop odoo-mssql;  colima stop --profile odoo-mssql
colima start --profile odoo-mssql && docker --context colima-odoo-mssql start odoo-mssql
```

Seed data (`02_seed.sql`, 45 rows, IDs 10001-10045, 22-29 Nov 2026, employees 9001-9006): normal days, late
arrival, early departures, weekly offs, absences, a holiday, missing check-in, missing check-out, an invalid date
(`2026-11-31`), a check-in on the day before `AttendanceDate`, NULL times, `1900-01-01 00:00:00` no-punch rows,
and employee 9006 that has no Odoo employee. `03_seed_increment.sql` adds 30 Nov (IDs 10046-10050) to test the watermark.

TLS stays validated locally: the container uses a certificate for `attendance-sql.local` signed by a local CA;
`SQL_SERVER_HOSTNAME_IN_CERTIFICATE=attendance-sql.local` and `SSL_CERT_FILE` (public roots + local CA) are set in
`attendance-sql.env`. When loading an env file from a shell, quote values with spaces (`SQL_SERVER_DRIVER="..."`).

### What changes for production

Same code and provider; only the environment differs.

| Setting | Local development | Production |
|---|---|---|
| `SQL_SERVER_HOST` | `127.0.0.1` | Windows EC2 private IP/DNS |
| `SQL_SERVER_PORT` | `14330` | `1433` |
| `SQL_SERVER_DATABASE` | `attendance_test` | actual attendance database |
| `SQL_SERVER_USERNAME` | `odoo_attendance_ro` | production read-only login |
| `SQL_SERVER_PASSWORD` | local secret | production secret (systemd `EnvironmentFile`, mode 600) |
| `SQL_SERVER_HOSTNAME_IN_CERTIFICATE` | `attendance-sql.local` | unset if the host matches the certificate name, else the certificate's DNS name |
| `SSL_CERT_FILE` | bundle with the local dev CA | unset if the server CA is in the Linux system store; else a bundle with that CA |
| `SQL_SERVER_ENCRYPT` / `SQL_SERVER_TRUST_CERTIFICATE` | `yes` / `no` | `yes` / `no` |
| Provider *Table* | `dbo.attendanceLogs` | `attendanceLogs` (or `schema.attendanceLogs`) |
| Provider timezone | `Asia/Kolkata` | device timezone |

## Switching modes

* Local development: the *Dummy Biometric API* provider, `ATTENDANCE_SOURCE=dummy` (or unset).
* Production: `ATTENDANCE_SOURCE=sqlserver` plus the `SQL_SERVER_*` variables; archive the dummy provider.

## Troubleshooting

| Diagnostic step / symptom | Check |
|---|---|
| configuration | the listed variables; values are loaded into the Odoo process environment |
| dns | host name / private DNS; use the private IP |
| tcp | VPN or tunnel (Mac), security group, Windows Firewall, fixed TCP port on SQLEXPRESS, service running |
| driver: `pyodbc` not installed | `pip install pyodbc` in the Odoo virtualenv |
| driver: not installed / `Can't open lib` | `odbcinst -q -d`; install `msodbcsql18`; `SQL_SERVER_DRIVER` must match the listed name |
| login: Authentication failed | password, SQL authentication mode, login enabled |
| login: TLS/certificate error | trusted certificate on SQL Server, or `SQL_SERVER_TRUST_CERTIFICATE=yes` (private network only) |
| login: cannot open database | database name, `CREATE USER ... FOR LOGIN` in that database |
| table / columns | `SQL_SERVER_TABLE` / provider *Table* (use `schema.table` if ambiguous) |
| read access | `ALTER ROLE db_datareader ADD MEMBER <login>` |
| Rows *unmapped* | Biometric ID missing on the employee |
| Times shifted | provider timezone does not match the device timezone |

## Tests

```bash
odoo-bin -c <conf> -d <scratch db> -u custom_attendance_integration \
  --test-enable --test-tags /custom_attendance_integration --stop-after-init
```

SQL Server tests mock pyodbc, DNS and TCP (built from real `attendanceLogs` rows); no driver or network needed.
