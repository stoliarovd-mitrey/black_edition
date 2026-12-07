#!/usr/bin/env python3
"""GA4 → private Google Sheets for Caviar. No analytics data is stored in GitHub."""
import json
import os
import random
import sys
import time
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from google.oauth2 import service_account
from google.auth.transport.requests import AuthorizedSession

PROPERTIES = {"ru": "368821033", "global": "474782469"}
# Days are defined by the timezone configured for each GA4 property, not UTC.
SITE_TIMEZONES = {"ru": "Europe/Moscow", "global": "America/Los_Angeles"}
SPREADSHEET_ID = os.environ["GA4_SHEET_ID"]
SCOPES = [
    "https://www.googleapis.com/auth/analytics.readonly",
    "https://www.googleapis.com/auth/spreadsheets",
]
TABS = {
    "Daily": ["date", "site", "users", "sessions", "engagedSessions", "engagementRate", "keyEvents", "eventCount", "status"],
    "Sources": ["date", "site", "sourceMedium", "channel", "sessions", "users", "engagedSessions", "keyEvents"],
    "Countries": ["date", "site", "country", "sessions", "engagedSessions", "users", "keyEvents"],
    "LandingPages": ["date", "site", "landingPage", "sessions", "engagedSessions", "keyEvents"],
    "Events": ["date", "site", "eventName", "eventCount", "keyEvents"],
    "Checks": ["date", "site", "fetchedAtUTC", "status", "notes"],
}
REPORTS = {
    "Daily": (["date"], ["activeUsers", "sessions", "engagedSessions", "engagementRate", "keyEvents", "eventCount"]),
    "Sources": (["date", "sessionSourceMedium", "sessionDefaultChannelGroup"], ["sessions", "activeUsers", "engagedSessions", "keyEvents"]),
    "Countries": (["date", "country"], ["sessions", "engagedSessions", "activeUsers", "keyEvents"]),
    "LandingPages": (["date", "landingPage"], ["sessions", "engagedSessions", "keyEvents"]),
    "Events": (["date", "eventName"], ["eventCount", "keyEvents"]),
}
API = "https://analyticsdata.googleapis.com/v1beta"

def spreadsheet_range(tab):
    return "'" + tab.replace("'", "''") + "'!A:Z"

def iso_date(s):
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}"

def api_json(session, method, url, **kwargs):
    for attempt in range(8):
        response = session.request(method, url, timeout=100, **kwargs)
        if response.ok:
            return response.json() if response.content else {}
        if response.status_code in (429, 500, 502, 503, 504) and attempt < 7:
            # Sheets quotas reset on a minute timescale; honor Retry-After.
            retry_after = response.headers.get("Retry-After", "")
            delay = float(retry_after) if retry_after.isdigit() else 0
            if response.status_code == 429:
                delay = max(delay, 65)
            time.sleep(max(delay, min(2 ** (attempt + 1), 90)) + random.uniform(0, 2))
            continue
        raise RuntimeError(f"{method} {url}: HTTP {response.status_code}: {response.text[:700]}")

def run_report(session, property_id, dims, metrics, start, end):
    rows = []
    offset = 0
    page_size = 10000
    while True:
        body = {
            "dateRanges": [{"startDate": start, "endDate": end}],
            "dimensions": [{"name": x} for x in dims],
            "metrics": [{"name": x} for x in metrics],
            "limit": str(page_size),
            "offset": str(offset),
            "keepEmptyRows": False,
        }
        data = api_json(session, "POST", f"{API}/properties/{property_id}:runReport", json=body)
        chunk = data.get("rows", [])
        for item in chunk:
            d = [v.get("value", "") for v in item.get("dimensionValues", [])]
            m = [v.get("value", "") for v in item.get("metricValues", [])]
            rows.append((d, m))
        offset += len(chunk)
        if not chunk or offset >= int(data.get("rowCount", offset)):
            break
        if len(rows) > 200000:
            raise RuntimeError("Too many GA4 rows: refusing truncated export")
    return rows

def metric(x):
    try:
        return float(x) if "." in str(x) else int(x)
    except (ValueError, TypeError):
        return x

