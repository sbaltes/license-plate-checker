#!/usr/bin/env python3
"""MTK License Plate Availability Checker.

Batch-checks desired license plate combinations on the Hessen
kfzonline.ekom21.de portal using Playwright browser automation.
"""

import argparse
import asyncio
import csv
import random
import sys
from datetime import datetime

from playwright.async_api import async_playwright
from playwright_stealth import Stealth


DEFAULT_OE = "00.00.06.436000"
BASE_URL = "https://kfzonline.ekom21.de/kfzonline.public/start.html?oe={oe}"

DISTRICTS = {
    "MTK": ("Main-Taunus-Kreis", "00.00.06.436000"),
    "F":   ("Frankfurt am Main", "00.00.06.412000"),
    "WI":  ("Wiesbaden", "00.00.06.411000"),
    "GG":  ("Groß-Gerau", "00.00.05.113000"),
    "ERB": ("Odenwaldkreis", "00.00.06.437000"),
    "RÜD": ("Rheingau-Taunus-Kreis", "00.00.06.439000"),
    "VB":  ("Vogelsbergkreis", "00.00.06.535000"),
}

# Timing
MIN_DELAY = 2.0
MAX_DELAY = 5.0
SESSION_REFRESH_INTERVAL = 50

# Recovery
MAX_CONSECUTIVE_ERRORS = 3
MAX_RECOVERY_ATTEMPTS = 3
RECOVERY_WAIT = 10

CSV_FIELDNAMES = ["plate", "district", "letters", "number", "status"]


def resolve_oe(district: str | None, oe: str | None) -> str:
    """Resolve a district code or raw oe code to an oe code."""
    if oe:
        return oe
    code = (district or "MTK").upper()
    if code in DISTRICTS:
        return DISTRICTS[code][1]
    return code


def district_label(oe: str) -> str:
    """Return a human-readable label for the given oe code."""
    for code, (name, oe_code) in DISTRICTS.items():
        if oe_code == oe:
            return f"{code} ({name})"
    return oe


def parse_args():
    parser = argparse.ArgumentParser(
        description="Check license plate availability on kfzonline.ekom21.de"
    )
    parser.add_argument(
        "--letters",
        help="Comma-separated letter combinations, e.g. AB,CD,XY",
    )
    parser.add_argument(
        "--numbers",
        help="Number range, e.g. 1-999 or 1,5,10-50",
    )
    parser.add_argument(
        "--district",
        default="MTK",
        help="District code, e.g. MTK, F, WI (default: MTK)",
    )
    parser.add_argument(
        "--oe",
        help="Raw registration office code (overrides --district)",
    )
    parser.add_argument(
        "--output",
        help="CSV output file path",
    )
    parser.add_argument(
        "--min-delay",
        type=float,
        default=MIN_DELAY,
        help=f"Minimum delay between checks in seconds (default: {MIN_DELAY})",
    )
    parser.add_argument(
        "--max-delay",
        type=float,
        default=MAX_DELAY,
        help=f"Maximum delay between checks in seconds (default: {MAX_DELAY})",
    )
    parser.add_argument(
        "--headed",
        action="store_true",
        help="Run browser in headed mode (visible window)",
    )
    return parser.parse_args()


def interactive_input():
    """Prompt user for input when no CLI args given."""
    print("=== License Plate Availability Checker ===\n")

    print("Available districts:")
    for code, (name, _) in DISTRICTS.items():
        default_tag = " (default)" if code == "MTK" else ""
        print(f"  {code:<4} - {name}{default_tag}")
    print()

    district = input("District [MTK]: ").strip()
    if not district:
        district = "MTK"
    oe = resolve_oe(district=district, oe=None)

    letters = input("Letter combinations (1-2 chars, comma-separated, e.g. AB,CD,XY): ").strip()
    if not letters:
        print("Error: letters are required.")
        sys.exit(1)

    numbers = input("Number range (e.g. 1-99 or 1,5,10-50): ").strip()
    if not numbers:
        print("Error: numbers are required.")
        sys.exit(1)

    return oe, letters, numbers


def parse_letters(letters_str: str) -> list[str]:
    """Parse comma-separated letter combinations."""
    return [l.strip().upper() for l in letters_str.split(",") if l.strip()]


