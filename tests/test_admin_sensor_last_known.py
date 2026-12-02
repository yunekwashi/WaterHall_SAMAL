"""Admin-only last-known readings through the dashboard's real refresh path."""
import datetime
import os

import pytest
from playwright.sync_api import expect

from test_browser import browser_page
from test_monitoring_ui import login, ui_page

pytestmark = pytest.mark.skipif(os.getenv('RUN_BROWSER_TESTS') != '1', reason='Opt-in Chrome')


def snapshot(at, turbidity, tds):
    return {
        'has_reading': True,
        'last_updated': at.isoformat(),
        'main_tank_level': 70,
        'turbidity_index': turbidity,
        'turbidity_index_status': 'Elevated',
        'tds_index': tds,
        'tds_index_status': 'Normal',
    }


def expect_index(page, sensor, reading, status):
    for prefix in ('admin', 'summary'):
        expect(page.locator(f'#{prefix}-{sensor}')).to_have_text(reading)
        expect(page.locator(f'#{prefix}-{sensor}-status')).to_have_text(status)


def test_admin_retains_independent_values_on_failed_refresh_and_recovers(ui_page):
    page, _, _, errors = ui_page
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    assets = snapshot(now, 6.25, 0)
    fail_refresh = False

    def all_data(route):
        if fail_refresh:
            route.fulfill(status=503, json={'error': 'Temporary test failure'})
            return
        response = route.fetch()
        body = response.json()
        body['centralAssets'] = assets
        route.fulfill(response=response, json=body)

    page.route('**/api/all-data*', all_data)
    page.clock.install()
    page.clock.set_fixed_time(now)
    login(ui_page, 'admin')
    expect_index(page, 'turbidity', '6.25', 'Elevated')
    expect_index(page, 'tds', '0.00', 'Normal')

    partial_time = now + datetime.timedelta(seconds=30)
    page.clock.set_fixed_time(partial_time)
    assets = snapshot(partial_time, None, 4.25)
    assert page.evaluate('fetchData(true)')
    expect_index(page, 'turbidity', 'Unavailable', 'Invalid sample')
    expect_index(page, 'tds', '4.25', 'Normal')

    fail_refresh = True
    assert not page.evaluate('fetchData(true)')
    expect(page.locator('#login-screen')).to_be_hidden()
    expect(page.locator('#admin-telemetry-freshness')).to_contain_text('showing last known telemetry')
    expect_index(page, 'turbidity', '6.25', 'Last known')
    expect_index(page, 'tds', '4.25', 'Last known')

    recovered_time = now + datetime.timedelta(seconds=61)
    page.clock.set_fixed_time(recovered_time)
    page.clock.run_for(1000)
    expect_index(page, 'turbidity', '6.25', 'Stale')
    expect_index(page, 'tds', '4.25', 'Last known')

    fail_refresh = False
    assets = snapshot(recovered_time, 2.5, None)
    assert page.evaluate('fetchData(true)')
    expect_index(page, 'turbidity', '2.50', 'Elevated')
    expect_index(page, 'tds', 'Unavailable', 'Invalid sample')
    expect(page.locator('#admin-telemetry-freshness')).to_have_text('Current sensor readings.')
    expect(page.locator('#admin-db-offline-banner')).to_be_hidden()
    assert errors == []


def test_admin_expiry_and_session_clear_remove_live_status_and_cached_values(ui_page):
    page, _, _, errors = ui_page
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    page.clock.install()
    page.clock.set_fixed_time(now)
    login(ui_page, 'admin')
    expect_index(page, 'turbidity', 'Awaiting data', 'Awaiting data')
    expect_index(page, 'tds', 'Awaiting data', 'Awaiting data')

    page.evaluate('data => renderReservoir(data)', snapshot(now, 6.25, 3.5))
    page.clock.set_fixed_time(now + datetime.timedelta(seconds=61))
    page.clock.run_for(1000)
    expect_index(page, 'turbidity', '6.25', 'Stale')
    expect_index(page, 'tds', '3.50', 'Stale')
    expect(page.locator('#admin-telemetry-freshness')).to_have_text('Telemetry is stale.')

    page.evaluate('clearAdminSession()')
    expect_index(page, 'turbidity', 'Awaiting data', 'Awaiting data')
    expect_index(page, 'tds', 'Awaiting data', 'Awaiting data')
    assert errors == []
