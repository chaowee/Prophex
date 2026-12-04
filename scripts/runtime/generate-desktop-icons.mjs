// 从 Prophex 几何字标（apps/web/public/favicon.svg）无外部依赖光栅化生成桌面端与托盘图标。
// 使用 4x 超采样抗锯齿，输出 PNG 与多尺寸 Windows ICO（PNG-in-ICO）。
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { deflateSync } from "node:zlib";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, "../..");
const iconsDir = path.join(repoRoot, "apps", "desktop", "src-tauri", "icons");

const BG_INK = [0x18, 0x18, 0x1b, 255];
const FG_PAPER = [0xfa, 0xfa, 0xfa, 255];
const ALERT_RED = [0xdc, 0x26, 0x26, 255];

function clamp(v, lo, hi) {
  return Math.max(lo, Math.min(hi, v));
}

function sdRoundedRect(px, py, cx, cy, halfW, halfH, r) {
  const qx = Math.abs(px - cx) - (halfW - r);
  const qy = Math.abs(py - cy) - (halfH - r);
  const outside = Math.hypot(Math.max(qx, 0), Math.max(qy, 0));
  const inside = Math.min(Math.max(qx, qy), 0);
  return outside + inside - r;
}

function sdSegment(px, py, ax, ay, bx, by) {
  const pax = px - ax;
  const pay = py - ay;
  const bax = bx - ax;
  const bay = by - ay;
  const h = clamp((pax * bax + pay * bay) / (bax * bax + bay * bay), 0, 1);
  return Math.hypot(pax - bax * h, pay - bay * h);
}

function blendOver(dst, src, alpha) {
  const a = clamp(alpha, 0, 1) * (src[3] / 255);
  if (a <= 0) return dst;
  const outA = a + dst[3] * (1 - a);
  if (outA <= 0) return [0, 0, 0, 0];
  return [
    (src[0] * a + dst[0] * dst[3] * (1 - a)) / outA,
    (src[1] * a + dst[1] * dst[3] * (1 - a)) / outA,
    (src[2] * a + dst[2] * dst[3] * (1 - a)) / outA,
    outA,
  ];
}

function sampleLogo(u, v, { alertBadge }) {
  // 坐标系对齐 apps/web/public/favicon.svg（viewBox 0 0 32 32）。
  const x = u * 32;
  const y = v * 32;
  let col = [0, 0, 0, 0];

  const bgDist = sdRoundedRect(x, y, 16, 16, 15.6, 15.6, 7);
  if (bgDist <= 0) {
    col = [BG_INK[0], BG_INK[1], BG_INK[2], 1];
  }

  const wickDist = sdSegment(x, y, 11.6, 6.8, 11.6, 27.2) - 1.2;
  const bodyDist = sdRoundedRect(x, y, 11.6, 16.7, 3.4, 5.5, 1.4);
  const ringDist = Math.abs(Math.hypot(x - 20.0, y - 8.4) - 3.0) - 1.2;
  if (wickDist <= 0 || bodyDist <= 0 || ringDist <= 0) {
    col = blendOver(col, FG_PAPER, 1);
  }

  if (alertBadge) {
    // 徽章落于右下角空白区，不遮挡右上空心瞄准环。
    const dotDist = Math.hypot(x - 24.8, y - 24.8);
    if (dotDist <= 5.8) {
      col = blendOver(col, BG_INK, 1);
    }
    if (dotDist <= 4.5) {
      col = blendOver(col, ALERT_RED, 1);
    }
  }

  return col;
}

function renderRgba(size, { alertBadge = false } = {}) {
  const rgba = Buffer.alloc(size * size * 4);
  const samples = 4;
  const invTotal = 1 / (samples * samples);
  for (let py = 0; py < size; py += 1) {
    for (let px = 0; px < size; px += 1) {
      let r = 0;
      let g = 0;
      let b = 0;
      let a = 0;
      for (let sy = 0; sy < samples; sy += 1) {
        for (let sx = 0; sx < samples; sx += 1) {
          const u = (px + (sx + 0.5) / samples) / size;
          const v = (py + (sy + 0.5) / samples) / size;
          const c = sampleLogo(u, v, { alertBadge });
          r += c[0] * c[3];
          g += c[1] * c[3];
          b += c[2] * c[3];
          a += c[3];
        }
      }
      const outA = a * invTotal;
      const offset = (py * size + px) * 4;
      if (outA > 1e-6) {
        rgba[offset] = clamp(Math.round(r / a), 0, 255);
        rgba[offset + 1] = clamp(Math.round(g / a), 0, 255);
        rgba[offset + 2] = clamp(Math.round(b / a), 0, 255);
        rgba[offset + 3] = clamp(Math.round(outA * 255), 0, 255);
      }
    }
  }
  return rgba;
}

