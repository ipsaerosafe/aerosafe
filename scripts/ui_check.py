"""Playwright end-to-end check: screenshots of every tab and JS console errors.

Usage: python scripts/ui_check.py [base_url] [output_dir]
"""

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else "screenshots")
OUT.mkdir(parents=True, exist_ok=True)
errors: list[str] = []


def login(page, user, pwd):
    page.goto(BASE)
    page.fill("#auth-username", user)
    page.fill("#auth-password", pwd)
    page.click("#auth-submit")
    page.wait_for_selector("#app:not([hidden])")


with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    page.on(
        "console",
        lambda m: (
            errors.append(f"console.{m.type}: {m.text}")
            if m.type == "error"
            else None
        ),
    )
    page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))

    page.goto(BASE)
    page.wait_for_selector("#auth-screen:not([hidden])")
    page.screenshot(path=OUT / "0-login.png")

    login(page, "supervisor", "supervisor123")
    page.click('[data-tab="dashboard"]')
    page.click("#btn-simulate")
    page.wait_for_function("""() => {
            const kpi = document.querySelector('#kpi-aircraft');
            const text = kpi.textContent.trim();
            return text !== '–' && text !== '0';
        }""")
    page.wait_for_timeout(800)
    page.screenshot(path=OUT / "3-dashboard.png", full_page=True)

    page.click('[data-tab="map"]')
    page.wait_for_selector("#results li[data-icao]")
    page.wait_for_timeout(1500)
    page.screenshot(path=OUT / "1a-map.png")
    # pick the aircraft with the most alerts
    page.evaluate("""() => {
        const count = (el) => parseInt(el.querySelector('.pill').textContent);
        const li = [...document.querySelectorAll('#results li[data-icao]')]
          .sort((a, b) => count(b) - count(a))[0];
        li.click();
    }""")
    page.wait_for_selector("#chart-flight")
    page.wait_for_timeout(2000)
    page.screenshot(path=OUT / "1b-map-detail.png")
    print("markers:", page.locator(".plane").count())
    print(
        "alert dots on track:",
        page.locator("path.leaflet-interactive").count(),
    )

    page.click('[data-tab="alerts"]')
    page.wait_for_selector("#alerts-table tbody tr")
    page.screenshot(path=OUT / "2-alerts.png", full_page=True)
    rules_seen = page.evaluate("""() => {
            const cells = document.querySelectorAll(
                '#alerts-table tbody tr td:nth-child(3)');
            return [...new Set([...cells].map(td => td.textContent.trim()))];
        }""")
    print("rules seen in alerts table:", sorted(rules_seen))

    page.click('[data-tab="rules"]')
    page.wait_for_selector("#rules-table tbody tr")
    page.screenshot(path=OUT / "4-rules.png", full_page=True)

    # Utilisateur: supervisor-only tabs hidden
    page.click("#logout")
    page.wait_for_selector("#auth-screen:not([hidden])")
    login(page, "user", "user123")
    hidden = page.evaluate("""() => [...document.querySelectorAll('.sup-only')]
            .every(e => getComputedStyle(e).display === 'none')""")
    print("supervisor-only elements hidden for utilisateur:", hidden)
    page.click('[data-tab="alerts"]')
    page.wait_for_selector("#alerts-table tbody tr")
    print(
        "ack buttons visible for utilisateur:",
        page.locator("[data-ack]").count(),
    )
    page.screenshot(path=OUT / "5-user-alerts.png")

    # mobile layout
    mobile = browser.new_page(viewport={"width": 390, "height": 800})
    mobile.on(
        "console",
        lambda m: (
            errors.append(f"console.{m.type}: {m.text}")
            if m.type == "error"
            else None
        ),
    )
    mobile.goto(BASE)
    mobile.fill("#auth-username", "supervisor")
    mobile.fill("#auth-password", "supervisor123")
    mobile.click("#auth-submit")
    mobile.wait_for_selector("#app:not([hidden])")
    mobile.wait_for_timeout(1000)
    overflow = mobile.evaluate(
        "document.documentElement.scrollWidth > window.innerWidth"
    )
    print("mobile horizontal overflow:", overflow)
    mobile.screenshot(path=OUT / "6-mobile.png")
    browser.close()

print("JS console errors:", errors if errors else "none")
sys.exit(1 if errors else 0)
