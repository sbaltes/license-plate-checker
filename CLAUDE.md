# CLAUDE.md

## Project overview

Single-file Python tool (`check_plates.py`) that checks license plate availability on the Hessen kfzonline.ekom21.de portal using Playwright browser automation. The portal is a GWT SPA — no usable API, so we drive the UI directly.

## Tech stack

- Python 3.13+ (uses `str | None` union syntax)
- Playwright (async API) with headless Chromium
- `playwright-stealth` for anti-detection — uses the `Stealth` class API: `Stealth().apply_stealth_async(context)` (applied to browser context, not page)

## Key commands

```bash
pip install -r requirements.txt && playwright install chromium   # setup
python check_plates.py --letters AB --numbers 1-5                # run (CLI, default district MTK)
python check_plates.py --district F --letters A --numbers 1-3    # run (CLI, Frankfurt)
python check_plates.py                                           # run (interactive)
pytest test_check_plates.py -v                                   # run tests
```

## Architecture

Everything is in `check_plates.py`. Key components:

- **District mapping**: `DISTRICTS` dict, `resolve_oe()`, `district_label()`
- **Input parsing**: `parse_args()`, `interactive_input()`, `parse_letters()`, `parse_numbers()`
- **`PlateChecker` class**: manages browser lifecycle and plate checking
  - `setup()` / `cleanup()` — browser launch/teardown
  - `_navigate_to_start()` / `_navigate_to_wkz()` / `_fill_antragsteller()` — portal navigation (multi-step wizard)
  - `_dismiss_cookie_banner()` — handles potential cookie consent dialogs
  - `_dump_debug(label)` — saves screenshot + HTML to `/tmp/plate_debug_{label}.*` on failure
  - `_recover_session()` — reconnection with backoff (re-navigate, then full browser restart)
  - `check_plate(letters, number)` — single plate check via DOM interaction
  - `check_all(combinations, output)` — batch loop with delays, session refresh, incremental CSV saving, and connection recovery after consecutive errors
- **Tests**: `test_check_plates.py` — unit tests for pure functions and CLI parsing (no browser)
- **Output**: `print_summary()`, `write_csv()`

## GWT portal selectors

The portal uses these CSS classes (from the GWT app):
- `.kfzonline-KennzeichenGrossUz select` — district prefix (read-only select, use `input_value()`)
- `input.kfzonline-KennzeichenGrossEb` — letter combination input (class is on the `<input>` directly)
- `input.kfzonline-KennzeichenGrossEn` — number input (class is on the `<input>` directly)
- `.kfzonline-AkzSucheButton` — search button
- `.kfzonline-KennzeichenKleinSchild` — available plate variants (li items in results list)
- `.classUserHintSizeNormal-error` — error/taken indicator ("keine freien Kennzeichen gefunden")

## Portal navigation flow

1. Start page shows cards; click "Start" in the "Wunschkennzeichen" card (`.card` with `has_text`)
2. Step 1 "Antragsteller": fill name field (`input.gwt-TextBox`), check privacy consent ("Ja, ich stimme zu"), click "Weiter"
3. Step 2 "Suche": plate entry fields appear — fill letters/numbers, click SUCHEN

## Important details

- The district prefix (e.g. "MTK") is auto-detected from the page, not hardcoded
- Numbers use no leading zeros (portal format)
- The `oe` parameter in the URL determines which registration office / district is shown
- `DISTRICTS` maps codes (MTK, F, WI, GG, ERB, RÜD, VB) to human names and oe codes
- `--district` (default MTK) selects from the mapping; `--oe` overrides with a raw code
- Session refreshes every 50 checks to avoid GWT session timeouts
- Random 2-5s delays between checks to avoid rate limiting
- Results are always saved to CSV (auto-generated `results_{timestamp}.csv` if `--output` not specified)
- CSV is written incrementally (flushed after each check) so partial results survive crashes
- After 3 consecutive errors, automatic recovery is attempted (re-navigate, then full browser restart) with exponential backoff (10s, 20s, 30s); aborts gracefully if all 3 attempts fail
