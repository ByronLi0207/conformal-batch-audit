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
        preset.select_option("dispersed")
        assert bracket.count() == 0
        assert "scan p-value of 1" in result.inner_text()

        summary = page.locator("#sequence-input summary")
        sequence = page.locator("#sequence")
        apply = page.get_by_role("button", name="Apply sequence")
        summary.click()
        sequence.fill("0,1,0")
        summary.click()
        preset.select_option("covered")
        summary.click()
        assert sequence.input_value() == "0,1,0"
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
        assert not errors, errors
        browser.close()
    print("Browser UI: draft, invalid input, successful apply and scan p=1 checks passed.")


if __name__ == "__main__":
    main()
