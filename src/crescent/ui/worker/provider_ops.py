"""Provider checks, plugin discovery, and Ollama model listing helpers."""
from __future__ import annotations


def normalize_draft_providers(providers):
    try:
        from ...config import normalize_provider_instances
        return normalize_provider_instances(providers or [], warnings=[])
    except Exception:
        return []


def normalize_draft_plugins(enabled_plugins):
    try:
        from ...config import _normalize_enabled_plugin_ids
        return _normalize_enabled_plugin_ids(enabled_plugins)
    except Exception:
        return None


def effective_enabled_plugins(cfg, draft_enabled_plugins) -> list[str]:
    if draft_enabled_plugins is not None:
        return list(draft_enabled_plugins)
    try:
        return list(getattr(cfg, "enabled_plugins", None) or [])
    except Exception:
        return []


def provider_instance_for_check(cfg, draft_providers, name: str):
    wanted = str(name or "").strip()
    if not wanted:
        return None
    sources = []
    if draft_providers is not None:
        sources = [draft_providers]
    else:
        try:
            providers = cfg.effective_providers()
        except Exception:
            providers = []
        sources = [providers]
    for providers in sources:
        for p in providers or []:
            if p.name == wanted or p.name.lower() == wanted.lower():
                return p
    return None


def check_provider_instance(cfg, draft_enabled_plugins, name: str, instance, *,
                            host: str = "", model: str = "",
                            key: str = "") -> tuple[bool, str]:
    """Test one configured provider instance with optional draft overrides."""
    from ...translate.chain import TranslatorChain

    inst = instance.clone()
    inst.enabled = True
    itype = str(inst.type or "").strip().lower()
    endpoint_types = ("openai-compat", "libre", "lingva",
                      "milmmt", "translategemma", "llamacpp")
    model_types = ("openai-compat", "milmmt", "translategemma", "llamacpp")
    if host and (
            itype.startswith(("ollama", "llm:", "openai-compat:"))
            or itype in endpoint_types) and host != inst.endpoint:
        inst.endpoint = host
    if model and (
            itype.startswith(("ollama", "llm:", "openai-compat:"))
            or itype in model_types) and model != inst.model:
        inst.model = model
    if key and (
            itype in ("deepl", "openai-compat")
            or itype.startswith(("llm:", "openai-compat:"))) and (
            not inst.keys or inst.keys[0] != key):
        inst.keys = [key]
    chain = TranslatorChain.from_providers(
        [inst],
        ollama_num_predict=int(getattr(cfg, "ollama_num_predict", 512) or 512),
        llamacpp_managed=bool(getattr(cfg, "llamacpp_managed", True)),
        llamacpp_binary=str(getattr(cfg, "llamacpp_binary", "") or ""),
        llamacpp_host=str(getattr(cfg, "llamacpp_host", "") or "http://127.0.0.1:8080"),
        llamacpp_model_path=str(getattr(cfg, "llamacpp_model_path", "") or ""),
        llamacpp_model=str(getattr(cfg, "llamacpp_model", "") or ""),
        llamacpp_gpu_layers=int(getattr(cfg, "llamacpp_gpu_layers", -1)
                                if getattr(cfg, "llamacpp_gpu_layers", -1) is not None else -1),
        llamacpp_ctx_size=int(getattr(cfg, "llamacpp_ctx_size", 4096) or 4096),
        llamacpp_threads=int(getattr(cfg, "llamacpp_threads", 0) or 0),
        llm_system_prompt=str(getattr(cfg, "llm_system_prompt", "") or ""),
        enabled_plugins=effective_enabled_plugins(cfg, draft_enabled_plugins),
        use_cache=False)
    if not chain.translators:
        return False, "Provider disabled"
    out = chain.translators[0].translate("hello", "English", "Japanese")
    sample = (out.text or "").strip().replace("\n", " ")[:40]
    return bool(sample), f"OK · {sample}" if sample else "Empty reply"


