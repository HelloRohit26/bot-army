"""Browser launching with automatic fallback: bundled Chromium, then Edge, then Chrome."""

from playwright.async_api import Error as PlaywrightError


async def launch_browser(pw, choice: str = "auto", headless: bool = True):
    order = {"auto": [None, "msedge", "chrome"], "chromium": [None], "msedge": ["msedge"], "chrome": ["chrome"]}[choice]
    last_error = None
    for channel in order:
        try:
            kwargs = {"headless": headless}
            if channel:
                kwargs["channel"] = channel
            return await pw.chromium.launch(**kwargs), channel or "chromium"
        except PlaywrightError as e:
            last_error = e
    raise RuntimeError(
        "No browser available. Run `playwright install chromium`, or install Microsoft Edge / Google Chrome. "
        f"Last error: {str(last_error).splitlines()[0] if last_error else 'unknown'}")