def to_sheet_row(tab, site, dim_values, metric_values, status="PRELIMINARY"):
    day = iso_date(dim_values[0])
    if tab == "Daily":
        return [day, site] + [metric(x) for x in metric_values] + [status]
    if tab == "Sources":
        return [day, site, dim_values[1], dim_values[2]] + [metric(x) for x in metric_values]
    if tab == "Countries":
        return [day, site, dim_values[1]] + [metric(x) for x in metric_values]
    if tab == "LandingPages":
        return [day, site, dim_values[1]] + [metric(x) for x in metric_values]
    return [day, site, dim_values[1]] + [metric(x) for x in metric_values]

def sheets_url(path):
    return f"https://sheets.googleapis.com/v4/spreadsheets/{SPREADSHEET_ID}/{path}"

def read_existing(session, tab):
    value = api_json(session, "GET", sheets_url("values/" + __import__("urllib.parse", fromlist=["quote"]).quote(spreadsheet_range(tab), safe="")),
                     params={"valueRenderOption": "UNFORMATTED_VALUE"})
    rows = value.get("values", [])
    if rows and rows[0][:len(TABS[tab])] != TABS[tab]:
        raise RuntimeError(f"Unexpected header in tab {tab}. Refusing to overwrite.")
    return rows[1:] if rows else []

def collection_window(site, collected_at_utc, bootstrap, refresh_days, full_backfill=False):
    """Use the property-local date; the current day is always incomplete.

    The most recent *completed* local calendar day remains PRELIMINARY.
    GA4 may revise even older data, so the last refresh_days days are refetched.
    """
    local_today = collected_at_utc.astimezone(ZoneInfo(SITE_TIMEZONES[site])).date()
    end = local_today - timedelta(days=1)
    start = bootstrap if full_backfill else max(bootstrap, end - timedelta(days=refresh_days - 1))
    settled_through = local_today - timedelta(days=2)
    return start, end, settled_through


def day_status(day, settled_through):
    return "OK" if date.fromisoformat(day) <= settled_through else "PRELIMINARY"


def write_batches(items, max_bytes=1_500_000, block_rows=1500):
    """Group value ranges in a bounded number of HTTP requests."""
    batch, size = [], 0
    for item in items:
        tab = item["range"].split("'")[1]
        rows = item["values"]
        for offset in range(0, len(rows), block_rows):
            block = {"range": f"'{tab}'!A{offset + 1}", "values": rows[offset:offset + block_rows]}
            block_size = len(json.dumps(block, ensure_ascii=True).encode("utf-8"))
            if block_size > max_bytes:
                raise RuntimeError(f"Single write block exceeds byte limit: {tab}")
            if batch and size + block_size > max_bytes:
                yield batch
                batch, size = [], 0
            batch.append(block)
            size += block_size
    if batch:
        yield batch


def pad_tail(item, previous_size, width):
    """Clear stale rows as part of the write, without a separate clear request."""
    result = dict(item)
    rows = item["values"]
    result["values"] = rows + [[""] * width for _ in range(max(0, previous_size - len(rows)))]
    return result


