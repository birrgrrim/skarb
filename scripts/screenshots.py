# /// script
# requires-python = ">=3.13"
# dependencies = ["playwright>=1.50"]
# ///
"""Photograph a running demo with the installed Chrome.

    make demo LANGUAGE=uk
    uv run scripts/screenshots.py --language uk OUT_DIR

It logs in with the demo password, so it cannot photograph real books by mistake.
"""

import argparse
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

PASSWORD = "just-a-demo"
PAGES = {
    "overview": "/",
    "transactions": "/transactions",
    "accounts": "/accounts",
    "debts": "/debts",
    "income": "/business/income",
    "taxes": "/business/taxes",
    "investments": "/investments",
    "assets": "/investments/assets",
    "market": "/investments/market",
    "drafts": "/drafts",
    "report": "/report",
}


def open_page(page: Page, url: str) -> None:
    page.goto(url)
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(500)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--language", choices=("en", "uk"), default="en")
    parser.add_argument("--port", type=int, default=42013)
    options = parser.parse_args()
    base = f"http://127.0.0.1:{options.port}"
    options.out.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        for device, size in {"": (1280, 800), "-phone": (390, 844)}.items():
            context = browser.new_context(
                viewport={"width": size[0], "height": size[1]},
                device_scale_factor=2,
                locale=options.language,
                timezone_id="Europe/Kyiv",
            )
            login = context.request.post(
                f"{base}/api/auth/login", data={"password": PASSWORD}
            )
            if not login.ok:
                raise SystemExit(f"This is not a demo: {login.status} {login.text()}")
            page = context.new_page()
            for name, path in PAGES.items():
                page.unroute_all()
                if name != "drafts":
                    # Otherwise every page starts with the same reminder about them.
                    page.route("**/api/drafts*", lambda route: route.fulfill(json=[]))
                open_page(page, base + path)
                page.screenshot(
                    path=options.out / f"{name}{device}.png", full_page=True
                )
            context.close()
        browser.close()


if __name__ == "__main__":
    main()
