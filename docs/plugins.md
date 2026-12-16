# Translator plugins

Plugins are opt-in single-file Python modules that register translator
providers. They are never imported unless enabled in `enabled_plugins`.

## Location

Place plugins in `$XDG_CONFIG_HOME/crescent/plugins/<plugin-id>.py`.

- Filename stem is the plugin id: letters, digits, `_`, `.`, and `-`, up to 64
  characters, without `:`.
- Files starting with `_` and non-`.py` files are ignored.
- Files larger than 2 MiB and descriptors beyond 64 per plugin are rejected.
- Use **Refresh** in Settings to rescan modules.

## Module contract

Optional metadata is read statically:

```python
PLUGIN_NAME = "Echo Example"
PLUGIN_DESCRIPTION = "Repeats source text with a prefix"
PLUGIN_VERSION = "1.0"
```

A module-level `register()` function returns one descriptor or a list of
descriptors. A descriptor dict or object has:

| Field | Required | Meaning |
| --- | --- | --- |
| `id` | yes | Translator id within the plugin, no `:` |
| `translator` | yes | `Translator` class or factory |
| `name` | no | Display name |
| `description` | no | Short description |

The callable receives any declared keyword arguments from `instance`,
`provider`, `keys`, `options`, `endpoint`, `model`, and `api_key`.

The translator implements the base interface:

```python
from crescent.translate.base import TranslateError, TranslateResult, Translator

class EchoTranslator(Translator):
    name = "plugin-echo"

    def translate(self, text: str, src: str = "Japanese",
                  dst: str = "English",
                  context: list[str] | None = None) -> TranslateResult:
        return TranslateResult(f"[{src}→{dst}] {text}", "plugin-echo")
```

`translate()` returns a `TranslateResult`. Caching uses provider instance
identity.

## Provider type

Use `plugin:<plugin-id>:<translator-id>`, or `plugin:<plugin-id>` when the
plugin has one matching translator.

## Enable and disable

`AppConfig.enabled_plugins` is a list of plugin ids, empty by default. Toggling
a plugin updates the settings draft; saving persists it, reverting restores it,
and resetting clears it. Disabling a plugin prevents module imports and yields
an actionable error placeholder.

## Example plugin

```python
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

## Failure isolation and security

- Discovery uses static AST parsing and never executes disabled modules.
- Import, registration, descriptor, and factory errors are isolated per
  plugin and shown in diagnostics and provider errors.
- Translation exceptions become `TranslateError`; retryable errors participate
  in the provider chain.
- Disabled and unknown plugins are never imported.
- Secrets and secret-named options are redacted from errors and diagnostics.
- Enabled plugins run in-process without sandboxing. Only enable trusted code.

## Python API

`crescent.plugins` exposes:

- `discover_plugins(enabled_plugins=None)` and `list_plugins()`
- `plugin_snapshot(enabled_plugins=None)`
- `plugin_diagnostics(entries)`
- `clear_cache()`
- `plugin_provider_type(plugin_id, descriptor_id="")`
- `parse_plugin_provider_type(provider_type)`
- `build_plugin_translator(instance, enabled_plugins=None)`
- `plugins_dir()`

Contract types `Translator`, `TranslateResult`, and `TranslateError` live in
`crescent.translate.base`.

## Engine protocol

The `engine_stdio` protocol behind `--engine-stdio` keeps its v1 JSON-lines
rules. The contract is no pixel data
on the wire, and plugins cannot add pixel payload keys or alter forbidden-key
checks.
Plugin modules are not imported by default in engine mode.
