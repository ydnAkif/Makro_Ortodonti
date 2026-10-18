from pathlib import Path
import json
import re

import pytest


AXE_SOURCE = Path(__file__).parents[2] / "app/static/vendor/axe.min.js"


def test_v6_uses_system_font_stack_without_web_font_downloads(page, live_server_url):
    """V6 tasarımı sistem yazı tipini kullanır: indirilecek web fontu yoktur,
    Türkçe karakterler işletim sisteminin yazı tipiyle çizilir."""
    font_requests = []
    page.on("request", lambda request: font_requests.append(request.url) if request.resource_type == "font" else None)
    page.goto(f"{live_server_url}/login")
    page.wait_for_function("document.fonts.status === 'loaded'")

    result = page.evaluate("""() => ({
        heading: getComputedStyle(document.querySelector('.login-form h2')).fontFamily,
        body: getComputedStyle(document.querySelector('.login-form > p')).fontFamily,
    })""")

    assert result["heading"].startswith("-apple-system")
    assert result["body"].startswith("-apple-system")
    assert [url for url in font_requests if "bootstrap-icons" not in url] == []


@pytest.mark.parametrize("viewport", [{"width": 400, "height": 765}, {"width": 1280, "height": 900}])
def test_authenticated_shell_has_no_serious_accessibility_violations(authenticated_page, viewport):
    page = authenticated_page
    page.set_viewport_size(viewport)
    page.reload()
    page.add_script_tag(content=AXE_SOURCE.read_text())
    result = page.evaluate(
        "async () => await axe.run(document, {runOnly: {type: 'tag', values: ['wcag2a', 'wcag2aa']}})"
    )
    serious = [v for v in result["violations"] if v["impact"] in {"serious", "critical"}]
    assert serious == [], json.dumps(serious, ensure_ascii=False, indent=2)


def test_primary_navigation_and_security_headers(authenticated_page, live_server_url):
    page = authenticated_page
    response = page.goto(f"{live_server_url}/parties/")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["content-security-policy"].startswith("default-src 'self'")
    assert response.headers["x-request-id"]
    assert page.get_by_role("heading", name="Doktorlar", exact=True).is_visible()


def test_dentist_work_order_and_makbuz_payment_critical_flow(authenticated_page, live_server_url):
    page = authenticated_page

    page.goto(f"{live_server_url}/parties/add")
    page.locator("#name").fill("Dr. Tarayıcı Hekimi")
    page.locator("#phone").fill("5554443322")
    page.get_by_role("button", name="Kaydet").click()
    page.wait_for_url(f"{live_server_url}/parties/*")
    party_id = page.url.rstrip("/").split("/")[-1]

    page.goto(f"{live_server_url}/parties/{party_id}/work-orders/add")
    page.locator("#patient_name").fill("E2E Hasta")
    page.locator("#apparatus-search").fill("E2E Muayene")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    assert page.locator("#apparatus-tags .treatment-token").count() == 1
    page.locator("#apparatus_price").fill("100")
    page.locator("#apparatus-search").focus()
    with page.expect_navigation():
        page.keyboard.press("Control+Enter")
    assert "₺100,00" in page.locator(".balance-metric").inner_text()

    page.goto(f"{live_server_url}/makbuzlar/{party_id}")
    page.wait_for_selector('a[href*="/pdf"]')
    pdf_href = page.locator('a[href*="/pdf"]').first.get_attribute("href")
    makbuz_id = pdf_href.split("/makbuzlar/")[-1].split("/")[0]

    page.goto(f"{live_server_url}/payments/{makbuz_id}/mark-paid")
    page.get_by_role("button", name="Kaydet").click()
    # V6: tahsilat numaralı fişe yönlendirir.
    page.wait_for_url(f"{live_server_url}/payments/receipts/*")
    assert page.get_by_text("₺100,00").first.is_visible()
    assert page.get_by_text("TF-", exact=False).first.is_visible()


