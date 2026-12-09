"""The providers and models the help assistant can be set to. No model imports: the settings model uses this."""

PROVIDER_CHOICES: list[tuple[str, str]] = [
    ("claude", "Claude (Anthropic)"),
    ("gemini", "Gemini (Google)"),
    ("deepseek", "DeepSeek"),
    ("groq", "Groq"),
    ("proxy", "MACS AI (төв үйлчилгээ)"),
]

# The providers offered on the assistant settings screen. The others are hidden from it for now (2026-12-09), kept in
# PROVIDER_CHOICES so existing data and code keep working. Add one back by adding its value here.
VISIBLE_PROVIDERS: tuple[str, ...] = ("proxy",)


def visible_provider_choices(current: str = "") -> list[tuple[str, str]]:
    """The (value, label) pairs the settings screen offers: the visible providers, plus `current` if it is a known
    provider that is hidden, so a row already set to it keeps showing that value and saving does not change it."""
    return [(value, label) for value, label in PROVIDER_CHOICES if value in VISIBLE_PROVIDERS or value == current]


# provider -> [(model id, label)]
MODELS: dict[str, list[tuple[str, str]]] = {
    "claude": [
        ("claude-haiku-5-5", "Claude Haiku 5.5 (хурдан, хямд)"),
        ("claude-sonnet-5-5", "Claude Sonnet 5.5"),
        ("claude-opus-5-5", "Claude Opus 5.5"),
        ("claude-fable-5-1", "Claude Fable 5.1"),
    ],
    "gemini": [
        ("gemini-2.5-flash", "Gemini 2.5 Flash"),
        ("gemini-2.5-flash-lite", "Gemini 2.5 Flash-Lite"),
        ("gemini-2.5-pro", "Gemini 2.5 Pro"),
    ],
    "deepseek": [
        ("deepseek-chat", "DeepSeek Chat (V3)"),
    ],
    "groq": [
        ("llama-3.3-70b-versatile", "Llama 3.3 70B"),
        ("llama-3.1-8b-instant", "Llama 3.1 8B"),
    ],
    "proxy": [
        ("hc-default", "MACS AI (үндсэн)"),
    ],
}

TIMEOUT_MIN = 3
TIMEOUT_MAX = 60
DEFAULT_TIMEOUT = 15
