"""Open the Streamlit app in a headless browser and wake it if it has gone to sleep.

Streamlit Community Cloud puts an app to sleep after a stretch with no visitors and
shows a "Yes, get this app back up!" button. A plain HTTP request does not wake it,
so this script opens the page in Chromium, clicks that button if it is there, and
waits for the app to start.

Usage: python tools/keep_awake.py [APP_URL]
"""
import sys
import time

from playwright.sync_api import sync_playwright

DEFAULT_URL = "https://momentum-scanner-tu2ekmv2kyk7hrtbzns6pm.streamlit.app/"
WAKE_TEXT = "get this app back up"


def find_wake_button(page):
    for frame in page.frames:
        btn = frame.get_by_role("button", name=WAKE_TEXT)
        try:
            if btn.count() and btn.first.is_visible():
                return btn.first
        except Exception:
            pass
    return None


def main():
    url = (sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] else DEFAULT_URL)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        print(f"Opening {url}")
        page.goto(url, wait_until="domcontentloaded", timeout=120_000)

        # The sleep page or the app takes a few seconds to render.
        btn = None
        for _ in range(15):
            btn = find_wake_button(page)
            if btn:
                break
            time.sleep(2)

        if btn:
            print("App was asleep. Clicking the wake-up button.")
            btn.click()
            # Give the app time to boot, then check the button is gone.
            deadline = time.time() + 300
            while time.time() < deadline:
                time.sleep(10)
                if not find_wake_button(page):
                    break
            time.sleep(30)
            if find_wake_button(page):
                print("The app is still showing the sleep screen after 5 minutes.")
                browser.close()
                sys.exit(1)
            print("App is waking up / awake.")
        else:
            # No sleep screen: stay a little so the visit counts as activity.
            time.sleep(20)
            print("App is awake. Visit recorded.")
        browser.close()


if __name__ == "__main__":
    main()
