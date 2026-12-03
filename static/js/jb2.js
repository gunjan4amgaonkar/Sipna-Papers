// JBIG2 generic-region encoder (the arithmetic-coded fax-style format scanners use). It stores a black-and-white page
// in about 25% less space than CCITT G4, so a page can stay as sharp and still fit in 30 KB.
// Input: one byte per pixel, 1 = ink, 0 = paper. Output: the coded data only; the server adds the (fixed) headers.
var QE = [[0x5601,1,1,1],[0x3401,2,6,0],[0x1801,3,9,0],[0x0AC1,4,12,0],[0x0521,5,29,0],[0x0221,38,33,0],[0x5601,7,6,1],[0x5401,8,14,0],[0x4801,9,14,0],[0x3801,10,14,0],[0x3001,11,17,0],[0x2401,12,18,0],[0x1C01,13,20,0],[0x1601,29,21,0],[0x5601,15,14,1],[0x5401,16,14,0],[0x5101,17,15,0],[0x4801,18,16,0],[0x3801,19,17,0],[0x3401,20,18,0],[0x3001,21,19,0],[0x2801,22,19,0],[0x2401,23,20,0],[0x2201,24,21,0],[0x1C01,25,22,0],[0x1801,26,23,0],[0x1601,27,24,0],[0x1401,28,25,0],[0x1201,29,26,0],[0x1101,30,27,0],[0x0AC1,31,28,0],[0x09C1,32,29,0],[0x08A1,33,30,0],[0x0521,34,31,0],[0x0441,35,32,0],[0x02A1,36,33,0],[0x0221,37,34,0],[0x0141,38,35,0],[0x0111,39,36,0],[0x0085,40,37,0],[0x0049,41,38,0],[0x0025,42,39,0],[0x0015,43,40,0],[0x0009,44,41,0],[0x0005,45,42,0],[0x0001,45,43,0],[0x5601,46,46,0]];
var QEV = new Uint16Array(47), NMPS = new Uint8Array(47), NLPS = new Uint8Array(47), SW = new Uint8Array(47);
QE.forEach(function (q, i) { QEV[i] = q[0]; NMPS[i] = q[1]; NLPS[i] = q[2]; SW[i] = q[3]; });

export function encodeJB2(px, w, h) {
  var I = new Uint8Array(65536), M = new Uint8Array(65536);
  var buf = new Uint8Array(1 << 15), n = 1;                    // buf[0] is the dummy byte the coder starts on
  var A = 0x8000, C = 0, CT = 12;
  function push(b) {
    if (n >= buf.length) { var nb = new Uint8Array(buf.length * 2); nb.set(buf); buf = nb; }
    buf[n++] = b;
  }
  function byteout() {
    if (buf[n - 1] === 0xFF) { push((C >>> 20) & 0xFF); C &= 0xFFFFF; CT = 7; }
    else if (C < 0x8000000) { push((C >>> 19) & 0xFF); C &= 0x7FFFF; CT = 8; }
    else {
      buf[n - 1]++;
      if (buf[n - 1] === 0xFF) { C &= 0x7FFFFFF; push((C >>> 20) & 0xFF); C &= 0xFFFFF; CT = 7; }
      else { push((C >>> 19) & 0xFF); C &= 0x7FFFF; CT = 8; }
    }
  }
  var r2 = new Uint8Array(w + 8), r1 = new Uint8Array(w + 8), r0 = new Uint8Array(w + 8), y, x, t;   // rows y-2, y-1, y (4 px padding)
  for (y = 0; y < h; y++) {
    var o = y * w;
    for (x = 0; x < w; x++) r0[x + 4] = px[o + x];
    for (x = 4 + w; x < w + 8; x++) r0[x] = 0;
    // windows: row y-2 covers x-2..x+2 (5 bits), row y-1 covers x-3..x+3 (7 bits), row y covers x-4..x-1 (4 bits)
    var w2 = (r2[4] << 2) | (r2[5] << 1) | r2[6];                // x = 0: pixels -2,-1 are 0, then 0,1,2
    var w1 = (r1[4] << 3) | (r1[5] << 2) | (r1[6] << 1) | r1[7];
    var w0 = 0;
    for (x = 0; x < w; x++) {
      var cx = (w2 << 11) | (w1 << 4) | w0, d = r0[x + 4];
      var i = I[cx], qe = QEV[i];
      if (d === M[cx]) {
        A -= qe;
        if ((A & 0x8000) === 0) {
          if (A < qe) A = qe; else C += qe;
          I[cx] = NMPS[i];
          do { A <<= 1; C <<= 1; if (--CT === 0) byteout(); } while ((A & 0x8000) === 0);
        } else C += qe;
      } else {
        A -= qe;
        if (A < qe) C += qe; else A = qe;
        if (SW[i]) M[cx] ^= 1;
        I[cx] = NLPS[i];
        do { A <<= 1; C <<= 1; if (--CT === 0) byteout(); } while ((A & 0x8000) === 0);
      }
      w2 = ((w2 << 1) & 31) | r2[x + 7];
      w1 = ((w1 << 1) & 127) | r1[x + 8];
      w0 = ((w0 << 1) & 15) | d;
    }
    t = r2; r2 = r1; r1 = r0; r0 = t;
  }
  t = C + A; C |= 0xFFFF; if (C >= t) C -= 0x8000;
  C <<= CT; byteout(); C <<= CT; byteout();
  if (buf[n - 1] !== 0xFF) push(0xFF);
  push(0xAC);
  return buf.slice(1, n);
}
