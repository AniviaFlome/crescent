.pragma library

// User-facing labels for enum-ish config values. Stored ids stay lowercase
// (and profile-compatible); only what the combo shows changes.
var OPTIONS = {
    "auto": "Auto",
    "portal": "Portal",
    "grim": "Grim",
    "mss": "MSS",
    "periodic": "Periodic",
    "period": "Periodic",
    "image_update": "Image update",
    "analysis": "Analyze image update",
    "trigger": "Trigger + wait stable",
    "above": "Above",
    "below": "Below",
    "top": "Top",
    "bottom": "Bottom",
    "manual": "Manual",
    "inplace": "In-place (in-game)",
    "solid": "Solid match",
    "inpaint": "Smart inpaint",
    "translation": "Translation",
    "bilingual": "Bilingual",
    "source": "Source only",
    "regular": "Regular",
    "medium": "Medium",
    "bold": "Bold",
    "left": "Left",
    "center": "Center",
    "right": "Right",
    "off": "Off",
    "on": "On",
    "lenient": "Lenient",
    "balanced": "Balanced",
    "strict": "Strict",
    "original": "Original",
    "both": "Both",
    "prevent": "Prevent duplicates",
    "allow": "Allow duplicates",
    "sentence": "Sentence only",
    "context": "Previous lines",
    "google": "Google",
    "bing": "Bing",
    "mymemory": "MyMemory",
    "lingva": "Lingva",
    "libre": "LibreTranslate",
    "deepl": "DeepL",
    "ollama": "Ollama",
    "openai-compat": "OpenAI-compatible",
    "argos": "Argos Translate",
    "rapid": "RapidOCR",
    "manga": "MangaOCR",
    "tesseract": "Tesseract",
    "ocrspace": "OCR.space",
    "gvision": "Google Vision",
    "espeak-ng": "eSpeak NG",
    "espeak": "eSpeak",
    "spd-say": "spd-say",
    "piper": "Piper",
    "edge-tts": "edge-tts (online)",
    "gray": "Grayscale",
    "color": "Preserve color",
    "bright": "Bright text only",
    "system": "System",
    "ocr": "OCR (screen capture)",
    "hook": "Text Hook (Proton / Native)",
    "clipboard": "Clipboard watch",
    "lunahook": "Proton: LunaHook",
    "textractor": "Proton: TextractorCLI",
    "frida": "Native: Frida",
    "ldpreload": "Native: LD_PRELOAD",
    "cdp": "Native: RPG Maker / CDP",
    "websocket": "WebSocket (ws://)",
    "procmem": "Memory scan (/proc)",
    "client": "Client (connect)",
    "server": "Server (listen)"
}

function title(value) {
    var s = String(value === undefined || value === null ? "" : value)
            .replace(/[_-]+/g, " ")
            .trim()
    if (s === "")
        return ""
    return s.charAt(0).toUpperCase() + s.slice(1)
}

function option(value) {
    var key = String(value === undefined || value === null ? "" : value)
    if (OPTIONS.hasOwnProperty(key))
        return OPTIONS[key]
    if (key.toLowerCase().indexOf("plugin:") === 0) {
        var parts = key.split(":")
        if (parts.length >= 3)
            return "Plugin · " + parts.slice(2).join(":")
        if (parts.length === 2)
            return "Plugin · " + parts[1]
        return "Plugin"
    }
    return title(key)
}
