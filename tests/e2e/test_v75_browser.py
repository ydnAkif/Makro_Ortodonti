from datetime import date
import json

import pytest


def test_notification_panel_reads_without_navigation_and_preserves_tabs(authenticated_page, live_server_url):
    page = authenticated_page
    page.set_viewport_size({"width": 1440, "height": 1000})
    token = page.locator('meta[name="csrf-token"]').get_attribute("content")
    assert page.request.post(live_server_url + "/notifications/refresh", form={"csrf_token": token}).ok
    page.reload()
    dock = page.locator("[data-notification-dock]:visible")
    dock.locator(".notification-dock-toggle").click()
    row = dock.locator(".notification-preview-row").first
    was_unread = row.locator(".notification-dock-item").evaluate("el => el.classList.contains('is-unread')")
    row.locator(".notification-read-toggle").click()
    page.wait_for_function(
        "before => document.querySelector('[data-notification-dock] .notification-dock-item').classList.contains('is-unread') !== before",
        arg=was_unread,
    )
    assert page.url == live_server_url + "/"
    assert dock.locator(".notification-dock-panel").is_visible()
    assert "Son denetim:" in dock.inner_text()
    dock.get_by_role("tab", name="Son Hareketler").click()
    assert "NotificationRead" not in dock.inner_text()
    assert "notifications_last_checked_at" not in dock.inner_text()
    # The POST route still enforces CSRF for inline requests.
    action = row.locator("form").get_attribute("action")
    response = page.request.post(live_server_url + action, headers={"Accept": "application/json"})
    assert response.status == 400


def test_activity_shows_catalogue_names_and_opens_the_order(authenticated_page, live_server_url, tmp_path):
    page = authenticated_page
    token = page.locator('meta[name="csrf-token"]').get_attribute("content")
    assert page.request.post(
        live_server_url + "/parties/1/work-orders/add",
        form={
            "csrf_token": token,
            "work_date": date.today().isoformat(),
            "patient_name": "Kurgu V75 Hareket",
            "apparatus_type": json.dumps([{"name": "Kurgu V75 Plak", "price": 100, "currency": "TL"}]),
            "apparatus_price": "100",
            "extra_price": "0",
        },
    ).ok
    page.goto(live_server_url + "/notifications/?tab=hareketler")
    activities = page.get_by_role("region", name="Son hareketler listesi")
    event = activities.locator("article").filter(has_text="Kurgu V75 Hareket").first
    assert "Kurgu V75 Plak" in event.inner_text()
    assert '"price"' not in activities.inner_text()
    assert "NotificationRead" not in activities.inner_text()
    page.screenshot(path=str(tmp_path / "activity-desktop.png"), full_page=True, animations="disabled")
    event.get_by_role("link", name="Görüntüle").click()
    assert "/work-orders/" in page.url and page.url.endswith("/edit")


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_daily_workspace_layout_and_previews(authenticated_page, live_server_url, tmp_path, theme):
    page = authenticated_page
    width = 1440
    page.set_viewport_size({"width": width, "height": 844})
    page.evaluate("theme => localStorage.setItem('makro-theme', theme)", theme)
    page.goto(live_server_url + "/")
    for name in ("Tahsilat al", "İş emri ekle"):
        button = page.locator(".page-head").get_by_role("link", name=name, exact=True)
        assert button.bounding_box()["y"] + button.bounding_box()["height"] < 844
    assert page.locator(".insight-disclosure").evaluate("el => el.open")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.screenshot(path=str(tmp_path / f"dashboard-{width}-{theme}.png"), full_page=True, animations="disabled")
    page.goto(live_server_url + "/payments/")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert page.locator("[data-pending-doctor]").count() >= 1
    assert page.locator("summary a, summary button").count() == 0  # açılır satırda iç içe düğme yok
    page.screenshot(path=str(tmp_path / f"payments-{width}-{theme}.png"), full_page=True, animations="disabled")
    page.get_by_role("tab", name="Son tahsilatlar", exact=False).click()
    page.reload()
    assert page.locator("#paid-tab").get_attribute("aria-selected") == "true"
    page.goto(live_server_url + "/parties/")
    page.get_by_role("button", name="Aktarım", exact=True).click()
    assert page.get_by_role("link", name="Geçiş aktarımı", exact=False).is_visible()
