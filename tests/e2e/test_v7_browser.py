"""v7 arayüzünün gerçek tarayıcıdaki durum ve erişilebilirlik sözleşmesi."""

import json
from pathlib import Path

import pytest

AXE = Path(__file__).parents[2] / "app/static/vendor/axe.min.js"


def assert_accessible(page):
    page.add_script_tag(content=AXE.read_text())
    result = page.evaluate("async () => await axe.run(document, {runOnly:{type:'tag',values:['wcag2a','wcag2aa']}})")
    assert result["violations"] == [], json.dumps(result["violations"], ensure_ascii=False)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


@pytest.mark.parametrize("width", [1440, 390])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_v7_pages_accessible_at_both_widths_and_themes(authenticated_page, live_server_url, width, theme):
    page = authenticated_page
    page.set_viewport_size({"width": width, "height": 900})
    page.evaluate("theme => localStorage.setItem('makro-theme',theme)", theme)
    for path in (
        "/",
        "/parties/",
        "/parties/1?sekme=ozet",
        "/parties/1?sekme=isler",
        "/parties/1?sekme=ekstre",
        "/parties/1?sekme=odemeler",
        "/parties/1?sekme=bilgiler",
        "/parties/work-orders",
        "/makbuzlar/",
        "/makbuzlar/kapanis",
        "/whatsapp/",
        "/settings/",
        "/settings/#backup",
        "/settings/#users",
        "/reports/",
        "/parties/add",
        "/treatments/add",
        "/notifications/",
        "/einvoices/",
        "/parties/bilgi-aktarimi",
    ):
        response = page.goto(live_server_url + path.split("#")[0])
        assert response.status == 200, path
        if "#" in path:
            page.evaluate("hash => { location.hash = hash; }", path.split("#")[1])
        assert_accessible(page)


def test_v7_navigation_tabs_columns_and_recent_shortcut(authenticated_page, live_server_url):
    page = authenticated_page
    page.set_viewport_size({"width": 1440, "height": 1000})
    page.get_by_role("button", name="Kenar çubuğunu daralt").click()
    page.reload()
    page.wait_for_function("document.fonts.status === 'loaded'")
    assert page.locator("html").evaluate("e=>e.classList.contains('sidebar-is-collapsed')")
    page.get_by_role("button", name="Kenar çubuğunu genişlet").click()
    page.locator('[data-nav-group="analysis"] > summary').click()
    page.reload()
    page.wait_for_function("document.fonts.status === 'loaded'")
    assert not page.locator('[data-nav-group="analysis"]').evaluate("e=>e.open")
    page.locator('[data-nav-group="analysis"] > summary').click()
    page.goto(live_server_url + "/parties/1")
    page.locator(".doctor-tabs").get_by_role("link", name="Bilgiler", exact=True).click()
    assert "sekme=bilgiler" in page.url
    page.reload()
    page.wait_for_function("document.fonts.status === 'loaded'")
    assert page.get_by_label("Kısa not", exact=True).is_visible()
    page.goto(live_server_url + "/parties/")
    page.get_by_role("button", name="Tablo görünümü").click()
    root = page.locator('[data-table="doctors"]')
    root.locator(".table-options > summary").filter(has_text="Sütunlar").click()
    root.locator('[data-column-toggle="paid"]').uncheck()
    assert root.locator('th[data-column="paid"]').is_hidden()
    page.reload()
    page.wait_for_function("document.fonts.status === 'loaded'")
    assert page.locator('[data-table="doctors"] th[data-column="paid"]').is_hidden()
    page.locator('[data-table="doctors"] [data-select-all]').check()
    assert page.locator('[data-table="doctors"] [data-bulk-submit]').is_enabled()
    page.keyboard.press("Control+k")
    page.locator("#cmdRecent").get_by_text("Dr. E2E Hekim", exact=True).wait_for(state="visible")
    page.locator("#cmdPaletteInput").fill("E2E Hekim")
    page.locator('#cmdPaletteResults a[href*="/payments/collect?party_id="]').first.wait_for()
    page.keyboard.press("Alt+Enter")
    page.wait_for_url(live_server_url + "/payments/collect?party_id=1")


def test_dashboard_charts_follow_work_orders_without_empty_column(authenticated_page):
    page = authenticated_page
    page.set_viewport_size({"width": 1440, "height": 1000})
    page.reload()
    page.wait_for_function("document.fonts.status === 'loaded'")
    layout = page.evaluate("""() => {
        const work = document.querySelector('[aria-labelledby="recent-workorders-title"]');
        const charts = document.querySelector('.insight-grid');
        const receipts = document.querySelector('[aria-labelledby="receipts-title"]');
        return {gap: charts.getBoundingClientRect().top - work.getBoundingClientRect().bottom,
                receiptsAfterCharts: receipts.getBoundingClientRect().top >= charts.getBoundingClientRect().bottom};
    }""")
    assert 0 <= layout["gap"] <= 80
    assert layout["receiptsAfterCharts"]


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_legacy_period_payment_form_fits_mobile(authenticated_page, live_server_url, theme):
    from datetime import date

    page = authenticated_page
    token = page.locator('meta[name="csrf-token"]').get_attribute("content")
    response = page.request.post(
        live_server_url + "/parties/1/work-orders/add",
        form={
            "csrf_token": token,
            "work_date": date.today().isoformat(),
            "patient_name": "Kurgu Dar Ödeme Formu",
            "apparatus_type": "Hawley plağı",
            "apparatus_price": "100",
        },
    )
    assert response.ok
    page.set_viewport_size({"width": 390, "height": 844})
    page.evaluate("theme => localStorage.setItem('makro-theme', theme)", theme)
    page.goto(live_server_url + "/makbuzlar/1")
    page.locator('a[href$="/mark-paid"]').click()
    page.get_by_label("Tutar (₺)", exact=False).wait_for(state="visible")
    assert page.get_by_text("Toplam açık bakiye", exact=True).is_visible()
    assert_accessible(page)
