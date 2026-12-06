"""Multi-engine Frida JS agent for native Linux (and 64-bit Unity) games.

Auto-probes loaded modules via Process.enumerateModules() and hooks:
- Unity IL2CPP (GameAssembly.so / libil2cpp.so / GameAssembly.dll)
- Unity Mono (libmonosgen-2.0.so / libmonobdwgc-2.0.so / mono-2.0-bdwgc.dll)
- Pango (libpango-1.0.so*)
- HarfBuzz (libharfbuzz.so*)
- SDL2_ttf / SDL3_ttf (libSDL2_ttf*.so* / libSDL3_ttf*.so*)
- Optional FreeType (libfreetype.so*)

Every hook emits caller returnAddress (`ctx`) so dialogue call sites separate
into clean Textractor-style threads instead of mixing with UI/asset noise.
Also exposes rpc.exports.insertHook, removeHook, and searchText.
"""
from __future__ import annotations

NATIVE_AUTO_AGENT = """
'use strict';
const MAX = %d;
const INCLUDE_FT = %s;
const customHooks = new Map();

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

function readU32(ptr, maxChars) {
  try {
    let out = '';
    for (let i = 0; i < maxChars; i++) {
      const cp = ptr.add(i * 4).readU32();
      if (cp === 0) break;
      if (cp <= 0x10ffff) out += String.fromCodePoint(cp);
    }
    return out;
  } catch (e) { return ''; }
}

function readU8(ptr, maxChars, len) {
  try {
    const s = (len !== undefined && len > 0)
      ? ptr.readUtf8String(Math.min(maxChars * 4, len))
      : ptr.readUtf8String();
    return s ? s.slice(0, maxChars) : '';
  } catch (e) { return ''; }
}

function findExport(modObj, expName) {
  try { return modObj.getExportByName(expName); } catch (e) { return null; }
}

function attachExp(modObj, expName, reader, fragment) {
  const addr = findExport(modObj, expName);
  if (!addr) return false;
  const hcode = 'H@' + modObj.name + '!' + expName;
  Interceptor.attach(addr, {
    onEnter(args) {
      try {
        const s = reader(args);
        if (s && (fragment || s.length >= 2)) {
          send({
            type: 'text',
            text: s,
            from: expName,
            hcode: hcode,
            addr: addr.toString(),
            ctx: this.returnAddress ? this.returnAddress.toString() : '0x0',
            fragment: !!fragment
          });
        }
      } catch (e) {}
    }
  });
  send({type: 'hooked', mod: modObj.name, exp: expName, addr: addr.toString()});
  return true;
}

const mods = Process.enumerateModules();
let hookedCount = 0;
for (const m of mods) {
  const low = m.name.toLowerCase();
  if (low === 'gameassembly.so' || low === 'libil2cpp.so' || low === 'gameassembly.dll') {
    if (attachExp(m, 'il2cpp_string_new', (a) => readU8(a[0], MAX), false)) hookedCount++;
    if (attachExp(m, 'il2cpp_string_new_utf16', (a) => readU16(a[0], Math.min(MAX, a[1] ? a[1].toInt32() : MAX)), false)) hookedCount++;
  } else if (low.includes('libmonosgen') || low.includes('libmonobdwgc') || low === 'mono-2.0-bdwgc.dll' || low === 'mono.dll') {
    if (attachExp(m, 'mono_string_new', (a) => readU8(a[1], MAX), false)) hookedCount++;
    if (attachExp(m, 'mono_string_new_utf16', (a) => readU16(a[1], Math.min(MAX, a[2] ? a[2].toInt32() : MAX)), false)) hookedCount++;
  } else if (low.startsWith('libpango-1.0')) {
    if (attachExp(m, 'pango_layout_set_text', (a) => readU8(a[1], MAX, a[2] ? a[2].toInt32() : -1), false)) hookedCount++;
    if (attachExp(m, 'pango_layout_set_markup', (a) => readU8(a[1], MAX, a[2] ? a[2].toInt32() : -1), false)) hookedCount++;
  } else if (low.startsWith('libharfbuzz')) {
    const hbSliceLen = (textLen, off, itemLen) => {
      if (itemLen === 0) return 0;
      if (textLen >= 0) {
        if (off >= textLen) return 0;
        const avail = textLen - off;
        return (itemLen < 0 || itemLen > avail) ? avail : itemLen;
      }
      return itemLen;
    };
    if (attachExp(m, 'hb_buffer_add_utf8', (a) => {
      const textLen = a[2] ? a[2].toInt32() : -1;
      const off = a[3] ? a[3].toUInt32() : 0;
      const itemLen = a[4] ? a[4].toInt32() : -1;
      const len = hbSliceLen(textLen, off, itemLen);
      if (len === 0) return '';
      return readU8(a[1].add(off), MAX, len);
    }, false)) hookedCount++;
    if (attachExp(m, 'hb_buffer_add_utf16', (a) => {
      const textLen = a[2] ? a[2].toInt32() : -1;
      const off = a[3] ? a[3].toUInt32() : 0;
      const itemLen = a[4] ? a[4].toInt32() : -1;
      const len = hbSliceLen(textLen, off, itemLen);
      if (len === 0) return '';
      return readU16(a[1].add(off * 2), len > 0 ? Math.min(MAX, len) : MAX);
    }, false)) hookedCount++;
    if (attachExp(m, 'hb_buffer_add_utf32', (a) => {
      const textLen = a[2] ? a[2].toInt32() : -1;
      const off = a[3] ? a[3].toUInt32() : 0;
      const itemLen = a[4] ? a[4].toInt32() : -1;
      const len = hbSliceLen(textLen, off, itemLen);
      if (len === 0) return '';
      return readU32(a[1].add(off * 4), len > 0 ? Math.min(MAX, len) : MAX);
    }, false)) hookedCount++;
  } else if (low.includes('sdl2_ttf') || low.includes('sdl3_ttf')) {
    for (const fn of ['TTF_RenderUTF8_Solid', 'TTF_RenderUTF8_Shaded', 'TTF_RenderUTF8_Blended', 'TTF_RenderUTF8_Blended_Wrapped', 'TTF_RenderText_Blended']) {
      if (attachExp(m, fn, (a) => readU8(a[1], MAX), false)) hookedCount++;
    }
    for (const fn of ['TTF_RenderUNICODE_Solid', 'TTF_RenderUNICODE_Shaded', 'TTF_RenderUNICODE_Blended']) {
      if (attachExp(m, fn, (a) => readU16(a[1], MAX), false)) hookedCount++;
    }
  } else if (INCLUDE_FT && low.startsWith('libfreetype')) {
    if (attachExp(m, 'FT_Load_Char', (a) => {
      const cp = a[1] ? a[1].toUInt32() : 0;
      return (cp >= 0x20 && cp <= 0x10ffff) ? String.fromCodePoint(cp) : '';
    }, true)) hookedCount++;
  }
}
send({type: 'ready', hooked: hookedCount});

function resolveCustomTarget(spec) {
  if (spec.module && spec.function) {
    try { return Module.getExportByName(spec.module, spec.function); } catch (e) {}
  }
  if (spec.module && spec.address !== null && spec.address !== undefined) {
    const m = Process.findModuleByName(spec.module);
    if (m) return m.base.add(ptr(spec.address));
  }
  if (spec.address !== null && spec.address !== undefined) {
    return ptr(spec.address);
  }
  return null;
}

function readDataPtr(ctx, args, spec) {
  const off = spec.dataOffset || 0;
  let p = null;
  if (off === 0) p = args[0];
  else if (off === 4 || off === 8) p = args[1];
  else if (off === 12 || off === 16) p = args[2];
  else if (off < 0 && ctx.rsp) p = ctx.rsp.add(off).readPointer();
  else p = args[0];
  if (p && spec.dataIndirect !== null && spec.dataIndirect !== undefined) {
    p = p.add(spec.dataIndirect).readPointer();
  }
  return p;
}

rpc.exports = {
  insertHook(spec) {
    const target = resolveCustomTarget(spec);
    if (!target) return false;
    const key = target.toString();
    if (customHooks.has(key)) return true;
    const listener = Interceptor.attach(target, {
      onEnter(args) {
        try {
          const p = readDataPtr(this.context, args, spec);
          if (!p || p.isNull()) return;
          let text = '';
          if (spec.encoding === 'utf-16le') text = readU16(p, MAX);
          else if (spec.encoding === 'utf-32le') text = readU32(p, MAX);
          else text = readU8(p, MAX);
          if (text && text.length >= 1) {
            send({
              type: 'text',
              text: text,
              from: spec.function || ('custom@' + key),
              hcode: spec.raw || ('H@' + key),
              addr: key,
              ctx: this.returnAddress ? this.returnAddress.toString() : '0x0',
              fragment: !spec.isString
            });
          }
        } catch (e) {}
      }
    });
    customHooks.set(key, listener);
    return true;
  },
  removeHook(key) {
    const l = customHooks.get(key);
    if (!l) return false;
    l.detach();
    customHooks.delete(key);
    return true;
  },
  searchText(query, maxHits) {
    const out = [];
    const cap = maxHits || 30;
    const u8bytes = [];
    for (let i = 0; i < query.length; i++) {
      let cp = query.codePointAt(i);
      if (cp > 0xffff) i++;
      if (cp < 0x80) {
        u8bytes.push(cp);
      } else if (cp < 0x800) {
        u8bytes.push(0xc0 | (cp >> 6), 0x80 | (cp & 0x3f));
      } else if (cp < 0x10000) {
        u8bytes.push(0xe0 | (cp >> 12), 0x80 | ((cp >> 6) & 0x3f), 0x80 | (cp & 0x3f));
      } else {
        u8bytes.push(
          0xf0 | (cp >> 18),
          0x80 | ((cp >> 12) & 0x3f),
          0x80 | ((cp >> 6) & 0x3f),
          0x80 | (cp & 0x3f)
        );
      }
    }
    const u8pat = u8bytes.map(b => b.toString(16).padStart(2, '0')).join(' ');
    const u16bytes = [];
    for (let i = 0; i < query.length; i++) {
      const c = query.charCodeAt(i);
      u16bytes.push((c & 0xff).toString(16).padStart(2, '0'));
      u16bytes.push(((c >> 8) & 0xff).toString(16).padStart(2, '0'));
    }
    const u16pat = u16bytes.join(' ');
    for (const r of Process.enumerateRanges('r--')) {
      if (out.length >= cap) break;
      if (r.size < 0x1000 || r.size > 0x1000000) continue;
      for (const [enc, pat] of [['utf-8', u8pat], ['utf-16le', u16pat]]) {
        if (!pat || out.length >= cap) continue;
        try {
          const hits = Memory.scanSync(r.base, Math.min(r.size, 0x200000), pat);
          for (const h of hits) {
            out.push({addr: h.address.toString(), encoding: enc, hook_code: 'R@' + h.address.toString(), preview: query});
            if (out.length >= cap) break;
          }
        } catch (e) {}
      }
    }
    return out;
  }
};
"""


def build_native_agent(kind: str = "auto", max_chars: int = 400, include_freetype: bool = False) -> str:
    if kind in ("il2cpp", "mono", "scanner"):
        from .unity import build_agent
        return build_agent(kind, max_chars=max_chars)
    return NATIVE_AUTO_AGENT % (int(max_chars), "true" if include_freetype else "false")
