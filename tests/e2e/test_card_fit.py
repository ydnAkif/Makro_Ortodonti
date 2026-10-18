import pytest


@pytest.mark.parametrize("width", [1440, 1200, 1024, 768, 390, 320])
def test_party_cards_fit_and_no_overflow(authenticated_page, live_server_url, width):
    page = authenticated_page
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(f"{live_server_url}/parties/")

    # Switch to card view if not already
    grid_btn = page.locator("#partiesViewToggle button[data-view='grid']")
    if grid_btn.is_visible():
        grid_btn.click()

    cards = page.locator("#partiesGridView .party-card-item")
    count = cards.count()
    assert count > 0, "At least one doctor card should be rendered"

    for i in range(count):
        card = cards.nth(i)
        card_box = card.bounding_box()
        assert card_box is not None

        footer = card.locator(".party-card-footer")
        if footer.is_visible():
            footer_box = footer.bounding_box()
            assert footer_box is not None
            # Footer must be strictly inside card
            assert footer_box["x"] >= card_box["x"] - 1, f"Footer left overflow at width {width}"
            assert footer_box["x"] + footer_box["width"] <= card_box["x"] + card_box["width"] + 1, (
                f"Footer right overflow at width {width}: "
                f"footer right {footer_box['x'] + footer_box['width']} > card right {card_box['x'] + card_box['width']}"
            )

            # Check detail button inside footer
            detail_btn = footer.locator(".party-card-detail")
            if detail_btn.is_visible():
                detail_box = detail_btn.bounding_box()
                assert detail_box is not None
                assert detail_box["x"] + detail_box["width"] <= card_box["x"] + card_box["width"] + 1, (
                    f"Detail button right overflow at width {width}: "
                    f"detail right {detail_box['x'] + detail_box['width']} > card right {card_box['x'] + card_box['width']}"
                )
