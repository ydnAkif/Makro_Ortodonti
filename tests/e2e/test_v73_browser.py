import json
from datetime import date


def test_editing_order_preserves_custom_price_until_explicit_reprice(authenticated_page, live_server_url):
    page = authenticated_page
    token = page.locator('meta[name="csrf-token"]').get_attribute("content")
    response = page.request.post(
        live_server_url + "/parties/1/work-orders/add",
        form={
            "csrf_token": token,
            "work_date": date.today().isoformat(),
            "patient_name": "Kurgu Özel Fiyat",
            "apparatus_type": json.dumps([dict(id=1, name="E2E Muayene", price=100, currency="TL")]),
            "apparatus_price": "175",
            "extra_price": "0",
        },
    )
    assert response.ok
    page.goto(live_server_url + "/parties/work-orders?view=all")
    page.get_by_role("link", name="Kurgu Özel Fiyat iş emrini düzenle", exact=True).click()
    page.wait_for_function("() => document.getElementById('rate-info').textContent.length > 0")
    assert page.locator("#apparatus_price").input_value() == "175.00"
    assert page.locator("#total_display").input_value() == "175,00"
    page.locator("#notes").fill("Kurgu not düzeltmesi")
    page.get_by_role("button", name="Güncelle", exact=True).click()
    page.goto(live_server_url + "/parties/work-orders?view=all")
    page.get_by_role("link", name="Kurgu Özel Fiyat iş emrini düzenle", exact=True).click()
    page.wait_for_function("() => document.getElementById('rate-info').textContent.length > 0")
    assert page.locator("#apparatus_price").input_value() == "175.00"
    assert page.locator("#total_display").input_value() == "175,00"
    page.get_by_role("button", name="Katalog fiyatıyla yeniden hesapla").click()
    page.wait_for_function("() => document.getElementById('apparatus_price').value === '50.00'")


def test_default_view_selection_and_phone_search_match_the_ui(authenticated_page, live_server_url):
    page = authenticated_page
    page.goto(live_server_url + "/parties/work-orders")
    assert (
        page.get_by_role("navigation", name="İş emri görünümü")
        .get_by_role("link", name="Tablo", exact=True)
        .get_attribute("aria-current")
        == "page"
    )
    assert page.locator("[data-bulk-bar]").is_hidden()
    page.goto(live_server_url + "/payments/collect")
    page.locator("#collect-party").fill("5551114455")
    assert page.get_by_role("option", name="Dr. Pınar Şahin", exact=False).is_visible()


def test_mobile_recent_orders_keep_amounts_in_view(authenticated_page, live_server_url):
    page = authenticated_page
    page.set_viewport_size(dict(width=390, height=844))
    page.goto(live_server_url + "/")
    assert page.locator(".overview-orders").evaluate("el => el.scrollWidth <= el.clientWidth")
