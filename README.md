# License Plate Availability Checker

Batch-checks desired license plate ("Wunschkennzeichen") availability on the Hessen **kfzonline.ekom21.de** portal using browser automation.

The portal is a GWT (Google Web Toolkit) SPA with obfuscated RPC calls, so direct API access is impractical. This tool uses Playwright to drive a headless Chromium browser through the UI instead.

## Setup

Requires Python 3.13+.

```bash
pip install -r requirements.txt
playwright install chromium
```

> **Note:** The `playwright install chromium` step may show a `[DEP0169] DeprecationWarning` about `url.parse()` — this is harmless and can be ignored.

## Usage

### CLI mode

```bash
# Check letter combinations AB and CD with numbers 1 through 99 (default: MTK district)
python check_plates.py --letters AB,CD --numbers 1-99

# Use a different district
python check_plates.py --district F --letters A --numbers 1-50

# Raw oe code for unlisted districts
python check_plates.py --oe 00.00.06.999000 --letters A --numbers 1

# Export results to CSV
python check_plates.py --letters XY --numbers 100-200 --output results.csv

# Run with visible browser window for debugging
python check_plates.py --letters AB --numbers 1-5 --headed
```

### Interactive mode

Run without arguments to be prompted for input:

```bash
python check_plates.py
```

### CLI options

| Flag | Description | Default |
|---|---|---|
| `--letters` | Comma-separated letter combinations (e.g. `A,AB,XY`) | _(prompted)_ |
| `--numbers` | Number range (e.g. `1-999` or `1,5,10-50`) | _(prompted)_ |
| `--district` | District code: `MTK`, `F`, `WI`, `GG`, `ERB`, `RÜD`, `VB` | `MTK` |
| `--oe` | Raw registration office code (overrides `--district`) | _(none)_ |
| `--output` | CSV output file path | `results_{timestamp}.csv` |
| `--min-delay` | Minimum delay between checks (seconds) | `2.0` |
| `--max-delay` | Maximum delay between checks (seconds) | `5.0` |
| `--headed` | Show the browser window | `false` |

### Input format

- **Letters**: 1-2 character combinations, comma-separated: `A`, `AB`, `A,AB,XY`
- **Numbers**: integers (no leading zeros), as ranges or comma-separated: `1-99`, `1,5,10-50`, `42`
- All combinations of letters x numbers are checked

### Output

Real-time console output per check:

```
  [1/10] MTK-AB 1            -> AVAILABLE ✓
  [2/10] MTK-AB 2            -> TAKEN ✗
```

Summary at the end with all available plates listed. Results are always saved to CSV — to an auto-generated `results_{timestamp}.csv` by default, or to the path given via `--output`. The CSV is written incrementally (flushed after each check) so partial results survive crashes.

## How it works

1. Opens the kfzonline portal for the given registration office (`oe` parameter)
2. Dismisses any cookie consent banners
3. Clicks "Start" on the "Wunschkennzeichen" card
4. Fills in the applicant form (name + privacy consent) and proceeds
5. Reads the district prefix (e.g. "MTK") from the pre-filled field
6. For each combination: fills in letters + number, clicks search, parses the result
7. Random delays (2-5s) between checks to avoid rate limiting
8. Session refresh every 50 checks to prevent timeouts

On navigation failures, debug screenshots and HTML are saved to `/tmp/plate_debug_*.png` and `.html`.

If the internet connection drops mid-run, the tool automatically attempts to recover (up to 3 retries with increasing backoff). If recovery fails, it exits gracefully with a summary of all results collected so far — no work is lost thanks to incremental CSV saving.

## Testing

```bash
pytest test_check_plates.py -v
```

Tests cover the pure functions (input parsing, district mapping, output formatting) and CLI argument parsing. No browser required.

## Anti-blocking measures

- Random delays between requests (configurable)
- Session reuse (fields are cleared and re-filled, page is not reloaded per check)
- `playwright-stealth` to reduce automation fingerprinting
- Realistic user-agent and viewport
- Periodic session refresh
