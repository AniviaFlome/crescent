# Translator plugins (0.2.0 plugin API)

Crescent supports opt-in user translator plugins: single-file Python modules
that register one or more translator providers for the translation chain. This
is the release 0.2.0 API; see [install.md](install.md) for artifact options,
[troubleshooting.md](troubleshooting.md) for diagnostics/privacy behavior, and
[README.md](../README.md) for the project overview.

Plugins are **disabled and never imported by default**. Crescent discovers
plugin files and lists them in Settings → Translation → Translator plugins,
but a module is imported, validated, and called only after you explicitly
enable its id in `enabled_plugins` and save settings (or toggle it in the
settings draft, which validates it on a background worker thread).

## Location

Put plugin modules in the Crescent config directory under `plugins/`:

```
$XDG_CONFIG_HOME/crescent/plugins/<plugin-id>.py
# usually ~/.config/crescent/plugins/<plugin-id>.py
```

* One `.py` file per plugin; the filename stem is the plugin id.
* Valid plugin ids use letters, digits, `_`, `.`, and `-` (max 64 chars) and
  cannot contain `:`.
* Files starting with `_` and non-`.py` files are ignored.
* Files larger than 2 MiB are rejected.
* A plugin may register at most 64 provider descriptors; duplicate descriptor
  ids within one plugin are rejected.
* The directory is resolved from the active `XDG_CONFIG_HOME` (default
  `~/.config/crescent/plugins/`). The settings card shows the resolved path and
  has a **Refresh** button for new or edited modules.

## Module contract

Optional module-level metadata constants (read statically without importing
the module, so disabled plugins still show helpful labels):

```python
PLUGIN_NAME = "Echo Example"
PLUGIN_DESCRIPTION = "Repeats the source text with a prefix"
PLUGIN_VERSION = "1.0"
```

A module-level `register()` function is required. It is called once when the
plugin is explicitly enabled/loaded and must return one descriptor or a
list/tuple of descriptors. A descriptor is a dict or an object with these
attributes:

| Field | Required | Meaning |
| --- | --- | --- |
| `id` | yes | Translator id within the plugin (letters, digits, `_`, `.`, `-`; no `:`). Unique per plugin. |
| `translator` | yes | A `Translator` class or factory callable. |
| `name` | no | Human-readable label shown in Settings (defaults to `id`). |
| `description` | no | Short description shown in Settings. |

The factory/class is instantiated per configured provider instance. Crescent
passes any of the following keyword arguments that the callable's signature
declares, and nothing it does not declare:

* `instance` / `provider` — the named `ProviderConfig` instance
* `keys` — configured credentials (`list[str]`)
* `options` — provider instance options (`dict`)
* `endpoint` — configured endpoint string
* `model` — configured model string
* `api_key` — first configured key (or empty string)

A zero-argument class or factory is also valid.

The instantiated object must implement the base `Translator` interface:

```python
from crescent.translate.base import TranslateError, TranslateResult, Translator

class EchoTranslator(Translator):
    name = "plugin-echo"

    def translate(self, text: str, src: str = "Japanese",
                  dst: str = "English",
                  context: list[str] | None = None) -> TranslateResult:
        return TranslateResult(f"[{src}→{dst}] {text}", "plugin-echo")
```

`translate` receives the source text, source/target language labels, and the
optional context lines list, and must return a `TranslateResult` with a string
`text`. Returned text is cached using the provider-instance identity
(instance name/type/options/keys fingerprint), so two instances of the same
plugin translator do not share cache entries or circuit/health state.

## Provider instance type

Add a plugin translator to the chain like any other provider instance, using
the provider type:

```
plugin:<plugin-id>:<translator-id>
```

Example for `plugins/echo_example.py` registering translator id `echo`:

```
plugin:echo_example:echo
```

`plugin:<plugin-id>` is accepted as shorthand when the plugin registers
exactly one translator, or when one translator's id equals the plugin id. If
several translators are registered, the full `plugin:<plugin-id>:<translator-id>`
form is required.

You can add plugin providers from Settings → Translation (the plugin entry
lists each registered provider with an **Add provider** button once enabled),
or via the provider chain editor.

## Explicit enable/disable

`AppConfig.enabled_plugins` is a list of plugin ids and defaults to `[]`.
Nothing in the config directory is imported while that list is empty — not at
startup, not during settings discovery, and not during engine status checks
of disabled entries.

* Toggling a plugin in Settings → Translation updates the `enabled_plugins`
  settings draft. Saving applies and persists the list in `config.json`;
  reverting restores the saved list; resetting defaults clears it.
* Enabling a plugin on the draft lists its translators and validates the
  contract on the background worker. Saving is still required before the
  translation chain uses it.
* Disabling a plugin removes it from `enabled_plugins`; later chain builds
  resolve to an actionable non-retryable error placeholder and never import
  the module.

