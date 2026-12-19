"""Device and network presets that personas (or a run) can pick."""

from botarmy.config import BOT_UA_TAG

_CHROME = "Chrome/131.0.0.0"

DEVICE_PRESETS: dict[str, dict] = {
    "desktop": {
        "label": "Desktop 1440x900",
        "context": {"viewport": {"width": 1440, "height": 900},
                    "user_agent": f"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) {_CHROME} Safari/537.36 {BOT_UA_TAG}"},
    },
    "laptop": {
        "label": "Laptop 1280x720",
        "context": {"viewport": {"width": 1280, "height": 720},
                    "user_agent": f"Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) {_CHROME} Safari/537.36 {BOT_UA_TAG}"},
    },
    "tablet": {
        "label": "Tablet 820x1180 (touch)",
        "context": {"viewport": {"width": 820, "height": 1180}, "device_scale_factor": 2, "is_mobile": True, "has_touch": True,
                    "user_agent": f"Mozilla/5.0 (Linux; Android 14; Tablet) AppleWebKit/537.36 (KHTML, like Gecko) {_CHROME} Safari/537.36 {BOT_UA_TAG}"},
    },
    "iphone": {
        "label": "iPhone-size 390x844 (touch)",
        "context": {"viewport": {"width": 390, "height": 844}, "device_scale_factor": 3, "is_mobile": True, "has_touch": True,
                    "user_agent": f"Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1 {BOT_UA_TAG}"},
    },
    "android_phone": {
        "label": "Android phone 412x915 (touch)",
        "context": {"viewport": {"width": 412, "height": 915}, "device_scale_factor": 2.625, "is_mobile": True, "has_touch": True,
                    "user_agent": f"Mozilla/5.0 (Linux; Android 14; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) {_CHROME} Mobile Safari/537.36 {BOT_UA_TAG}"},
    },
    "low_end_android": {
        "label": "Low-end Android 360x640, 4x slower CPU",
        "context": {"viewport": {"width": 360, "height": 640}, "device_scale_factor": 2, "is_mobile": True, "has_touch": True,
                    "user_agent": f"Mozilla/5.0 (Linux; Android 11; Go Edition) AppleWebKit/537.36 (KHTML, like Gecko) {_CHROME} Mobile Safari/537.36 {BOT_UA_TAG}"},
        "cpu_throttle": 4,
    },
}

# latency in ms, throughput in bytes/second (Chrome DevTools protocol units)
NETWORK_PRESETS: dict[str, dict] = {
    "wifi": {"label": "Wi-Fi (no throttling)", "conditions": None},
    "4g": {"label": "4G (60 ms, 9 Mbps)", "conditions": {"latency": 60, "downloadThroughput": 9 * 125_000, "uploadThroughput": 3 * 125_000}},
    "fast_3g": {"label": "Fast 3G (300 ms, 1.6 Mbps)", "conditions": {"latency": 300, "downloadThroughput": 200_000, "uploadThroughput": 94_000}},
    "slow_3g": {"label": "Slow 3G (800 ms, 400 kbps)", "conditions": {"latency": 800, "downloadThroughput": 50_000, "uploadThroughput": 50_000}},
}


def device(key: str | None) -> dict:
    return DEVICE_PRESETS.get(key or "desktop", DEVICE_PRESETS["desktop"])


def network(key: str | None) -> dict:
    return NETWORK_PRESETS.get(key or "wifi", NETWORK_PRESETS["wifi"])
