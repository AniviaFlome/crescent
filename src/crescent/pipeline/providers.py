"""Provider-chain construction and config key helpers."""
from __future__ import annotations

import hashlib
import json
import os

from ..config import (
    Profile,
    ProviderConfig,
    _json_safe,
    normalize_provider_instances,
)
from ..translate.chain import TranslatorChain
from ._compat import resolve_root_symbol


def _secret_digest(value) -> str:
    text = str(value or "")
    if not text:
        return ""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _provider_config_key(provider: ProviderConfig) -> tuple:
    """Canonical, hashable pipeline key component for one provider instance.

    Credentials and option/extra values are represented by digests so edits
    still invalidate the chain key without retaining plaintext secrets in the
    in-memory key tuple or its repr.
    """
    options_raw = json.dumps(_json_safe(provider.options or {}), sort_keys=True,
                             ensure_ascii=False, separators=(",", ":"), default=str)
    extra_raw = json.dumps(_json_safe(provider.extra or {}), sort_keys=True,
                           ensure_ascii=False, separators=(",", ":"), default=str)
    keys = [str(k) for k in (provider.keys or [])]
    option_keys = tuple(sorted(str(k) for k in (provider.options or {})))
    secret_digest = resolve_root_symbol("_secret_digest", _secret_digest)
    return (
        str(provider.name or ""),
        str(provider.type or ""),
        bool(provider.enabled),
        str(provider.endpoint or ""),
        str(provider.model or ""),
        secret_digest("\n".join(keys)) if keys else "",
        option_keys,
        hashlib.sha256(options_raw.encode("utf-8")).hexdigest(),
        hashlib.sha256(extra_raw.encode("utf-8")).hexdigest(),
    )


def _effective_cfg_providers(cfg) -> list[ProviderConfig]:
    effective = getattr(cfg, "effective_providers", None)
    if callable(effective):
        return effective()
    return normalize_provider_instances(
        getattr(cfg, "providers", None) or [], warnings=[])


_UNSET = object()


def build_chain_from_config(cfg, profile: Profile | None = None, *,
                            use_cache: bool | None = None,
                            request_interval: float | None = None,
                            cache_dir=_UNSET,
                            translation_memory=_UNSET,
                            tm=_UNSET) -> TranslatorChain:
    """Construct a TranslatorChain from provider instances or legacy flats."""
    from pathlib import Path
    tm_arg = translation_memory if translation_memory is not _UNSET else tm
    tm_kwargs = {}
    if tm_arg is not _UNSET:
        tm_kwargs["translation_memory"] = tm_arg
    elif getattr(cfg, "translation_memory_path", ""):
        tm_kwargs["translation_memory_path"] = str(
            getattr(cfg, "translation_memory_path", "") or "")
    if "translation_memory_path" in tm_kwargs:
        try:
            from ..textio.transmem import TranslationMemory
            tm_kwargs["translation_memory"] = TranslationMemory(
                tm_kwargs.pop("translation_memory_path"))
        except Exception:
            tm_kwargs = {}
    game_ctx, glossary = "", []
    if profile is not None and callable(getattr(cfg, "effective_game_context", None)):
        game_ctx, glossary = cfg.effective_game_context(profile)
    providers = resolve_root_symbol(
        "_effective_cfg_providers", _effective_cfg_providers)(cfg)
    if use_cache is None:
        use_cache = bool(getattr(cfg, "use_trans_cache", True))
    if request_interval is None:
        request_interval = float(getattr(cfg, "request_interval", 0.0) or 0.0)
    if cache_dir is _UNSET:
        try:
            cache_dir = (Path(os.environ.get("XDG_CACHE_HOME")
                              or str(Path.home() / ".cache")) / "crescent")
        except Exception:
            cache_dir = None
    enabled_plugins = list(getattr(cfg, "enabled_plugins", []) or [])
    if providers:
        # Instance fields are authoritative. Global prompt/context defaults
        # remain fallbacks for options the instance does not override.
        return TranslatorChain.from_providers(
            providers,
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
            game_context=game_ctx,
            glossary=glossary,
            enabled_plugins=enabled_plugins,
            use_cache=bool(use_cache),
            request_interval=float(request_interval or 0.0),
            cache_dir=cache_dir,
            **tm_kwargs,
        )
    # Legacy fallback when a config object only has flat provider fields.
    return TranslatorChain.from_names(
        list(getattr(cfg, "translators", []) or []),
        ollama_host=str(getattr(cfg, "ollama_host", "") or "http://127.0.0.1:11434"),
        ollama_model=str(getattr(cfg, "ollama_model", "") or ""),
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
        deepl_key=str(getattr(cfg, "deepl_api_key", "") or ""),
        openai_endpoint=str(getattr(cfg, "openai_endpoint", "") or ""),
        openai_key=str(getattr(cfg, "openai_api_key", "") or ""),
        openai_model=str(getattr(cfg, "openai_model", "") or ""),
        libre_host=str(getattr(cfg, "libre_host", "") or ""),
        lingva_host=str(getattr(cfg, "lingva_host", "") or ""),
        llm_system_prompt=str(getattr(cfg, "llm_system_prompt", "") or ""),
        game_context=game_ctx,
        glossary=glossary,
        enabled_plugins=enabled_plugins,
        use_cache=bool(use_cache),
        request_interval=float(request_interval or 0.0),
        cache_dir=cache_dir,
        **tm_kwargs,
    )
