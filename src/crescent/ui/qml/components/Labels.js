.pragma library

// User-facing labels for enum-ish config values. Stored ids stay lowercase
// (and profile-compatible); only what the combo shows changes.
function options() {
    return {
        "auto": qsTr("Auto"),
        "portal": qsTr("Portal"),
        "grim": qsTr("Grim"),
        "mss": qsTr("MSS"),
        "periodic": qsTr("Periodic"),
        "period": qsTr("Periodic"),
        "image_update": qsTr("Image update"),
        "analysis": qsTr("Analyze image update"),
        "trigger": qsTr("Trigger + wait stable"),
        "above": qsTr("Above"),
        "below": qsTr("Below"),
        "top": qsTr("Top"),
        "bottom": qsTr("Bottom"),
        "manual": qsTr("Manual"),
        "inplace": qsTr("In-place (in-game)"),
        "solid": qsTr("Solid match"),
        "inpaint": qsTr("Smart inpaint"),
        "translation": qsTr("Translation"),
        "bilingual": qsTr("Bilingual"),
        "source": qsTr("Source only"),
        "regular": qsTr("Regular"),
        "medium": qsTr("Medium"),
        "bold": qsTr("Bold"),
        "left": qsTr("Left"),
        "center": qsTr("Center"),
        "right": qsTr("Right"),
        "off": qsTr("Off"),
        "on": qsTr("On"),
        "lenient": qsTr("Lenient"),
        "balanced": qsTr("Balanced"),
        "strict": qsTr("Strict"),
        "original": qsTr("Original"),
        "both": qsTr("Both"),
        "prevent": qsTr("Prevent duplicates"),
        "allow": qsTr("Allow duplicates"),
        "sentence": qsTr("Sentence only"),
        "context": qsTr("Previous lines"),
        "google": qsTr("Google"),
        "bing": qsTr("Bing"),
        "mymemory": qsTr("MyMemory"),
        "lingva": qsTr("Lingva"),
        "libre": qsTr("LibreTranslate"),
        "deepl": qsTr("DeepL"),
        "ollama": qsTr("Ollama"),
        "openai-compat": qsTr("OpenAI-compatible"),
        "argos": qsTr("Argos Translate"),
        "rapid": qsTr("RapidOCR"),
        "manga": qsTr("MangaOCR"),
        "tesseract": qsTr("Tesseract"),
        "ocrspace": qsTr("OCR.space"),
        "gvision": qsTr("Google Vision"),
        "espeak-ng": qsTr("eSpeak NG"),
        "espeak": qsTr("eSpeak"),
        "spd-say": qsTr("spd-say"),
        "piper": qsTr("Piper"),
        "edge-tts": qsTr("edge-tts (online)"),
        "gray": qsTr("Grayscale"),
        "color": qsTr("Preserve color"),
        "bright": qsTr("Bright text only"),
        "system": qsTr("System"),
        "en": qsTr("English"),
        "tr": qsTr("Türkçe"),
        "ocr": qsTr("OCR (screen capture)"),
        "hook": qsTr("Text Hook (Proton / Native)"),
        "clipboard": qsTr("Clipboard watch"),
        "lunahook": qsTr("Proton: LunaHook"),
        "textractor": qsTr("Proton: TextractorCLI"),
        "frida": qsTr("Native: Frida"),
        "ldpreload": qsTr("Native: LD_PRELOAD"),
        "cdp": qsTr("Native: RPG Maker / CDP"),
        "websocket": qsTr("WebSocket (ws://)"),
        "procmem": qsTr("Memory scan (/proc)"),
        "client": qsTr("Client (connect)"),
        "server": qsTr("Server (listen)")
    }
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
    var opts = options()
    if (opts.hasOwnProperty(key))
        return opts[key]
    if (key.toLowerCase().indexOf("plugin:") === 0) {
        var parts = key.split(":")
        if (parts.length >= 3)
            return qsTr("Plugin · ") + parts.slice(2).join(":")
        if (parts.length === 2)
            return qsTr("Plugin · ") + parts[1]
        return qsTr("Plugin")
    }
    return title(key)
}