def main():
    raw = os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]
    credentials = service_account.Credentials.from_service_account_info(json.loads(raw), scopes=SCOPES)
    session = AuthorizedSession(credentials)
    now_utc = datetime.now(timezone.utc)
    bootstrap = date.fromisoformat(os.getenv("GA4_BOOTSTRAP_START", "2026-06-24"))
    refresh_days = int(os.getenv("GA4_REFRESH_DAYS", "35"))
    if refresh_days < 3:
        raise ValueError("GA4_REFRESH_DAYS must be >= 3")
    existing = {tab: read_existing(session, tab) for tab in TABS}

    # Only initial missing historical coverage forces backfill; a property-local
    # date not yet available must NEVER trigger a complete historical refetch.
    needs_bootstrap = any(not existing[t] for t in TABS)
    for site in PROPERTIES:
        daily_dates = [date.fromisoformat(str(r[0])) for r in existing["Daily"] if len(r) >= 2 and str(r[1]) == site]
        if not daily_dates or min(daily_dates) > bootstrap:
            needs_bootstrap = True

    full_backfill = os.getenv("GA4_FULL_BACKFILL", "") == "1" or needs_bootstrap
    windows = {
        site: collection_window(site, now_utc, bootstrap, refresh_days, full_backfill)
        for site in PROPERTIES
    }
    fetched = {tab: [] for tab in TABS}
    stamp = now_utc.isoformat(timespec="seconds")
    for site, property_id in PROPERTIES.items():
        start, end, settled_through = windows[site]
        if end < start:
            print(f"{site}: no completed dates to sync")
            continue
        print(f"{site}: {start}..{end} (property timezone {SITE_TIMEZONES[site]}); settled through {settled_through}")
        site_rows = {}
        for tab, (dims, metrics) in REPORTS.items():
            report = run_report(session, property_id, dims, metrics, start.isoformat(), end.isoformat())
            site_rows[tab] = [
                to_sheet_row(tab, site, d, m, day_status(iso_date(d[0]), settled_through))
                for d, m in report
            ]
            print(f"{site} {tab}: {len(report)} rows")
        for tab, rows in site_rows.items():
            fetched[tab].extend(rows)
        daily_dates = {row[0] for row in site_rows["Daily"]}
        for day_index in range((end - start).days + 1):
            day = (start + timedelta(days=day_index)).isoformat()
            observed = day in daily_dates
            status = day_status(day, settled_through) if observed else "NO_DATA"
            note = (
                "Last completed local day; GA4 can still revise it"
                if status == "PRELIMINARY"
                else "GA4 daily report present" if observed
                else "No GA4 daily row; investigate tracking, access or processing delay"
            )
            fetched["Checks"].append([day, site, stamp, status, note])
            if not observed:
                print(f"WARNING: {site} {day}: NO_DATA")

    payload = []
    for tab, header in TABS.items():
        old = [r for r in existing[tab] if len(r) >= 2 and str(r[0]) < windows.get(str(r[1]), (bootstrap,))[0].isoformat()]
        all_rows = old + fetched[tab]
        all_rows.sort(key=lambda x: (str(x[0]), str(x[1]), str(x[2]) if len(x) > 2 else ""))
        payload.append({"range": f"'{tab}'!A1", "values": [header] + all_rows})
    # Expand tab grids to fit backfill before changing any data.
    meta = api_json(session, "GET", f"https://sheets.googleapis.com/v4/spreadsheets/{SPREADSHEET_ID}",
                    params={"fields": "sheets(properties(sheetId,title,gridProperties(rowCount,columnCount)))"})
    layouts = {s["properties"]["title"]: s["properties"] for s in meta.get("sheets", [])}
    grid_updates = []
    for item in payload:
        tab = item["range"].split("'")[1]
        prop = layouts[tab]
        required = len(item["values"])
        current = int(prop["gridProperties"]["rowCount"])
        if required > current:
            grid_updates.append({"updateSheetProperties": {
                "properties": {"sheetId": prop["sheetId"], "gridProperties": {"rowCount": required + 200}},
                "fields": "gridProperties.rowCount"
            }})
    if grid_updates:
        api_json(session, "POST", f"https://sheets.googleapis.com/v4/spreadsheets/{SPREADSHEET_ID}:batchUpdate",
                 json={"requests": grid_updates})
    by_tab = {item["range"].split("'")[1]: item for item in payload}
    padded = {
        tab: pad_tail(item, len(existing[tab]) + 1, len(TABS[tab]))
        for tab, item in by_tab.items()
    }
    # Invalidate refreshed dates before touching detail tabs. If a write fails,
    # consumers cannot mistake a partly refreshed window for confirmed data.
    pending = []
    for row in by_tab["Checks"]["values"][1:]:
        site = str(row[1])
        if site in windows and str(row[0]) >= windows[site][0].isoformat():
            pending.append([row[0], site, stamp, "SYNC_IN_PROGRESS", "Detail refresh not yet committed"])
        else:
            pending.append(row)
    pending_item = pad_tail(
        {"range": "'Checks'!A1", "values": [TABS["Checks"]] + pending},
        len(existing["Checks"]) + 1, len(TABS["Checks"])
    )
    def send(batch):
        api_json(session, "POST", sheets_url("values:batchUpdate"),
                 json={"valueInputOption": "RAW", "data": batch})

    # The two small control tabs must be published together in one atomic API request.
    final = list(write_batches([padded["Daily"], padded["Checks"]]))
    if len(final) != 1:
        raise RuntimeError("Daily and Checks exceed atomic publish budget")
    for batch in write_batches([pending_item]):
        send(batch)
    details = [padded[tab] for tab in REPORTS if tab != "Daily"]
    for batch in write_batches(details):
        send(batch)
        time.sleep(2)  # Leave headroom for other collectors using the same account.
    send(final[0])
    for tab, item in by_tab.items():
        print(f"Sheet {tab}: {len(item['values']) - 1} data rows stored")
    print("Synced per-property local completed dates into private Google Sheet")

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"GA4 sync failed: {exc}", file=sys.stderr)
        sys.exit(1)
