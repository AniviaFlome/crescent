"""Capture frame hashing and gating helpers."""
from __future__ import annotations

import hashlib

from ...capture.region import (
    raw_frame_digest,
    raw_frame_gray,
    raw_frame_signature,
)
from ...frame_gate import (
    FrameGate,
    frame_gray,
    frame_signature,
    frame_similarity,
)
from ._compat import resolve_root_symbol


def cap_image(cap):
    raw = getattr(cap, "raw_frame", None)
    return raw if raw is not None else cap.png


def combined_hash(caps) -> str:
    """Hash captured regions without forcing a PNG encode for raw frames."""
    digest_fn = resolve_root_symbol("raw_frame_digest", raw_frame_digest)
    parts = []
    for cap in caps:
        raw = getattr(cap, "raw_frame", None)
        if raw is not None:
            digest = digest_fn(raw)
            if digest:
                parts.append(b"raw:" + digest.encode("ascii"))
                continue
        parts.append(bytes(cap.png))
    return hashlib.sha256(b"".join(parts)).hexdigest()


def signature(image):
    """MSSIM grayscale array, bytes fallback, or None."""
    raw_gray = resolve_root_symbol("raw_frame_gray", raw_frame_gray)
    raw_sig = resolve_root_symbol("raw_frame_signature", raw_frame_signature)
    gray = resolve_root_symbol("frame_gray", frame_gray)
    sig_fn = resolve_root_symbol("frame_signature", frame_signature)

    raw = getattr(image, "raw_frame", None)
    if raw is None and not isinstance(image, (bytes, bytearray)) \
            and not hasattr(image, "raw_frame"):
        raw = image
    if raw is not None:
        sig = raw_gray(raw, 48)
        if sig is not None:
            return sig
        sig = raw_sig(raw, 32)
        if sig is not None:
            return sig
    png = getattr(image, "png", image)
    sig = gray(png)
    if sig is None:
        sig = sig_fn(png)
    return sig


def combined_signature(caps):
    """Compute a frame signature covering all captured regions."""
    if not caps:
        return None
    if len(caps) == 1:
        return signature(caps[0])
    sigs = [signature(c) for c in caps]
    if any(s is None for s in sigs):
        return None
    return tuple(sigs)


def allow_frame_sig(sig, *, auto_mode, gate, trigger_threshold, trigger_last):
    """Apply analysis or trigger frame gating; return (allowed, trigger_last)."""
    if sig is None:
        return False, trigger_last
    if auto_mode == "analysis" and gate is not None:
        return bool(gate.offer(sig)), trigger_last
    if auto_mode == "trigger":
        if trigger_last is None:
            return False, sig  # first sighting
        similar = resolve_root_symbol("frame_similarity", frame_similarity)
        if similar(sig, trigger_last) >= trigger_threshold:
            return True, None  # settled: OCR this frame
        return False, sig
    return True, trigger_last


def build_gate(cfg, profile):
    """Build the mode-specific frame gate; returns (mode, threshold, gate)."""
    auto_mode = cfg.auto_mode_for(profile)
    trigger_threshold = cfg.trigger_stable_for(profile)
    if auto_mode == "analysis":
        stability = cfg.stability_for(profile)
        consistency = cfg.consistency_for(profile)
        fuzzy = stability < 1.0 or consistency < 1.0
        gate_cls = resolve_root_symbol("FrameGate", FrameGate)
        gate = gate_cls(
            # Luna's rule: a frame is settled as soon as it matches the
            # previous one, so fuzzy needs 2 frames. Exact hashing keeps
            # the stricter 3-frame settle.
            stable_ticks=1 if fuzzy else 2,
            stability_threshold=stability,
            consistency_threshold=consistency,
        )
        gate.reset()
    else:
        gate = None
    return auto_mode, trigger_threshold, gate
