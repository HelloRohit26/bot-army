"""One bot's browser tab: the actions it can take plus everything it observes
(errors, slow requests, accessibility, performance, screenshots, clicks for heatmaps)."""

import asyncio
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import BrowserContext, Page

from botarmy.browser import presets
from botarmy.browser.scripts import A11Y_JS, ELEMENT_INFO_JS, PERF_JS, SNAPSHOT_JS, VITALS_INIT_JS
from botarmy.models import AuditOptions

SLOW_REQUEST_MS = 2000


def page_key(url: str) -> str:
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}{p.path or '/'}"


class BrowserSession:
    def __init__(self, context: BrowserContext, page: Page, start_url: str, *, allowed_hosts: set[str],
                 shots_dir: Path | None, shots_url_prefix: str = "", screenshot_mode: str = "every_step",
                 audits: AuditOptions | None = None, is_mobile: bool = False, typing_delay_ms: int = 0):
        self.context = context
        self.page = page
        self.start_url = start_url
        self.allowed_hosts = {h.lower() for h in allowed_hosts}
        self.shots_dir = shots_dir
        self.shots_url_prefix = shots_url_prefix
        self.screenshot_mode = screenshot_mode
        self.audits = audits or AuditOptions()
        self.is_mobile = is_mobile
        self.typing_delay_ms = typing_delay_ms

        self.actions: list[dict] = []
        self.visited: list[str] = []
        self.console_errors: list[dict] = []
        self.http_errors: list[dict] = []
        self.failed_requests: list[dict] = []
        self.slow_requests: list[dict] = []
        self.dialogs: list[str] = []
        self.left_site: list[str] = []
        self.page_metrics: dict[str, dict] = {}
        self.a11y: dict[str, list] = {}
        self.clicks: dict[str, list] = {}
        self.page_texts: dict[str, str] = {}
        self.screenshots: list[dict] = []
        self._shot_n = 0
        self._point: dict | None = None
        self._wire_events()

    # ------------------------------------------------------------ setup

    @classmethod
    async def open(cls, browser, start_url: str, *, device_key: str, network_key: str, locale: str, timezone: str,
                   run_id: str, **kwargs) -> "BrowserSession":
        dev = presets.device(device_key)
        ctx_args = dict(dev["context"])
        context = await browser.new_context(
            **ctx_args, locale=locale or "en-US", timezone_id=timezone or "UTC",
            extra_http_headers={"X-Bot-Army": run_id}, accept_downloads=False, ignore_https_errors=False)
        await context.add_init_script(VITALS_INIT_JS)
        page = await context.new_page()
        session = cls(context, page, start_url, is_mobile=bool(ctx_args.get("is_mobile")), **kwargs)
        await session._throttle(presets.network(network_key)["conditions"], dev.get("cpu_throttle"))
        return session

    async def _throttle(self, conditions: dict | None, cpu_rate: int | None) -> None:
        if not conditions and not cpu_rate:
            return
        try:
            cdp = await self.context.new_cdp_session(self.page)
            if conditions:
                await cdp.send("Network.enable")
                await cdp.send("Network.emulateNetworkConditions", {"offline": False, **conditions})
            if cpu_rate:
                await cdp.send("Emulation.setCPUThrottlingRate", {"rate": cpu_rate})
        except PlaywrightError:
            pass  # throttling is best effort (only on Chromium-based browsers)

    def _wire_events(self) -> None:
        p = self.page
        p.on("console", lambda m: m.type == "error" and self.console_errors.append(
            {"text": m.text[:300], "url": self.page.url}))
        p.on("pageerror", lambda e: self.console_errors.append({"text": f"Uncaught: {str(e)[:300]}", "url": self.page.url}))
        p.on("response", self._on_response)
        p.on("requestfinished", self._on_finished)
        p.on("requestfailed", lambda r: self.failed_requests.append(
            {"url": r.url[:300], "error": (r.failure or "failed")[:120]}))
        p.on("dialog", self._on_dialog)
        self.context.on("page", self._on_popup)

    def _on_response(self, r) -> None:
        if r.status >= 400:
            self.http_errors.append({"status": r.status, "url": r.url[:300], "method": r.request.method,
                                     "page": self.page.url})

    def _on_finished(self, req) -> None:
        try:
            t = req.timing
            ms = t.get("responseEnd", -1)
            if ms and ms > SLOW_REQUEST_MS:
                self.slow_requests.append({"url": req.url[:300], "ms": round(ms)})
        except Exception:
            pass

    def _on_dialog(self, dialog) -> None:
        self.dialogs.append(f"{dialog.type}: {dialog.message[:200]}")
        asyncio.ensure_future(dialog.dismiss())

    def _on_popup(self, popup: Page) -> None:
        async def handle():
            try:
                await popup.wait_for_load_state("domcontentloaded", timeout=5000)
            except PlaywrightError:
                pass
            url = popup.url
            await popup.close()
            if self._allowed(url):
                await self.page.goto(url)
        if popup is not self.page:
            asyncio.ensure_future(handle())

    # ------------------------------------------------------------ helpers

    def _allowed(self, url: str) -> bool:
        host = (urlparse(url).hostname or "").lower()
        return not host or host in self.allowed_hosts or url.startswith(("about:", "data:", "blob:"))

    async def _settle(self) -> None:
        for state, timeout in (("domcontentloaded", 10_000), ("networkidle", 1_500)):
            try:
                await self.page.wait_for_load_state(state, timeout=timeout)
            except PlaywrightError:
                pass

    def _el(self, element_id) -> "Locator":
        return self.page.locator(f'[data-botarmy-id="{int(element_id)}"]').first

    async def _guard_site(self) -> str | None:
        """If an action left the site under test, come back."""
        url = self.page.url
        if self._allowed(url):
            return None
        self.left_site.append(url)
        try:
            await self.page.go_back(timeout=10_000)
        except PlaywrightError:
            await self.page.goto(self.start_url)
        return f" That led outside the site under test ({urlparse(url).hostname}); you were brought back."

    async def _track_page(self) -> None:
        url = self.page.url
        if url and (not self.visited or self.visited[-1] != url):
            self.visited.append(url)
        key = page_key(url)
        if url.startswith("http"):
            try:
                text = await self.page.evaluate("document.body ? document.body.innerText : ''")
                self.page_texts[key] = (self.page_texts.get(key, "") + "\n" + text[:3000])[-6000:]
            except PlaywrightError:
                pass
        if url.startswith("http") and key not in self.page_metrics:
            await asyncio.sleep(0.3)  # let LCP settle a little
            if self.audits.performance:
                try:
                    self.page_metrics[key] = await self.page.evaluate(PERF_JS)
                except PlaywrightError:
                    self.page_metrics[key] = {}
            else:
                self.page_metrics[key] = {}
            if self.audits.accessibility:
                try:
                    self.a11y[key] = await self.page.evaluate(A11Y_JS, self.is_mobile)
                except PlaywrightError:
                    self.a11y[key] = []

    async def screenshot(self, label: str, force: bool = False) -> tuple[str | None, bytes | None]:
        if self.screenshot_mode == "off" and not force:
            return None, None
        try:
            data = await self.page.screenshot(type="jpeg", quality=55)
        except PlaywrightError:
            return None, None
        if self.shots_dir is None or (self.screenshot_mode == "issues_only" and not force):
            return None, data
        self._shot_n += 1
        self.shots_dir.mkdir(parents=True, exist_ok=True)
        name = f"{self._shot_n:03d}_{label}.jpg"
        (self.shots_dir / name).write_bytes(data)
        rel = f"{self.shots_url_prefix}/{name}"
        self.screenshots.append({"file": rel, "label": label, "url": self.page.url})
        return rel, data

    # ------------------------------------------------------------ actions

    async def goto(self, url: str) -> str:
        target = urljoin(self.page.url if self.page.url.startswith("http") else self.start_url, url)
        if not self._allowed(target):
            raise ValueError(f"Blocked: {target} is outside the site under test.")
        resp = await self.page.goto(target, timeout=45_000)
        await self._settle()
        await self._track_page()
        return f"Opened {self.page.url} (HTTP {resp.status if resp else '?'})"

    async def snapshot(self) -> str:
        snap = await self.page.evaluate(SNAPSHOT_JS)
        lines = [f"URL: {self.page.url}", f"Title: {await self.page.title()}"]
        if snap["scrollable"]:
            lines.append(f"Scroll: {snap['scrollPct']}% down" + (" (more content below)" if snap["scrollPct"] < 95 else ""))
        lines += ["", "Visible text:", snap["text"] or "(no text)", "", "Interactive elements:"]
        for e in snap["elements"]:
            kind = e["tag"] + (f"[{e['type']}]" if e["type"] else "")
            extra = ""
            if e.get("href"):
                extra += f" -> {e['href']}"
            if e.get("state"):
                extra += f" ({e['state']})"
            if e.get("options"):
                extra += " options: " + " | ".join(e["options"])
            if e.get("disabled"):
                extra += " (disabled)"
            if e.get("offscreen"):
                extra += " (off-screen, scroll to see)"
            lines.append(f"  [{e['id']}] {kind} \"{e['label']}\"{extra}")
        if not snap["elements"]:
            lines.append("  (none)")
        return "\n".join(lines)

    async def element_info(self, element_id) -> dict:
        try:
            return await self._el(element_id).evaluate(ELEMENT_INFO_JS, timeout=3000)
        except (PlaywrightError, TypeError):
            try:
                return await self._el(element_id).evaluate(ELEMENT_INFO_JS)
            except PlaywrightError:
                return {}

    async def run(self, name: str, args: dict, want_image: bool = False) -> tuple[str, bool, bytes | None]:
        """Run one browser tool. Returns (text for the brain, is_error, optional jpeg for vision)."""
        started = time.perf_counter()
        url_before = self.page.url
        info: dict = {}
        image = None
        self._point = None
        try:
            if name == "get_page":
                text = await self.snapshot()
                if want_image:
                    _, image = await self.screenshot("view", force=False)
                self._record(name, args, True, "viewed page", url_before, started, {})
                return text, False, image
            if name == "click":
                loc = self._el(args["element_id"])
                info = await self.element_info(args["element_id"])
                box = await loc.bounding_box()
                if box:
                    sx, sy = await self.page.evaluate("[window.scrollX, window.scrollY]")
                    self.clicks.setdefault(page_key(url_before), []).append(
                        {"x": round(box["x"] + box["width"] / 2 + sx), "y": round(box["y"] + box["height"] / 2 + sy),
                         "label": info.get("text") or info.get("aria") or ""})
                    await self._aim(box)
                await loc.click(timeout=8_000)
                await self._settle()
                out = f"Clicked [{args['element_id']}]. Now on {self.page.url}"
            elif name == "type_text":
                loc = self._el(args["element_id"])
                info = await self.element_info(args["element_id"])
                await self._aim(await loc.bounding_box())
                text = str(args.get("text", ""))
                if self.typing_delay_ms and len(text) <= 200:
                    await loc.fill("", timeout=8_000)
                    await loc.press_sequentially(text, delay=self.typing_delay_ms)
                else:
                    await loc.fill(text, timeout=8_000)
                if args.get("press_enter"):
                    await loc.press("Enter")
                    await self._settle()
                out = f"Typed into [{args['element_id']}]."
            elif name == "select_option":
                info = await self.element_info(args["element_id"])
                await self._el(args["element_id"]).select_option(label=args["label"], timeout=8_000)
                out = f"Selected '{args['label']}'."
            elif name == "press_key":
                await self.page.keyboard.press(args["key"])
                await self._settle()
                out = f"Pressed {args['key']}."
            elif name == "hover":
                await self._el(args["element_id"]).hover(timeout=8_000)
                out = f"Hovering over [{args['element_id']}]."
            elif name == "go_to":
                out = await self.goto(args["url"])
            elif name == "go_back":
                await self.page.go_back(timeout=15_000)
                await self._settle()
                out = f"Went back. Now on {self.page.url}"
            elif name == "scroll":
                sign = 1 if args.get("direction", "down") == "down" else -1
                await self.page.evaluate(f"window.scrollBy(0, {sign} * window.innerHeight * 0.8)")
                out = "Scrolled."
            elif name == "wait":
                secs = max(0.0, min(5.0, float(args.get("seconds", 1))))
                await self.page.wait_for_timeout(secs * 1000)
                out = f"Waited {secs:.0f}s."
            else:
                return f"Unknown tool {name}", True, None
            guard = await self._guard_site()
            if guard:
                out += guard
            await self._track_page()
            elapsed = time.perf_counter() - started
            shot, _ = await self.screenshot(name)
            self._record(name, args, True, out, url_before, started, info, shot)
            return f"{out} (took {elapsed:.1f}s)", False, None
        except (PlaywrightError, ValueError, KeyError, TypeError) as e:
            msg = str(e).splitlines()[0][:300] if str(e) else type(e).__name__
            shot, _ = await self.screenshot(f"{name}_failed")
            self._record(name, args, False, msg, url_before, started, info, shot)
            return f"Action failed: {msg}", True, None

    def _record(self, tool, args, ok, message, url_before, started, info, shot=None) -> None:
        safe_args = {k: (v[:120] if isinstance(v, str) else v) for k, v in (args or {}).items()}
        self.actions.append({"tool": tool, "args": safe_args, "ok": ok, "message": message[:300],
                             "url_before": url_before, "url_after": self.page.url,
                             "ms": round((time.perf_counter() - started) * 1000), "element": info,
                             "screenshot": shot, "point": self._point, "ts": time.time()})

    async def _aim(self, box: dict | None) -> None:
        """Remember where on the visible screen the bot pointed (0-1), for the session replay."""
        size = self.page.viewport_size
        if box and size:
            self._point = {"x": round(min(1, max(0, (box["x"] + box["width"] / 2) / size["width"])), 4),
                           "y": round(min(1, max(0, (box["y"] + box["height"] / 2) / size["height"])), 4)}

    async def record_start(self, message: str) -> dict:
        """First frame of the replay: the page as the bot found it."""
        shot, _ = await self.screenshot("start")
        self._point = None
        self._record("open", {"url": self.start_url}, True, message, "", time.perf_counter(), {}, shot)
        return self.actions[-1]

    async def final_state(self) -> dict:
        try:
            text = await self.page.evaluate("document.body ? document.body.innerText : ''")
        except PlaywrightError:
            text = ""
        return {"url": self.page.url, "text": text[:20000]}

    async def element_present(self, selector: str) -> bool:
        try:
            return await self.page.locator(selector).count() > 0
        except PlaywrightError:
            return False

    async def close(self) -> None:
        try:
            await self.context.close()
        except PlaywrightError:
            pass
