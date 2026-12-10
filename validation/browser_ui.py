"""Exercise the static audit page's presets and window behavior in Chrome."""

from pathlib import Path

from playwright.sync_api import sync_playwright


def main() -> None:
    html = Path(__file__).resolve().parents[1] / "docs" / "index.html"
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(html.as_uri())
        preset = page.locator("#batch-preset")
        bracket = page.locator("#audit-chart .window-mark")
        result = page.locator("#result")
        assert bracket.count() == 1
        details = page.get_by_text("Component and comparison p-values", exact=True)
        count_p = page.locator("#p-count")
        assert count_p.is_hidden()
        details.click()
        assert count_p.is_visible() and (count_p.get_attribute("title") or "").startswith("Exact fraction ")
        details.click()
        assert page.get_by_role("link", name="Exact browser data").count() == 0
        assert page.get_by_text("Paste a sequence", exact=True).count() == 0
        assert page.locator("math").count() == 0
        assert (page.get_by_role("link", name="Derivation").get_attribute("href") or "").endswith("paper/method.md")

        preset.select_option("dispersed")
        assert bracket.count() == 0
        assert "scan p-value of 1" in result.inner_text()
        assert "does not flag at 5% with 85.0% coverage" in result.inner_text()

        preset.select_option("clustered")
        assert bracket.count() == 1
        assert "flags at 5% with 85.0% coverage" in result.inner_text()
        page.locator("#miss").check()
        assert preset.input_value() == "custom"
        assert "82.5% coverage" in result.inner_text()
        page.locator("#position").press("Space")
        assert preset.input_value() == "clustered"
        assert "85.0% coverage" in result.inner_text()

        for width in (320, 390):
            page.set_viewport_size({"width": width, "height": 900})
            client, scroll = page.locator("html").evaluate(
                "element => [element.clientWidth, element.scrollWidth]"
            )
            assert scroll <= client, (width, scroll, client)
        assert not errors, errors
        browser.close()
    print("Browser UI: presets, point editing and narrow layouts passed.")


if __name__ == "__main__":
    main()
