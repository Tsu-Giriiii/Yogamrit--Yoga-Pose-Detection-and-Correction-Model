/* Minimal standalone QR Code Model 2 generator (Byte mode, ECC Level M, Versions 1-10) */
(function (global) {
  "use strict";

  const EXP = new Uint8Array(512);
  const LOG = new Uint8Array(256);
  (function initGF() {
    let x = 1;
    for (let i = 0; i < 255; i++) {
      EXP[i] = x;
      LOG[x] = i;
      x <<= 1;
      if (x & 0x100) x ^= 0x11d;
    }
    for (let i = 255; i < 512; i++) EXP[i] = EXP[i - 255];
  })();

  function gfMul(a, b) {
    if (a === 0 || b === 0) return 0;
    return EXP[LOG[a] + LOG[b]];
  }

  function polyMul(p, q) {
    const res = new Uint8Array(p.length + q.length - 1);
    for (let i = 0; i < p.length; i++) {
      for (let j = 0; j < q.length; j++) {
        res[i + j] ^= gfMul(p[i], q[j]);
      }
    }
    return res;
  }

  function rsGenerator(degree) {
    let g = new Uint8Array([1]);
    for (let i = 0; i < degree; i++) {
      g = polyMul(g, new Uint8Array([1, EXP[i]]));
    }
    return g;
  }

  function rsRemainder(data, ecLen) {
    const gen = rsGenerator(ecLen);
    const buf = new Uint8Array(data.length + ecLen);
    buf.set(data);
    for (let i = 0; i < data.length; i++) {
      const factor = buf[i];
      if (factor !== 0) {
        for (let j = 0; j < gen.length; j++) {
          buf[i + j] ^= gfMul(gen[j], factor);
        }
      }
    }
    return buf.slice(data.length);
  }

  // [version]: [dataCapacityBytes, ecPerBlock, blocksG1, dataPerBlockG1, blocksG2, dataPerBlockG2, alignCoords]
  const SPECS_M = {
    1: [16, 10, 1, 16, 0, 0, []],
    2: [28, 16, 1, 28, 0, 0, [6, 18]],
    3: [44, 26, 1, 44, 0, 0, [6, 22]],
    4: [64, 18, 2, 32, 0, 0, [6, 26]],
    5: [86, 24, 2, 43, 0, 0, [6, 30]],
    6: [108, 16, 4, 27, 0, 0, [6, 34]],
    7: [124, 18, 4, 31, 0, 0, [6, 22, 38]],
    8: [154, 22, 2, 38, 2, 39, [6, 24, 42]],
    9: [182, 22, 3, 36, 2, 37, [6, 26, 46]],
    10: [216, 26, 4, 43, 1, 44, [6, 28, 50]],
  };

  function encodeByteData(text) {
    const bytes = new TextEncoder().encode(text);
    let version = 1;
    while (version <= 10) {
      const cap = SPECS_M[version][0];
      const countBits = version <= 9 ? 8 : 16;
      const neededBytes = Math.ceil((4 + countBits + bytes.length * 8) / 8);
      if (neededBytes <= cap) break;
      version++;
    }
    if (version > 10) version = 10;

    const spec = SPECS_M[version];
    const dataCap = spec[0];
    const countBits = version <= 9 ? 8 : 16;
    const bits = [];

    function pushBits(val, len) {
      for (let i = len - 1; i >= 0; i--) bits.push((val >>> i) & 1);
    }

    pushBits(0b0100, 4); // Byte mode
    pushBits(bytes.length, countBits);
    for (let i = 0; i < bytes.length; i++) pushBits(bytes[i], 8);
    for (let i = 0; i < 4 && bits.length < dataCap * 8; i++) bits.push(0);
    while (bits.length % 8 !== 0) bits.push(0);

    const codewords = [];
    for (let i = 0; i < bits.length; i += 8) {
      let b = 0;
      for (let j = 0; j < 8; j++) b = (b << 1) | bits[i + j];
      codewords.push(b);
    }
    const padBytes = [0xec, 0x11];
    let pIdx = 0;
    while (codewords.length < dataCap) {
      codewords.push(padBytes[pIdx % 2]);
      pIdx++;
    }

    const [, ecPerBlock, g1Blocks, g1Len, g2Blocks, g2Len] = spec;
    const dataBlocks = [];
    const ecBlocks = [];
    let offset = 0;
    for (let b = 0; b < g1Blocks; b++) {
      const blk = new Uint8Array(codewords.slice(offset, offset + g1Len));
      dataBlocks.push(blk);
      ecBlocks.push(rsRemainder(blk, ecPerBlock));
      offset += g1Len;
    }
    for (let b = 0; b < g2Blocks; b++) {
      const blk = new Uint8Array(codewords.slice(offset, offset + g2Len));
      dataBlocks.push(blk);
      ecBlocks.push(rsRemainder(blk, ecPerBlock));
      offset += g2Len;
    }

    const finalBytes = [];
    const maxDataLen = Math.max(g1Len, g2Len);
    for (let i = 0; i < maxDataLen; i++) {
      for (const blk of dataBlocks) if (i < blk.length) finalBytes.push(blk[i]);
    }
    for (let i = 0; i < ecPerBlock; i++) {
      for (const blk of ecBlocks) finalBytes.push(blk[i]);
    }

    return { version, finalBytes, align: spec[6] };
  }

  function buildMatrix(version, finalBytes, alignCoords) {
    const size = version * 4 + 17;
    const grid = Array.from({ length: size }, () => new Int8Array(size).fill(-1));
    const isFunc = Array.from({ length: size }, () => new Uint8Array(size));

    function setFunc(r, c, val) {
      if (r >= 0 && r < size && c >= 0 && c < size) {
        grid[r][c] = val;
        isFunc[r][c] = 1;
      }
    }

    function drawFinder(top, left) {
      for (let dr = -1; dr <= 7; dr++) {
        for (let dc = -1; dc <= 7; dc++) {
          const r = top + dr;
          const c = left + dc;
          if (r < 0 || r >= size || c < 0 || c >= size) continue;
          const on =
            dr >= 0 &&
            dr <= 6 &&
            dc >= 0 &&
            dc <= 6 &&
            (dr === 0 || dr === 6 || dc === 0 || dc === 6 || (dr >= 2 && dr <= 4 && dc >= 2 && dc <= 4));
          setFunc(r, c, on ? 1 : 0);
        }
      }
    }

    drawFinder(0, 0);
    drawFinder(0, size - 7);
    drawFinder(size - 7, 0);

    for (let i = 8; i < size - 8; i++) {
      setFunc(6, i, i % 2 === 0 ? 1 : 0);
      setFunc(i, 6, i % 2 === 0 ? 1 : 0);
    }

    // Alignment patterns
    for (const r of alignCoords) {
      for (const c of alignCoords) {
        if (isFunc[r][c]) continue;
        for (let dr = -2; dr <= 2; dr++) {
          for (let dc = -2; dc <= 2; dc++) {
            const on =
              Math.abs(dr) === 2 || Math.abs(dc) === 2 || (dr === 0 && dc === 0);
            setFunc(r + dr, c + dc, on ? 1 : 0);
          }
        }
      }
    }

    // Reserve format info + dark module
    for (let i = 0; i < 9; i++) {
      if (!isFunc[8][i]) setFunc(8, i, 0);
      if (!isFunc[i][8]) setFunc(i, 8, 0);
    }
    for (let i = size - 8; i < size; i++) {
      setFunc(8, i, 0);
      setFunc(i, 8, 0);
    }
    setFunc(size - 8, 8, 1);

    // Version info for >= 7
    if (version >= 7) {
      let rem = version;
      for (let i = 0; i < 12; i++) rem = (rem << 1) ^ ((rem >>> 11) * 0x1f25);
      const bits = (version << 12) | rem;
      for (let i = 0; i < 18; i++) {
        const bit = (bits >>> i) & 1;
        const a = size - 11 + (i % 3);
        const b = Math.floor(i / 3);
        setFunc(a, b, bit);
        setFunc(b, a, bit);
      }
    }

    // Place data bits (zigzag)
    const allBits = [];
    for (const byte of finalBytes) {
      for (let b = 7; b >= 0; b--) allBits.push((byte >>> b) & 1);
    }

    let bitIdx = 0;
    let upward = true;
    for (let right = size - 1; right >= 1; right -= 2) {
      if (right === 6) right = 5;
      for (let step = 0; step < size; step++) {
        const r = upward ? size - 1 - step : step;
        for (let lr = 0; lr < 2; lr++) {
          const c = right - lr;
          if (!isFunc[r][c]) {
            grid[r][c] = bitIdx < allBits.length ? allBits[bitIdx++] : 0;
          }
        }
      }
      upward = !upward;
    }

    // Apply mask 0: (r + c) % 2 === 0 + format bits for ECC M (00) + mask 0 (000) -> 101010000010010
    for (let r = 0; r < size; r++) {
      for (let c = 0; c < size; c++) {
        if (!isFunc[r][c] && (r + c) % 2 === 0) {
          grid[r][c] ^= 1;
        }
      }
    }

    // Format info for ECC M (00) & mask 0 (000) -> 0x5412 (bit 14 MSB .. bit 0 LSB)
    const fmt = 0x5412;
    for (let i = 0; i <= 5; i++) setFunc(8, i, (fmt >>> (14 - i)) & 1);
    setFunc(8, 7, (fmt >>> 8) & 1);
    setFunc(8, 8, (fmt >>> 7) & 1);
    setFunc(7, 8, (fmt >>> 6) & 1);
    for (let i = 0; i <= 5; i++) setFunc(5 - i, 8, (fmt >>> (5 - i)) & 1);

    for (let i = 0; i <= 6; i++) setFunc(size - 1 - i, 8, (fmt >>> (14 - i)) & 1);
    for (let i = 0; i <= 7; i++) setFunc(8, size - 8 + i, (fmt >>> (7 - i)) & 1);
    setFunc(size - 8, 8, 1);

    return grid;
  }

  function renderQRCodeSVG(text, pxSize = 200) {
    const { version, finalBytes, align } = encodeByteData(text);
    const grid = buildMatrix(version, finalBytes, align);
    const size = grid.length;
    const quiet = 4;
    const total = size + quiet * 2;
    let paths = "";
    for (let r = 0; r < size; r++) {
      for (let c = 0; c < size; c++) {
        if (grid[r][c] === 1) {
          paths += `M${c + quiet},${r + quiet}h1v1h-1z`;
        }
      }
    }
    return `<svg xmlns="http://www.w3.org/2000/svg" width="${pxSize}" height="${pxSize}" viewBox="0 0 ${total} ${total}" shape-rendering="crispEdges"><rect width="${total}" height="${total}" fill="#ffffff"/><path d="${paths}" fill="#18221e"/></svg>`;
  }

  global.YogamritQR = { renderSVG: renderQRCodeSVG };
})(window);
