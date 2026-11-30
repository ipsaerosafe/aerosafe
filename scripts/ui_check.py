"""Playwright end-to-end check: screenshots of every tab and JS errors.

Usage: python scripts/ui_check.py [base_url] [output_dir]

The demo accounts are read from SEED_* environment variables (the same
ones the application uses), with the documented demo values as fallback.
Exit code 1 if the browser console reported any JavaScript error.
"""

import os
import sys
from pathlib import Path

from playwright.sync_api import Browser, ConsoleMessage, Page, sync_playwright

DEFAULT_BASE_URL = "http://localhost:8000"
DEFAULT_OUTPUT_DIR = "screenshots"
DESKTOP = {"width": 1440, "height": 900}
MOBILE = {"width": 390, "height": 800}


def demo_account(role: str) -> tuple[str, str]:
    """Credentials of a seeded demo account.

    Args:
        role: "supervisor" or "user", as in the SEED_* variable names.

    Returns:
        A (username, password) pair.
    """
    prefix = f"SEED_{role.upper()}"
    return (
        os.environ.get(f"{prefix}_USERNAME", role),
        os.environ.get(f"{prefix}_PASSWORD", f"{role}123"),
    )


def record_errors(page: Page, errors: list[str]) -> None:
    """Append every JS console error and uncaught exception to `errors`.

    Args:
        page: browser page to watch.
        errors: list shared by all pages of the run.
    """

    def on_console(message: ConsoleMessage) -> None:
        """Keep console messages of type error only."""
        if message.type == "error":
            errors.append(f"console.error: {message.text}")

    page.on("console", on_console)
    page.on("pageerror", lambda exc: errors.append(f"pageerror: {exc}"))


def login(page: Page, base_url: str, role: str) -> None:
    """Log in through the UI form and wait for the application screen.

    Args:
        page: browser page.
        base_url: application URL.
        role: "supervisor" or "user".
    """
    username, password = demo_account(role)
    page.goto(base_url)
    page.fill("#auth-username", username)
    page.fill("#auth-password", password)
    page.click("#auth-submit")
    page.wait_for_selector("#app:not([hidden])")


def check_supervisor(page: Page, base_url: str, out: Path) -> None:
    """Simulate traffic, then capture the dashboard, map, alerts, rules.

    Args:
        page: browser page.
        base_url: application URL.
        out: folder for the screenshots.
    """
    page.goto(base_url)
    page.wait_for_selector("#auth-screen:not([hidden])")
    page.screenshot(path=out / "0-login.png")

    login(page, base_url, "supervisor")
    page.click('[data-tab="dashboard"]')
    page.click("#btn-simulate")
    page.wait_for_function("""() => {
            const kpi = document.querySelector('#kpi-aircraft');
            const text = kpi.textContent.trim();
            return text !== '–' && text !== '0';
        }""")
    page.wait_for_timeout(800)
    page.screenshot(path=out / "3-dashboard.png", full_page=True)

    page.click('[data-tab="map"]')
    page.wait_for_selector("#results li[data-icao]")
    page.wait_for_timeout(1500)
    page.screenshot(path=out / "1a-map.png")
    # The aircraft with the most alerts shows the alert dots on its track.
    page.evaluate("""() => {
        const count = (el) => parseInt(el.querySelector('.pill').textContent);
        const li = [...document.querySelectorAll('#results li[data-icao]')]
          .sort((a, b) => count(b) - count(a))[0];
        li.click();
    }""")
    page.wait_for_selector("#chart-flight")
    page.wait_for_timeout(2000)
    page.screenshot(path=out / "1b-map-detail.png")
    print("markers:", page.locator(".plane").count())
    print(
        "alert dots on track:",
        page.locator("path.leaflet-interactive").count(),
    )

    page.click('[data-tab="alerts"]')
    page.wait_for_selector("#alerts-table tbody tr")
    page.screenshot(path=out / "2-alerts.png", full_page=True)
    rules_seen = page.evaluate("""() => {
            const cells = document.querySelectorAll(
                '#alerts-table tbody tr td:nth-child(3)');
            return [...new Set([...cells].map(td => td.textContent.trim()))];
        }""")
    print("rules seen in alerts table:", sorted(rules_seen))

    page.click('[data-tab="rules"]')
    page.wait_for_selector("#rules-table tbody tr")
    page.screenshot(path=out / "4-rules.png", full_page=True)


def check_user(page: Page, base_url: str, out: Path) -> None:
    """Check that an Utilisateur does not see supervisor-only controls.

    Args:
        page: browser page (logged out first).
        base_url: application URL.
        out: folder for the screenshots.
    """
    page.click("#logout")
    page.wait_for_selector("#auth-screen:not([hidden])")
    login(page, base_url, "user")
    hidden = page.evaluate("""() => [...document.querySelectorAll('.sup-only')]
            .every(e => getComputedStyle(e).display === 'none')""")
    print("supervisor-only elements hidden for utilisateur:", hidden)
    page.click('[data-tab="alerts"]')
    page.wait_for_selector("#alerts-table tbody tr")
    print(
        "ack buttons visible for utilisateur:",
        page.locator("[data-ack]").count(),
    )
    page.screenshot(path=out / "5-user-alerts.png")


def check_mobile(
    browser: Browser, base_url: str, out: Path, errors: list[str]
) -> None:
    """Check that the phone layout has no horizontal scroll.

    Args:
        browser: running browser, used to open a phone-sized page.
        base_url: application URL.
        out: folder for the screenshots.
        errors: shared list of JS errors.
    """
    mobile = browser.new_page(viewport=MOBILE)
    record_errors(mobile, errors)
    login(mobile, base_url, "supervisor")
    mobile.wait_for_timeout(1000)
    overflow = mobile.evaluate(
        "document.documentElement.scrollWidth > window.innerWidth"
    )
    print("mobile horizontal overflow:", overflow)
    mobile.screenshot(path=out / "6-mobile.png")


def main(argv: list[str]) -> int:
    """Run every check and print a summary.

    Args:
        argv: command-line arguments without the script name.

    Returns:
        0 if no JavaScript error was reported, 1 otherwise.
    """
    base_url = argv[0] if argv else DEFAULT_BASE_URL
    out = Path(argv[1] if len(argv) > 1 else DEFAULT_OUTPUT_DIR)
    out.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport=DESKTOP)
        record_errors(page, errors)
        check_supervisor(page, base_url, out)
        check_user(page, base_url, out)
        check_mobile(browser, base_url, out, errors)
        browser.close()
    print("JS console errors:", errors if errors else "none")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
