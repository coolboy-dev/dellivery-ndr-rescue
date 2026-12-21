"""Optional QA on a freshly started, disposable python -m rescue.dev instance."""
import getpass
import os
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from playwright.sync_api import expect, sync_playwright

ROOT = "http://127.0.0.1:3000"


def snap(tab, name):
    assert tab.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    tab.screenshot(path=f".local/{name}.png")


def send(tab, words):
    tab.locator(".composer input").fill(words)
    tab.locator(".send").click()


def check(browser):
    password = os.getenv("OPS_PASSWORD") or getpass.getpass("Temporary local demo password: ")
    desk = browser.new_page(viewport={"width": 1320, "height": 890},
                            http_credentials={"username": "desk", "password": password})
    phone = browser.new_page(viewport={"width": 390, "height": 780})
    errors = []
    for tab in (desk, phone):
        tab.on("pageerror", lambda error: errors.append(str(error)))
        tab.set_default_timeout(8500)
    tomorrow = datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=1)
    when = "day after tomorrow" if tomorrow.weekday() == 6 else "tomorrow"

    assert phone.goto(ROOT).ok
    snap(phone, "home")
    phone.locator('[data-demo="LOCAL-001"]').click()
    phone.wait_for_selector(".bubble")
    send(phone, when + " morning")
    expect(phone.locator(".bot").last).to_contain_text("confirm")
    snap(phone, "chat")
    assert desk.goto(ROOT + "/ops?queue=active").ok
    desk.locator(".item", has_text="LOCAL-001").click()
    snap(desk, "desk")
    desk.get_by_text("Take over", exact=True).click()
    desk.wait_for_selector(".composer")
    send(phone, "yes")
    expect(phone.locator(".day").last).to_contain_text("Delivery desk")
    expect(phone.locator(".bot")).to_have_count(2)
    send(desk, "Let me check your delivery.")
    expect(phone.locator(".operator")).to_contain_text("Let me check", timeout=8500)
    desk.get_by_text("Resume bot", exact=True).click()
    desk.wait_for_selector(".composer", state="detached")
    send(phone, when + " afternoon")
    expect(phone.locator(".bot").last).to_contain_text("afternoon")
    send(phone, "yes")
    expect(phone.locator(".bot").last).to_contain_text("booked")
    expect(desk.locator(".metrics")).to_contain_text("20.0%", timeout=8500)
    desk.set_viewport_size({"width": 360, "height": 760})
    snap(desk, "op-mobile")
    desk.locator(".back-mobile").click()
    snap(desk, "op-list")
    assert not errors, errors
    print("Customer, takeover, desk reply, release, booking and metrics passed.")


if __name__ == "__main__":
    Path(".local").mkdir(exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=shutil.which("chromium"), headless=True)
        try:
            check(browser)
        finally:
            browser.close()