def check_provider(cfg, draft_providers, draft_enabled_plugins, name: str,
                   ollama_host: str = "", ollama_model: str = "",
                   deepl_key: str = "", *, ollama_models_fn) -> tuple[bool, str]:
    nl = (name or "").lower()
    instance = provider_instance_for_check(cfg, draft_providers, name)
    if instance is not None:
        # Instance identity/type wins over legacy-looking name prefixes.
        return check_provider_instance(
            cfg, draft_enabled_plugins, name, instance,
            host=ollama_host, model=ollama_model, key=deepl_key)
    if nl.startswith("ollama"):
        models = ollama_models_fn(ollama_host or cfg.ollama_host)
        wanted = ollama_model or cfg.ollama_model
        if nl.startswith("ollama:"):
            wanted = name.split(":", 1)[1]
        if not wanted:
            return False, "No model selected"
        if not models:
            return False, "Daemon unreachable"
        if any(m == wanted or m.split(":")[0] == wanted for m in models):
            return True, f"Model ready · {wanted}"
        return False, f"Model not found · {wanted}"
    if nl == "deepl":
        key = deepl_key or cfg.deepl_api_key
        if not key:
            return False, "API key missing"
        from ...translate.deepl import DeepLTranslator
        out = DeepLTranslator(api_key=key).translate(
            "hello", "English", "Japanese")
        sample = (out.text or "").strip().replace("\n", " ")[:40]
        return bool(sample), f"OK · {sample}" if sample else "Empty reply"
    if nl in ("bing", "mymemory", "lingva", "libre", "openai-compat", "llamacpp") or nl.startswith(("llm:", "openai-compat:")):
        from ...translate.chain import TranslatorChain
        is_openai = nl == "openai-compat" or nl.startswith(("llm:", "openai-compat:"))
        is_llamacpp = nl == "llamacpp"
        is_libre = nl == "libre"
        is_lingva = nl == "lingva"
        resolved_endpoint = (ollama_host if is_openai and ollama_host
                             else getattr(cfg, "openai_endpoint", ""))
        resolved_model = (ollama_model if is_openai and ollama_model
                          else getattr(cfg, "openai_model", ""))
        if is_openai:
            if not (resolved_endpoint or "").strip():
                return False, "Endpoint missing"
            if not (resolved_model or "").strip() and ":" not in nl:
                return False, "Model not set"
        chain = TranslatorChain.from_names(
            [name],
            ollama_host=cfg.ollama_host,
            ollama_model=cfg.ollama_model,
            llamacpp_managed=bool(getattr(cfg, "llamacpp_managed", True)),
            llamacpp_binary=str(getattr(cfg, "llamacpp_binary", "") or ""),
            llamacpp_host=(ollama_host if is_llamacpp and ollama_host
                           else str(getattr(cfg, "llamacpp_host", "") or "http://127.0.0.1:8080")),
            llamacpp_model_path=str(getattr(cfg, "llamacpp_model_path", "") or ""),
            llamacpp_model=(ollama_model if is_llamacpp and ollama_model
                            else str(getattr(cfg, "llamacpp_model", "") or "")),
            llamacpp_gpu_layers=int(getattr(cfg, "llamacpp_gpu_layers", -1)
                                    if getattr(cfg, "llamacpp_gpu_layers", -1) is not None else -1),
            llamacpp_ctx_size=int(getattr(cfg, "llamacpp_ctx_size", 4096) or 4096),
            llamacpp_threads=int(getattr(cfg, "llamacpp_threads", 0) or 0),
            deepl_key=cfg.deepl_api_key,
            openai_endpoint=resolved_endpoint,
            openai_key=(deepl_key if is_openai and deepl_key
                        else getattr(cfg, "openai_api_key", "")),
            openai_model=resolved_model,
            libre_host=(ollama_host if is_libre and ollama_host
                        else getattr(cfg, "libre_host", "")),
            lingva_host=(ollama_host if is_lingva and ollama_host
                         else getattr(cfg, "lingva_host", "")),
            enabled_plugins=effective_enabled_plugins(cfg, draft_enabled_plugins),
            use_cache=False)
        if not chain.translators:
            return False, "Unknown provider"
        out = chain.translators[0].translate("hello", "English", "Japanese")
        sample = (out.text or "").strip().replace("\n", " ")[:40]
        return bool(sample), f"OK · {sample}" if sample else "Empty reply"
    from ...translate.google import GoogleFreeTranslator
    out = GoogleFreeTranslator().translate("hello", "English", "Japanese")
    sample = (out.text or "").strip().replace("\n", " ")[:40]
    return bool(sample), f"OK · {sample}" if sample else "Empty reply"


def list_plugins_snapshot(enabled_plugins) -> dict:
    try:
        from ...plugins import plugin_snapshot
        snapshot = plugin_snapshot(enabled_plugins)
    except KeyboardInterrupt:
        raise
    except BaseException as exc:
        try:
            from ...plugins import _safe_error, plugins_dir
            directory = str(plugins_dir())
            detail = _safe_error(exc)
        except Exception:
            directory = ""
            detail = type(exc).__name__
        snapshot = {
            "plugins": [],
            "diagnostics": [f"plugin discovery failed: {detail}"],
            "directory": directory,
            "enabled": [],
        }
    return snapshot


def ollama_models(cfg, host: str | None = None, get_json=None) -> list[str]:
    if get_json is None:
        from .helpers import _get_json
        get_json = _get_json
    base = (host or (cfg.ollama_host if cfg else "http://127.0.0.1:11434")).rstrip("/")
    data = get_json(base + "/api/tags")
    models = data.get("models", []) if isinstance(data, dict) else []
    out: list[str] = []
    for m in models:
        if isinstance(m, dict):
            name = m.get("name") or m.get("model")
            if name:
                out.append(str(name))
    return sorted(out)


def openai_models(endpoint: str, api_key: str = "") -> list[str]:
    from ...translate.openai_compat import list_openai_models
    return list_openai_models(endpoint, api_key=api_key, timeout=4.0)