## Example plugin

Save as `$XDG_CONFIG_HOME/crescent/plugins/echo_example.py`:

```python
"""Echo Example: repeats source text with a configurable prefix."""
from __future__ import annotations

from crescent.translate.base import TranslateResult, Translator

PLUGIN_NAME = "Echo Example"
PLUGIN_DESCRIPTION = "Repeats the source text with a prefix"
PLUGIN_VERSION = "1.0"


class EchoTranslator(Translator):
    name = "plugin-echo"

    def __init__(self, options=None, model="", **_kwargs):
        self.prefix = str((options or {}).get("prefix") or "[echo]")
        self.model = str(model or "")

    def translate(self, text: str, src: str = "Japanese",
                  dst: str = "English",
                  context: list[str] | None = None) -> TranslateResult:
        return TranslateResult(f"{self.prefix} {text}", "plugin-echo")


def register():
    return {
        "id": "echo",
        "name": "Echo",
        "description": "Repeats source text with a prefix",
        "translator": EchoTranslator,
    }
```

Then restart/refresh the plugin list, enable `echo_example` in Settings →
Translation, add the provider `plugin:echo_example:echo`, and save settings.

## Failure isolation and security

* **Discovery is static.** Listing disabled plugins parses metadata with
  `ast` and never executes module code. Syntax errors and missing `register()`
  are reported as actionable plugin entries.
* **Load/registration failures are isolated.** Import errors, exceptions
  raised by `register()`, missing/invalid descriptors, duplicate ids, and
  factory initialization failures are caught per plugin and surfaced in the
  plugin entry, diagnostics/capabilities, and provider error placeholders.
  Other providers in the chain continue to work.
* **Translation failures are isolated per call.** Exceptions from a plugin's
  `translate()` become a clear `TranslateError`; arbitrary exceptions are
  treated as non-retryable, while a plugin can raise
  `TranslateError(..., retryable=True)` to participate in the chain's retry
  and circuit-breaker behavior. Invalid return values are rejected safely.
* **Disabled/unknown plugins are never imported.** A provider instance using
  a disabled, missing, or malformed plugin type produces a non-retryable
  error explaining how to enable/fix it.
* **Secrets and diagnostics.** Provider instance keys and secret-named
  options/extras are redacted from plugin error messages. Plugin entries,
  diagnostics reports, capability summaries, and exported diagnostics bundles
  never include key material. `enabled_plugins` is whitelisted as a
  non-secret config summary field.
* **Plugins are not sandboxed.** Enabled module code runs in-process with the
  same permissions as Crescent (including access to your config directory and
  network). Only enable plugins whose source you trust. Treat `plugins/` like
  executable configuration and keep it writable only by your user.

## Python API summary

The module `crescent.plugins` exposes the same discovery and resolution used
by the GUI and worker threads:

- `plugins_dir()` → `Path` of the config `plugins/` directory.
- `discover_plugins(enabled_plugins=None)` / `list_plugins(...)` → JSON-safe
  entries with `id`, `name`, `description`, `version`, `path`, `enabled`,
  `status` (`disabled`/`ready`/`error`), `loaded`, `error`, `providers`, and
  `translatorCount`. Disabled entries are static-AST only.
- `plugin_snapshot(enabled_plugins=None)` → worker-safe snapshot with
  `plugins`, `diagnostics`, `directory`, and normalized `enabled` ids.
- `plugin_diagnostics(entries)` → actionable error lines for entries with
  errors; `clear_cache()` invalidates the in-process load cache, and the
  Refresh button re-scans files (changed files are reloaded by fingerprint).
- `plugin_provider_type(plugin_id, descriptor_id="")` and
  `parse_plugin_provider_type(provider_type)` → build/parse
  `plugin:<plugin-id>[:<translator-id>]`.
- `build_plugin_translator(instance, enabled_plugins=None)` → returns a
  `PluginProviderTranslator` or a `PluginUnavailableTranslator` placeholder with
  an actionable non-retryable error; never raises for plugin failures.
- `Translator` contract types live in `crescent.translate.base`
  (`Translator`, `TranslateResult`, `TranslateError`).

`enabled_plugins` is normalized as an ordered, deduplicated list of ids;
settings save persists it in `config.json`, save/revert/reset follow the normal
settings draft semantics, and enabling a draft plugin validates it without
applying it to the running chain until Save.

## Engine protocol (engine_stdio) note

The versioned `--engine-stdio` JSON-lines protocol keeps its v1 wire rules
unchanged: no pixel data (`png`, `frame`, `image`, `pixels`, `bitmap`, ...)
may cross the wire. Plugins cannot add or allow pixel payload keys or alter
the protocol's forbidden-key enforcement. Plugin modules are not imported by
default in engine mode either; an explicitly enabled plugin is resolved only
through the provider chain, and plugin entries/diagnostics stay secret-free.