const CRC_TABLE = (() => {
  const table = new Uint32Array(256);
  for (let n = 0; n < 256; n += 1) {
    let c = n;
    for (let k = 0; k < 8; k += 1) {
      c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    }
    table[n] = c >>> 0;
  }
  return table;
})();

function crc32(buf) {
  let c = 0xffffffff;
  for (let i = 0; i < buf.length; i += 1) {
    c = CRC_TABLE[(c ^ buf[i]) & 0xff] ^ (c >>> 8);
  }
  return (c ^ 0xffffffff) >>> 0;
}

function pngChunk(type, data) {
  const typeBuf = Buffer.from(type, "ascii");
  const lenBuf = Buffer.alloc(4);
  lenBuf.writeUInt32BE(data.length, 0);
  const crcInput = Buffer.concat([typeBuf, data]);
  const crcBuf = Buffer.alloc(4);
  crcBuf.writeUInt32BE(crc32(crcInput), 0);
  return Buffer.concat([lenBuf, typeBuf, data, crcBuf]);
}

function encodePng(width, height, rgba) {
  const stride = width * 4;
  const raw = Buffer.alloc((stride + 1) * height);
  for (let y = 0; y < height; y += 1) {
    raw[y * (stride + 1)] = 0;
    rgba.copy(raw, y * (stride + 1) + 1, y * stride, (y + 1) * stride);
  }
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(width, 0);
  ihdr.writeUInt32BE(height, 4);
  ihdr[8] = 8; // 8-bit depth
  ihdr[9] = 6; // RGBA
  ihdr[10] = 0;
  ihdr[11] = 0;
  ihdr[12] = 0;
  const signature = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]);
  return Buffer.concat([
    signature,
    pngChunk("IHDR", ihdr),
    pngChunk("IDAT", deflateSync(raw, { level: 9 })),
    pngChunk("IEND", Buffer.alloc(0)),
  ]);
}

function encodeIco(pngEntries) {
  const header = Buffer.alloc(6);
  header.writeUInt16LE(0, 0);
  header.writeUInt16LE(1, 2); // ICO
  header.writeUInt16LE(pngEntries.length, 4);

  const dirEntries = [];
  let offset = 6 + pngEntries.length * 16;
  for (const { size, png } of pngEntries) {
    const entry = Buffer.alloc(16);
    entry[0] = size >= 256 ? 0 : size;
    entry[1] = size >= 256 ? 0 : size;
    entry[2] = 0;
    entry[3] = 0;
    entry.writeUInt16LE(1, 4);
    entry.writeUInt16LE(32, 6);
    entry.writeUInt32LE(png.length, 8);
    entry.writeUInt32LE(offset, 12);
    dirEntries.push(entry);
    offset += png.length;
  }
  return Buffer.concat([header, ...dirEntries, ...pngEntries.map((item) => item.png)]);
}

function main() {
  fs.mkdirSync(iconsDir, { recursive: true });
  const pngBySize = new Map();
  for (const size of [16, 24, 32, 48, 64, 128, 256]) {
    pngBySize.set(size, encodePng(size, size, renderRgba(size, { alertBadge: false })));
  }

  fs.writeFileSync(path.join(iconsDir, "32x32.png"), pngBySize.get(32));
  fs.writeFileSync(path.join(iconsDir, "128x128.png"), pngBySize.get(128));
  fs.writeFileSync(path.join(iconsDir, "icon.png"), pngBySize.get(256));
  fs.writeFileSync(path.join(iconsDir, "tray-normal.png"), pngBySize.get(64));
  fs.writeFileSync(path.join(iconsDir, "tray-alert.png"), encodePng(64, 64, renderRgba(64, { alertBadge: true })));
  fs.writeFileSync(
    path.join(iconsDir, "icon.ico"),
    encodeIco([16, 24, 32, 48, 64, 128, 256].map((size) => ({ size, png: pngBySize.get(size) }))),
  );
  console.log(`[desktop-icons] Generated icons under ${path.relative(repoRoot, iconsDir)}`);
}

main();