def test_turkish_search_in_browser_filters(authenticated_page, live_server_url):
    """ASCII yazım ('pinar', 'sahin') Türkçe isimleri hem sunucu aramasında
    hem istemci tarafı filtrelerde bulmalı."""
    page = authenticated_page

    # Sunucu tarafı: diş hekimi listesi araması
    page.goto(f"{live_server_url}/parties/?search=pinar")
    assert page.locator("#parties-results").get_by_text("Dr. Pınar Şahin").first.is_visible()

    # İstemci tarafı: WhatsApp toplu mesaj kişi filtresi
    page.goto(f"{live_server_url}/whatsapp/")
    page.locator("details.disclosure-panel > summary").click()
    filter_input = page.locator("#bulk-patient-filter")
    filter_input.fill("sahin")
    pinar_row = page.locator("#bulk-patient-list .form-check", has_text="Dr. Pınar Şahin")
    other_row = page.locator("#bulk-patient-list .form-check", has_text="Dr. E2E Hekim")
    assert pinar_row.is_visible()
    assert other_row.is_hidden()


def test_parties_live_search_without_page_reload(authenticated_page, live_server_url):
    """Arama kutusuna yazınca sonuçlar sayfa YENİLENMEDEN güncellenmeli;
    tüm veritabanında Türkçe-duyarlı arama yapılmalı ('pinar' → 'Pınar')."""
    page = authenticated_page
    page.goto(f"{live_server_url}/parties/")

    # Sayfanın yeniden yüklenip yüklenmediğini anlamak için bir işaret bırak.
    page.evaluate("window.__notReloaded = true")

    page.locator("input.js-live-search").fill("pinar")

    # Sonuçlar yerinde güncellenir
    page.wait_for_function(
        "() => document.querySelectorAll('#parties-results tbody tr').length === 1",
        timeout=5000,
    )
    assert page.locator("#parties-results").get_by_text("Dr. Pınar Şahin").first.is_visible()

    # Sayfa yenilenmedi: işaret hâlâ duruyor ve odak kutuda kaldı
    assert page.evaluate("window.__notReloaded") is True
    assert page.evaluate("document.activeElement.name") == "search"
    # Adres çubuğu aramayla senkron (yenile/yer imi çalışsın)
    assert "search=pinar" in page.url


def test_statement_selection_requires_month_view(authenticated_page, live_server_url):
    from datetime import date

    page = authenticated_page
    today = date.today()
    page.goto(f"{live_server_url}/makbuzlar/?view=month&year={today.year}&month={today.month}")
    assert page.locator("#bulk-send-button").is_disabled()
    page.locator("#select-all-parties").check()
    assert page.locator("#bulk-send-button").is_enabled()
    page.goto(f"{live_server_url}/makbuzlar/?view=year&year={today.year}")
    assert page.locator("#select-all-parties").is_disabled()
    assert page.locator("#bulk-send-button").is_disabled()


@pytest.mark.parametrize("path", ["/parties/", "/parties/work-orders", "/makbuzlar/"])
def test_minimal_lists_remain_usable_on_mobile_and_dark_mode(authenticated_page, live_server_url, path):
    page = authenticated_page
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(f"{live_server_url}{path}")
    page.locator(".theme-toggle:visible").click()
    page.evaluate(
        "async () => await Promise.all(document.getAnimations().filter(a => a.effect.getTiming().iterations !== Infinity).map(a => a.finished))"
    )
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    main_view = {"/parties/": "#partiesGridView", "/parties/work-orders": ".data-table-panel"}.get(path, "table")
    assert page.locator(main_view).first.is_visible()
    page.add_script_tag(content=AXE_SOURCE.read_text())
    result = page.evaluate(
        "async () => await axe.run(document, {runOnly: {type: 'tag', values: ['wcag2a', 'wcag2aa']}})"
    )
    serious = [v for v in result["violations"] if v["impact"] in {"serious", "critical"}]
    assert serious == [], json.dumps(serious, ensure_ascii=False, indent=2)


def test_doctor_card_and_table_preference_survives_live_search(authenticated_page, live_server_url):
    page = authenticated_page
    page.goto(f"{live_server_url}/parties/")
    assert page.locator("#partiesGridView").is_visible()
    page.get_by_role("button", name="Tablo görünümü").click()
    assert page.locator("#partiesTableView").is_visible()
    page.locator("#doctor-search").fill("pinar")
    page.wait_for_function("() => document.querySelectorAll('#partiesTableView tbody tr').length === 1")
    assert page.locator("#partiesTableView").is_visible()
    page.get_by_role("button", name="Kart görünümü").click()
    assert page.locator("#partiesGridView .party-card-item").count() == 1
    page.reload()
    assert page.locator("#partiesGridView").is_visible()


