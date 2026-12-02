"""Nullable turbidity proposal through unchanged dashboards and polling."""
import datetime
import os
import pytest
from playwright.sync_api import expect
from backend.db_adapter import get_db
from test_browser import browser_page
from test_monitoring_ui import ui_page, login, selectors, DEVICE

pytestmark=pytest.mark.skipif(os.getenv('RUN_BROWSER_TESTS')!='1',reason='Opt-in actual Chrome checks')

@pytest.mark.parametrize('role',['admin','resident','worker'])
def test_null_turbidity_keeps_other_sensors_then_recovers(ui_page,role):
    page,origin,_,errors=ui_page
    def ingest(turbidity,tds):
        result=page.request.post(origin+'/api/iot/telemetry',headers=DEVICE,
            data={'water_level_percentage':78,'turbidity_ntu':turbidity,'tds_ppm':tds})
        assert result.status==200
        with get_db() as db:
            db.execute('SELECT water_level_percentage, turbidity_ntu, tds_ppm '
                       'FROM reservoir_quality_readings ORDER BY reading_id DESC LIMIT 1')
            assert dict(db.fetchone()) == {
                'water_level_percentage': 78, 'turbidity_ntu': turbidity, 'tds_ppm': tds,
            }
    ingest(None,137)
    page.clock.install()
    page.clock.set_fixed_time(datetime.datetime.now(datetime.timezone.utc)+datetime.timedelta(seconds=2))
    login(ui_page,role)
    level,turb,tds,tank=selectors(role)
    expect(page.locator(level)).to_have_text('78%')
    expect(page.locator(tank)).to_have_attribute('aria-valuenow','78')
    # Legacy NTU and ppm are stored independently and are not display indexes.
    unavailable = 'Unavailable' if role == 'admin' else 'N/A'
    expect(page.locator(turb)).to_have_text(unavailable)
    expect(page.locator(tds)).to_have_text(unavailable)
    for value in [0,2.31,None]:
        ingest(value,None)
        page.clock.set_fixed_time(datetime.datetime.now(datetime.timezone.utc)+datetime.timedelta(seconds=2))
        with page.expect_response(lambda response: '/api/all-data' in response.url
                                  and response.request.method == 'GET') as refreshed:
            page.clock.fast_forward(60000)
        refreshed.value.finished()
        expect(page.locator(turb)).to_have_text(unavailable)
        expect(page.locator(level)).to_have_text('78%')
        expect(page.locator(tds)).to_have_text(unavailable)
    assert errors==[]