def parse_numbers(numbers_str: str) -> list[int]:
    """Parse number ranges like '1-99' or '1,5,10-50'."""
    result = []
    for part in numbers_str.split(","):
        part = part.strip()
        if "-" in part:
            start, end = part.split("-", 1)
            start, end = int(start), int(end)
            result.extend(range(start, end + 1))
        else:
            result.append(int(part))
    return sorted(set(result))


def generate_combinations(
    letters: list[str], numbers: list[int]
) -> list[tuple[str, int]]:
    """Generate all (letters, number) combinations."""
    return [(l, n) for l in letters for n in numbers]


class PlateChecker:
    def __init__(self, oe: str, min_delay: float = MIN_DELAY,
                 max_delay: float = MAX_DELAY, headed: bool = False):
        self.oe = oe
        self.min_delay = min_delay
        self.max_delay = max_delay
        self.headed = headed
        self.district = ""
        self.playwright = None
        self.browser = None
        self.page = None
        self.checks_since_refresh = 0

    async def setup(self):
        """Launch browser and navigate to the portal."""
        self.playwright = await async_playwright().start()
        self.browser = await self.playwright.chromium.launch(
            headless=not self.headed,
        )
        context = await self.browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1280, "height": 800},
            locale="de-DE",
        )
        stealth = Stealth()
        await stealth.apply_stealth_async(context)
        self.page = await context.new_page()
        await self._navigate_to_start()

    async def _dump_debug(self, label: str):
        """Save screenshot and HTML to /tmp for debugging."""
        try:
            await self.page.screenshot(path=f"/tmp/plate_debug_{label}.png")
            html = await self.page.content()
            with open(f"/tmp/plate_debug_{label}.html", "w", encoding="utf-8") as f:
                f.write(html)
            print(f"Debug files saved: /tmp/plate_debug_{label}.png and .html")
        except Exception as e:
            print(f"Warning: Could not save debug files: {e}")

    async def _dismiss_cookie_banner(self):
        """Try to dismiss cookie consent banners common on German government sites."""
        for text in ["Akzeptieren", "Alle akzeptieren", "Zustimmen"]:
            try:
                btn = self.page.locator(f"text={text}")
                await btn.first.wait_for(state="visible", timeout=3000)
                await btn.first.click()
                await self.page.wait_for_load_state("networkidle")
                return
            except Exception:
                continue

    async def _navigate_to_start(self):
        """Navigate to the start page and reach the WKZ plate entry page."""
        url = BASE_URL.format(oe=self.oe)
        print(f"Navigating to {url} ...")
        await self.page.goto(url, wait_until="networkidle")
        await self.page.wait_for_load_state("networkidle")

        await self._dismiss_cookie_banner()
        await self._navigate_to_wkz()

    async def _fill_antragsteller(self):
        """Fill in the applicant form and accept privacy consent."""
        # Wait for the name field to appear
        name_input = self.page.locator("input.gwt-TextBox")
        try:
            await name_input.first.wait_for(state="visible", timeout=10000)
        except Exception:
            # No applicant form — maybe the portal skips this step
            return

        await name_input.first.fill("Plate Check")

        # Check the privacy consent checkbox
        consent_checkbox = self.page.locator("label", has_text="Ja, ich stimme zu")
        await consent_checkbox.click()

        # Click "Weiter" to proceed
        weiter_btn = self.page.locator("button", has_text="Weiter")
        await weiter_btn.click()
        await self.page.wait_for_load_state("networkidle")

    async def _navigate_to_wkz(self):
        """Click through to the Wunschkennzeichen entry page."""
        # The portal shows cards with a title and a "Start" action link.
        # Find the card containing "Wunschkennzeichen" and click its "Start" link.
        wkz_card = self.page.locator(".card", has_text="Wunschkennzeichen")
        try:
            await wkz_card.first.wait_for(state="visible", timeout=15000)
            start_link = wkz_card.first.locator(".card-action a")
            await start_link.click()
        except Exception:
            # Fallback: try the side nav link
            wkz_nav = self.page.locator("#SideNav-572 a", has_text="WUNSCHKENNZEICHEN")
            try:
                await wkz_nav.first.wait_for(state="visible", timeout=5000)
                await wkz_nav.first.click()
            except Exception:
                print("Warning: Could not find WKZ link, trying to proceed anyway...")

        await self.page.wait_for_load_state("networkidle")

        # Step 1: Fill in the applicant form (name + privacy consent)
        await self._fill_antragsteller()

        # Wait for the plate entry fields to appear (step 2)
        try:
            await self.page.wait_for_selector(
                ".kfzonline-KennzeichenGrossEb", timeout=15000
            )
        except Exception:
            await self._dump_debug("wkz_timeout")
            raise RuntimeError(
                "Timed out waiting for plate entry fields. "
                "Check /tmp/plate_debug_wkz_timeout.png and .html for details."
            )

        # Read the district prefix from the Uz select field
        uz_select = self.page.locator(".kfzonline-KennzeichenGrossUz select")
        try:
            self.district = await uz_select.input_value()
        except Exception:
            self.district = ""

        if self.district:
            print(f"District prefix: {self.district}")
        else:
            print("Warning: Could not detect district prefix.")

    async def check_plate(self, letters: str, number: int) -> str | None:
        """Check a single plate combination.

        Returns 'AVAILABLE', 'TAKEN', or None on error.
        """
        plate_str = f"{self.district}-{letters} {number}"

        try:
            # Clear and fill the letters field
            eb_input = self.page.locator("input.kfzonline-KennzeichenGrossEb")
            await eb_input.click()
            await eb_input.fill("")
            await eb_input.fill(letters)

            # Clear and fill the numbers field
            en_input = self.page.locator("input.kfzonline-KennzeichenGrossEn")
            await en_input.click()
            await en_input.fill("")
            await en_input.fill(str(number))

            # Click the search button
            search_btn = self.page.locator(".kfzonline-AkzSucheButton")
            await search_btn.click()

            # Wait for results — either available plates or an error hint
            try:
                await self.page.wait_for_selector(
                    ".kfzonline-KennzeichenKleinSchild, "
                    ".classUserHintSizeNormal-error",
                    timeout=10000,
                )
            except Exception:
                pass

            # Check for available plate variants
            items = self.page.locator(".kfzonline-KennzeichenKleinSchild")
            if await items.count() > 0:
                return "AVAILABLE"

            # Check for error message (plate taken / not found)
            error_el = self.page.locator(".classUserHintSizeNormal-error")
            if await error_el.count() > 0:
                return "TAKEN"

            # If we can't determine — report as unknown
            await self._dump_debug("unknown_result")
            print(f"  {plate_str} -> UNKNOWN RESULT (could not parse response)")
            return None

        except Exception as e:
            print(f"  {plate_str} -> ERROR: {e}")
            return None

    async def _recover_session(self):
        """Attempt to recover from connection errors with backoff."""
        for attempt in range(1, MAX_RECOVERY_ATTEMPTS + 1):
            wait = RECOVERY_WAIT * attempt
            print(f"\n[Connection issue — waiting {wait}s, "
                  f"attempt {attempt}/{MAX_RECOVERY_ATTEMPTS}...]")
            await asyncio.sleep(wait)
            try:
                await self._navigate_to_start()
                self.checks_since_refresh = 0
                print("[Session recovered]\n")
                return True
            except Exception:
                # Page/browser might be dead, try full restart
                try:
                    await self.cleanup()
                    await self.setup()
                    print("[Session recovered (browser restarted)]\n")
                    return True
                except Exception:
                    continue
        return False

    async def _refresh_session(self):
        """Reload the page to prevent session timeout."""
        print("\n[Refreshing session...]\n")
        try:
            await self._navigate_to_start()
            self.checks_since_refresh = 0
        except Exception:
            if not await self._recover_session():
                raise ConnectionError("Failed to refresh session — connection lost.")

    async def check_all(
        self, combinations: list[tuple[str, int]], output: str | None = None
    ) -> list[dict]:
        """Check all combinations with delays. Returns list of result dicts.

        If output is given, results are written incrementally to that CSV file
        so that partial results survive crashes.
        """
        results = []
        total = len(combinations)
        consecutive_errors = 0
        csv_file = None
        csv_writer = None

        if output:
            csv_file = open(output, "w", newline="", encoding="utf-8")
            csv_writer = csv.DictWriter(csv_file, fieldnames=CSV_FIELDNAMES)
            csv_writer.writeheader()
            csv_file.flush()

        try:
            for i, (letters, number) in enumerate(combinations, 1):
                # Session refresh
                if self.checks_since_refresh >= SESSION_REFRESH_INTERVAL:
                    try:
                        await self._refresh_session()
                    except ConnectionError:
                        print(f"\nConnection lost after {len(results)} check(s).")
                        break

                plate_str = f"{self.district}-{letters} {number}"
                status = await self.check_plate(letters, number)
                self.checks_since_refresh += 1

                if status:
                    consecutive_errors = 0
                    marker = "✓" if status == "AVAILABLE" else "✗"
                    print(f"  [{i}/{total}] {plate_str:<20} -> {status} {marker}")
                else:
                    consecutive_errors += 1
                    if consecutive_errors >= MAX_CONSECUTIVE_ERRORS:
                        print(f"\n{MAX_CONSECUTIVE_ERRORS} consecutive errors "
                              "— attempting recovery...")
                        if await self._recover_session():
                            consecutive_errors = 0
                        else:
                            print(f"\nConnection lost after {len(results)} check(s).")
                            break

                result = {
                    "plate": plate_str,
                    "district": self.district,
                    "letters": letters,
                    "number": number,
                    "status": status or "ERROR",
                }
                results.append(result)

                if csv_writer:
                    csv_writer.writerow(result)
                    csv_file.flush()

                # Random delay (skip after last check)
                if i < total:
                    delay = random.uniform(self.min_delay, self.max_delay)
                    await asyncio.sleep(delay)
        finally:
            if csv_file:
                csv_file.close()

        return results

    async def cleanup(self):
        """Close browser and playwright."""
        if self.browser:
            await self.browser.close()
        if self.playwright:
            await self.playwright.stop()


