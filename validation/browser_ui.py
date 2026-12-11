"""Exercise the static audit page's presets and pasted batches in Chrome."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright


def check_favicon(page) -> None:
    icon = page.locator('head link[rel~="icon"][href]')
    assert icon.count() == 1, "Expected one favicon link."
    assert icon.evaluate(
        """async link => {
            const image = new Image();
            image.src = link.href;
            await image.decode();
            return image.naturalWidth > 0;
        }"""
    )


def check_pasted_batch(page) -> None:
    flags = [int(position in (4, 13, 14, 15, 16, 17)) for position in range(1, 41)]
    digits = "".join(map(str, flags))
    with TemporaryDirectory() as workspace:
        calibration = Path(workspace) / "calibration.csv"
        batch = Path(workspace) / "batch.csv"
        # Scores of 0 and 40 fall strictly on either side of the cutoff at 36.
        calibration.write_text("score\n" + "".join(f"{n}\n" for n in range(1, 40)), encoding="utf-8")
        batch.write_text("score\n" + "".join(f"{40 * flag}\n" for flag in flags), encoding="utf-8")
        run = subprocess.run(
            [sys.executable, "-m", "conformal_batch_audit.cli", "check",
             "--calibration", str(calibration), "--batch", str(batch),
             "--coverage", "0.9", "--windows", "4,7", "--alpha", "0.05", "--json"],
            capture_output=True, text=True, check=False,
        )
        assert run.returncode in (0, 1), run.stderr
        report = json.loads(run.stdout)

    page.get_by_text("Use your own batch", exact=True).click()
    field = page.get_by_label("Ordered miss flags")
    apply = page.get_by_role("button", name="Check this batch")
    result = page.locator("#result")
    before = result.inner_text()
    for invalid in ("0,1", digits[:-1] + "2", digits[:10] + ",," + digits[10:]):
        field.fill(invalid)
        apply.click()
        assert field.get_attribute("aria-invalid") == "true"
        assert page.locator("#batch-input-status").inner_text() == "Enter exactly 40 flags, each 0 or 1."
        assert result.inner_text() == before

    blocks = [digits[start:start + 10] for start in range(0, 40, 10)]
    for pasted in (
        "\n".join(",".join(block) for block in blocks),
        digits,
        " ".join(digits),
        " ".join(blocks),
        ",".join(blocks),
        "\n".join(blocks),
        f"{blocks[0]}, {blocks[1]}\n{blocks[2]}\t{blocks[3]}",
    ):
        page.locator("#batch-preset").select_option("clustered")
        field.fill(pasted)
        apply.click()
        assert field.get_attribute("aria-invalid") is None, repr(pasted)
        assert page.locator("#batch-input-status").inner_text() == "Batch loaded."
        assert page.locator("#batch-preset").input_value() == "custom"
        exact = report["p_values"]["product"]["exact"]
        assert page.locator("#p-product").get_attribute("title") == f"Exact fraction {exact}"
        assert f'{report["coverage"]:.1%} coverage' in result.inner_text()
        assert result.inner_text().startswith(
            "The product test flags" if report["alert"] else "The product test does not flag"
        )
        start, end, misses = report["strongest_window"]
        window = f"{misses} misses across {end - start + 1} positions in the strongest window ({start}–{end})"
        assert window in result.inner_text()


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
        check_pasted_batch(page)

        for width in (320, 390):
            page.set_viewport_size({"width": width, "height": 900})
            client, scroll = page.locator("html").evaluate(
                "element => [element.clientWidth, element.scrollWidth]"
            )
            assert scroll <= client, (width, scroll, client)
        assert not errors, errors
        check_favicon(page)
        browser.close()
    print("Browser UI: presets, point editing, pasted batch CLI parity, narrow layouts and favicon passed.")


if __name__ == "__main__":
    main()
