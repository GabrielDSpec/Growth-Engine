// A minimal zip writer (stored, no compression: .glb files barely compress). No dependencies,
// so it runs in the browser and in Node.

const CRC = new Uint32Array(256).map((_, n) => {
  let c = n;
  for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
  return c;
});
const crc32 = (bytes) => {
  let c = 0xffffffff;
  for (const b of bytes) c = CRC[(c ^ b) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
};

/** files: [{ name, bytes: Uint8Array }] → the zip file as a Uint8Array. */
export function zip(files) {
  const enc = new TextEncoder();
  const parts = [];
  const central = [];
  let offset = 0;
  for (const { name, bytes } of files) {
    const path = enc.encode(name);
    const crc = crc32(bytes);
    // version 20, no flags, stored, no date, crc, sizes, name length, no extra
    const head = (sig, extra) => {
      const h = new DataView(new ArrayBuffer(extra ? 46 : 30));
      let i = 0;
      const u32 = (v) => (h.setUint32(i, v, true), (i += 4));
      const u16 = (v) => (h.setUint16(i, v, true), (i += 2));
      u32(sig);
      if (extra) u16(20);
      u16(20), u16(0), u16(0), u16(0), u16(0x21);
      u32(crc), u32(bytes.length), u32(bytes.length), u16(path.length), u16(0);
      if (extra) u16(0), u16(0), u16(0), u32(0), u32(offset);
      return new Uint8Array(h.buffer);
    };
    const local = head(0x04034b50, false);
    parts.push(local, path, bytes);
    central.push(head(0x02014b50, true), path);
    offset += local.length + path.length + bytes.length;
  }
  const size = central.reduce((n, p) => n + p.length, 0);
  const end = new DataView(new ArrayBuffer(22));
  end.setUint32(0, 0x06054b50, true);
  end.setUint16(8, files.length, true);
  end.setUint16(10, files.length, true);
  end.setUint32(12, size, true);
  end.setUint32(16, offset, true);
  const all = [...parts, ...central, new Uint8Array(end.buffer)];
  const out = new Uint8Array(all.reduce((n, p) => n + p.length, 0));
  let at = 0;
  for (const p of all) out.set(p, (at += p.length) - p.length);
  return out;
}