def test_settings_navigation_labels_and_deep_links(authenticated_page, live_server_url):
    page = authenticated_page
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(f"{live_server_url}/settings/")
    assert page.get_by_label("Laboratuvar adı", exact=True).is_visible()
    nav = page.get_by_role("navigation", name="Ayar bölümleri")
    for name, selector in [
        ("Gönderim", "#delivery-settings"),
        ("Kullanıcılar", "#users"),
        ("Yedekleme", "#backup"),
    ]:
        nav.get_by_role("link", name=name, exact=True).click()
        assert page.locator(selector).is_visible()
        assert not page.locator("#general-settings").is_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    nav.get_by_role("link", name="Gönderim", exact=True).click()
    page.locator("#delivery-settings").get_by_role("button", name="Kaydet", exact=True).click()
    page.wait_for_url(f"{live_server_url}/settings/#delivery-settings")
    assert page.locator("#delivery-settings").is_visible()
    page.goto(f"{live_server_url}/settings/#users")
    assert page.get_by_label("Mevcut şifre", exact=True).is_visible()
    page.evaluate(
        "async () => await Promise.all(document.getAnimations().filter(a => a.effect.getTiming().iterations !== Infinity).map(a => a.finished))"
    )
    page.add_script_tag(content=AXE_SOURCE.read_text())
    result = page.evaluate(
        "async () => await axe.run(document, {runOnly: {type: 'tag', values: ['wcag2a', 'wcag2aa']}})"
    )
    serious = [v for v in result["violations"] if v["impact"] in {"serious", "critical"}]
    assert serious == [], json.dumps(serious, ensure_ascii=False, indent=2)


def test_opening_debt_and_partial_collections_from_doctor_detail(authenticated_page, live_server_url):
    page = authenticated_page
    page.goto(f"{live_server_url}/parties/add")
    page.locator("#name").fill("Dr. Borç Takibi")
    page.locator("#previous_balance").fill("4000")
    page.get_by_role("button", name="Kaydet").click()
    page.wait_for_url(f"{live_server_url}/parties/*")
    party_id = page.url.rstrip("/").split("/")[-1]

    page.locator("#main-content").get_by_role("link", name="Tahsilat al", exact=True).click()
    assert "/payments/collect" in page.url
    page.locator('input[name="paid_amount"]').fill("1500")
    assert "₺2.500,00" in page.locator("#allocation-left").inner_text()
    page.get_by_role("button", name=re.compile(r"tahsil et$")).click()
    page.wait_for_url(f"{live_server_url}/payments/receipts/*")

    page.goto(f"{live_server_url}/parties/{party_id}/work-orders/add")
    page.locator("#patient_name").fill("Borç Takibi Örnek Hasta")
    page.locator("#apparatus-search").fill("E2E Muayene")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    page.locator("#apparatus_price").fill("1000")
    page.get_by_role("button", name=re.compile(r"Kaydet$")).click()
    page.wait_for_url(f"{live_server_url}/parties/{party_id}*")
    page.locator("#main-content").get_by_role("link", name="Tahsilat al", exact=True).click()
    assert "/payments/collect" in page.url
    page.locator('input[name="paid_amount"]').fill("400")
    page.get_by_role("button", name=re.compile(r"tahsil et$")).click()
    page.wait_for_url(f"{live_server_url}/payments/receipts/*")

    page.goto(f"{live_server_url}/parties/?search=borc+takibi")
    assert page.locator("#partiesGridView").get_by_text("₺3.100,00", exact=False).is_visible()


def test_doctor_card_hover_motion_is_preserved(authenticated_page, live_server_url):
    page = authenticated_page
    page.goto(f"{live_server_url}/parties/")
    card = page.locator("#partiesGridView .party-card-item").first
    card.hover()
    page.wait_for_function(
        "() => getComputedStyle(document.querySelector('#partiesGridView .party-card-item')).transform === 'matrix(1, 0, 0, 1, 0, -3)'"
    )
