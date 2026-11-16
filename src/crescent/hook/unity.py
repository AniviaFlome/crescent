"""Frida JS agents for Unity (il2cpp/mono) string capture.

Attach-only: no game files are patched. Target the Proton process
(e.g. the Ace Attorney Trilogy Unity player) by PID or name.

These are starting templates, not per-game signatures:
- il2cpp: intercepts il2cpp_string_new (UTF-16 payload pointer)
- mono: intercepts mono_string_new (MonoString payload)
- tmp: placeholder pattern for TextMeshPro-style SetText(string)

Payloads are length-capped and filtered (CJK/latin heuristic happens
in Python, see frida_backend).
"""
from __future__ import annotations


IL2CPP_AGENT = """
'use strict';
const MAX = %d;
function readU16(ptr, maxChars) {
  try {
    let out = '';
    for (let i = 0; i < maxChars; i++) {
      const c = ptr.add(i * 2).readU16();
      if (c === 0) break;
      out += String.fromCharCode(c);
    }
    return out;
  } catch (e) { return ''; }
}
function hookExport(modName, expName) {
  let addr = null;
  try { addr = Module.getExportByName(modName, expName); }
  catch (e) {
    try {
      const m = Process.getModuleByName(modName);
      addr = m ? m.getExportByName(expName) : null;
    } catch (e2) { addr = null; }
  }
  if (!addr) { send({type: 'missing', mod: modName, exp: expName}); return false; }
  Interceptor.attach(addr, {
    onEnter(args) {
      try {
        const s = readU16(args[1] || args[0], MAX);
        if (s && s.length >= 2) send({type: 'text', text: s, from: expName});
      } catch (e) {}
    }
  });
  send({type: 'hooked', mod: modName, exp: expName});
  return true;
}
const mods = ['GameAssembly.so', 'libil2cpp.so', null];
let ok = false;
for (const m of mods) {
  if (!m) { try { ok = hookExport(null, 'il2cpp_string_new') || ok; } catch (e) {} continue; }
  try { if (Process.getModuleByName(m)) ok = hookExport(m, 'il2cpp_string_new') || ok; }
  catch (e) {}
}
if (!ok) send({type: 'error', message: 'il2cpp_string_new not found'});
"""

MONO_AGENT = """
'use strict';
const MAX = %d;
const modNames = ['libmono.so', 'libmonosgen-2.0.so', 'mono.so'];
for (const m of modNames) {
  let addr = null;
  try { addr = Module.getExportByName(m, 'mono_string_new'); }
  catch (e) { continue; }
  Interceptor.attach(addr, {
    onEnter(args) {
      try {
        const s = (args[1] || args[0]).readUtf16String();
        if (s && s.length >= 2) send({type: 'text', text: s.slice(0, MAX), from: 'mono_string_new'});
      } catch (e) {}
    }
  });
  send({type: 'hooked', mod: m, exp: 'mono_string_new'});
}
"""

SCANNER_AGENT = """
'use strict';
// Fallback: poll readable ranges for new UTF-16LE strings with CJK runs.
// Host polls via rpc.exports.scan(); agent keeps no state.
const MAX_HITS = %d;
function isCjk(c) {
  return (c >= 0x3040 && c <= 0x30ff) || (c >= 0x4e00 && c <= 0x9fff) || (c >= 0xff00 && c <= 0xffef);
}
rpc.exports.scan = function(minLen) {
  const out = [];
  const ranges = Process.enumerateRanges('r--');
  let checked = 0;
  for (const r of ranges) {
    if (checked++ > 400 || out.length >= MAX_HITS) break;
    if (r.size < 0x1000 || r.size > 0x200000) continue;
    try {
      const bytes = r.base.readByteArray(Math.min(r.size, 0x20000));
      const u8 = new Uint8Array(bytes);
      let cur = '';
      for (let i = 0; i + 1 < u8.length; i += 2) {
        const c = u8[i] | (u8[i + 1] << 8);
        if (c === 0) {
          if (cur.length >= minLen) { out.push({text: cur, addr: r.base.toString()}); cur = ''; if (out.length >= MAX_HITS) break; }
          else cur = '';
        } else if ((c >= 0x20 && c < 0x7f) || isCjk(c)) {
          cur += String.fromCharCode(c);
          if (cur.length > 300) cur = cur.slice(-300);
        } else { cur = ''; }
      }
    } catch (e) {}
  }
  return out.slice(0, MAX_HITS);
};
"""


def build_agent(kind: str = "il2cpp", max_chars: int = 300, max_hits: int = 50) -> str:
    if kind == "mono":
        return MONO_AGENT % (int(max_chars),)
    if kind == "scanner":
        return SCANNER_AGENT % (int(max_hits),)
    return IL2CPP_AGENT % (int(max_chars),)