def write_csv(results: list[dict], path: str):
    """Write results to CSV file."""
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_FIELDNAMES)
        writer.writeheader()
        writer.writerows(results)
    print(f"\nResults written to {path}")


def print_summary(results: list[dict]):
    """Print a summary of available plates."""
    available = [r for r in results if r["status"] == "AVAILABLE"]
    taken = [r for r in results if r["status"] == "TAKEN"]
    errors = [r for r in results if r["status"] not in ("AVAILABLE", "TAKEN")]

    print("\n" + "=" * 50)
    print("SUMMARY")
    print("=" * 50)
    print(f"Total checked: {len(results)}")
    print(f"Available:     {len(available)}")
    print(f"Taken:         {len(taken)}")
    if errors:
        print(f"Errors:        {len(errors)}")

    if available:
        print("\nAvailable plates:")
        for r in available:
            print(f"  {r['plate']}")


async def async_main():
    args = parse_args()

    # Determine input mode
    if args.letters and args.numbers:
        oe = resolve_oe(district=args.district, oe=args.oe)
        letters_str = args.letters
        numbers_str = args.numbers
    else:
        oe, letters_str, numbers_str = interactive_input()

    letters = parse_letters(letters_str)
    numbers = parse_numbers(numbers_str)
    combinations = generate_combinations(letters, numbers)

    if not combinations:
        print("No combinations to check.")
        sys.exit(1)

    # Always save results — use explicit path or auto-generate one
    output = args.output
    if not output:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output = f"results_{timestamp}.csv"

    print(f"\nWill check {len(combinations)} combination(s) for district {district_label(oe)}.")
    print(f"Results will be saved to {output}\n")

    checker = PlateChecker(
        oe=oe,
        min_delay=args.min_delay,
        max_delay=args.max_delay,
        headed=args.headed,
    )

    try:
        await checker.setup()
    except Exception as e:
        print(f"\nFailed to connect to the portal: {e}")
        print("Please check your internet connection and try again.")
        await checker.cleanup()
        sys.exit(1)

    try:
        results = await checker.check_all(combinations, output=output)
    finally:
        await checker.cleanup()

    print_summary(results)


def main():
    asyncio.run(async_main())


if __name__ == "__main__":
    main()
