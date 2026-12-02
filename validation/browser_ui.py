"""Exercise the static audit page's draft and window behavior in Chrome."""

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
        assert page.get_by_role("link", name="Exact browser data").get_attribute("href") == "audit-data.js"
        preset.select_option("dispersed")
        assert bracket.count() == 0
        assert "scan p-value of 1" in result.inner_text()

        summary = page.locator("#sequence-input summary")
        sequence = page.locator("#sequence")
        apply = page.locator("#paste-submit")
        preset.select_option("covered")
        summary.click()
        assert sequence.input_value() == "0" * 40
        page.locator("#miss").check()
        assert sequence.input_value() == "1" + "0" * 39
        apply.click()
        assert "97.5% coverage" in result.inner_text()

        summary.click()
        sequence.fill("0,1,0")
        summary.click()
        preset.select_option("covered")
        summary.click()
        assert sequence.input_value() == "0,1,0"
        assert page.locator("#paste-conflict").is_visible()
        assert apply.inner_text() == "Replace chart with draft"
        apply.click()
        assert page.locator("#paste-error").is_visible()
        assert "100.0% coverage" in result.inner_text()

        bits = "1" * 40
        sequence.fill(bits)
        apply.click()
        assert bracket.count() == 0
        assert "0.0% coverage" in result.inner_text()
        summary.click()
        assert sequence.input_value() == bits
        assert apply.inner_text() == "Apply sequence"
        assert page.locator("#paste-conflict").is_hidden()
        for width in (320, 390):
            page.set_viewport_size({"width": width, "height": 900})
            layouts = page.locator(".equation").evaluate_all(
                "(elements) => elements.map(el => [el.clientWidth, el.scrollWidth])"
            )
            assert all(scroll <= client for client, scroll in layouts), (width, layouts)
        assert not errors, errors
        browser.close()
    print("Browser UI: edit synchronization, draft conflicts and mobile formula checks passed.")


if __name__ == "__main__":
    main()
