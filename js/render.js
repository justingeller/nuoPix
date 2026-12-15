// nouPix · js/render.js
// Rendering: the GPU mixer that composites zones and layers, looks and fades between them, sampling the
// composition at every pixel of the fixtures, and the highlight and test patterns. Uses util, model, geometry, sources.

/* ---------- mixer: composites zones and layers on the GPU ---------- */
// Its own WebGL context, separate from the shaders'. Each zone's layers are blended at the zone's size,
// crossfaded if the zone is fading, then laid onto the output canvas at the zone's place with its opacity.
// That canvas is what the stage shows and what the pixels are sampled from.
const mixer = (() => {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = 16;
  let g = null;
  // WebGL2 where there is one (nearly everywhere), for reading the previews back without waiting; the shaders are
  // WebGL1's, which WebGL2 runs the same
  const opts = { preserveDrawingBuffer: true, alpha: false, antialias: false, depth: false };
  try { g = canvas.getContext('webgl2', opts) || canvas.getContext('webgl', opts); } catch (e) { g = null; }
  const gl2 = typeof WebGL2RenderingContext !== 'undefined' && g instanceof WebGL2RenderingContext;
  if (!g) return { ok: false, canvas };
  const VS = 'attribute vec2 p; varying vec2 uv; void main() { uv = p * 0.5 + 0.5; gl_Position = vec4(p, 0.0, 1.0); }';
  const BLEND = `precision mediump float; varying vec2 uv; uniform sampler2D base, top, topA; uniform vec2 scale; uniform float opacity; uniform int mode, useA;
vec3 blend(vec3 b, vec3 t) {
  if (mode == 1) return b + t;
  if (mode == 2) return 1.0 - (1.0 - b) * (1.0 - t);
  if (mode == 3) return b * t;
  if (mode == 4) return b - t;
  if (mode == 5) return max(b, t);
  if (mode == 6) return min(b, t);
  if (mode == 7) return abs(b - t);
  return t;
}
void main() {
  vec4 b = texture2D(base, uv * scale), t = texture2D(top, uv * scale);
  // an effect with see-through colours: how see-through each point is, drawn with its colours as their alpha
  float a = useA == 1 ? t.a * texture2D(topA, uv * scale).r : t.a;
  gl_FragColor = vec4(mix(b.rgb, clamp(blend(b.rgb, t.rgb), 0.0, 1.0), a * opacity), 1.0);
}`;
  const MIX = 'precision mediump float; varying vec2 uv; uniform sampler2D a, b; uniform vec2 sa, sb; uniform float t;\nvoid main() { gl_FragColor = vec4(mix(texture2D(a, uv * sa).rgb, texture2D(b, uv * sb).rgb, t), 1.0); }';
  // Sampling: every fixture pixel is one point of a small target that reads the output at the pixel's position,
  // so only the pixels come back from the GPU, not the whole area the fixtures cover
  const SAMPLE_VS = 'attribute vec4 p; uniform vec2 dsz; varying highp vec2 uv;\nvoid main() { uv = p.zw; gl_Position = vec4((p.xy + 0.5) / dsz * 2.0 - 1.0, 0.0, 1.0); gl_PointSize = 1.0; }';
  const SAMPLE_FS = 'precision highp float; varying highp vec2 uv; uniform sampler2D frame;\nvoid main() { gl_FragColor = texture2D(frame, uv); }';
  const program = (vs, fs) => {
    const p = g.createProgram();
    for (const [type, code] of [[g.VERTEX_SHADER, vs], [g.FRAGMENT_SHADER, fs]]) { const s = g.createShader(type); g.shaderSource(s, code); g.compileShader(s); g.attachShader(p, s); }
    g.bindAttribLocation(p, 0, 'p');
    g.linkProgram(p);
    const u = {};
    for (const n of ['base', 'top', 'topA', 'useA', 'scale', 'opacity', 'mode', 'a', 'b', 'sa', 'sb', 't', 'dsz', 'frame']) u[n] = g.getUniformLocation(p, n);
    return { p, u, ok: !!g.getProgramParameter(p, g.LINK_STATUS) };
  };
  const texture = () => {
    const t = g.createTexture();
    g.bindTexture(g.TEXTURE_2D, t);
    for (const k of [g.TEXTURE_MIN_FILTER, g.TEXTURE_MAG_FILTER]) g.texParameteri(g.TEXTURE_2D, k, g.NEAREST);
    for (const k of [g.TEXTURE_WRAP_S, g.TEXTURE_WRAP_T]) g.texParameteri(g.TEXTURE_2D, k, g.CLAMP_TO_EDGE);
    return t;
  };
  const target = () => ({ tex: texture(), fb: g.createFramebuffer(), w: 0, h: 0 });
  const size = (t, w, h) => {
    if (t.w === w && t.h === h) return;
    t.w = w; t.h = h;
    g.bindTexture(g.TEXTURE_2D, t.tex);
    g.texImage2D(g.TEXTURE_2D, 0, g.RGBA, w, h, 0, g.RGBA, g.UNSIGNED_BYTE, null);
    g.bindFramebuffer(g.FRAMEBUFFER, t.fb);
    g.framebufferTexture2D(g.FRAMEBUFFER, g.COLOR_ATTACHMENT0, g.TEXTURE_2D, t.tex, 0);
  };
  // GPU resources. They are made again when the browser restores the context after losing it (a GPU reset).
  let blendP, mixP, quad, slots, cur, area, upload, uploadA, zones, TW, TH, CW, CH, smp, small, smallBuf;
  const reads = new Map();   // preview canvas -> its read under way: { buf, fence, w, h }
  // A zone's last picture drawn at w × hh into the small target, to be read back (a preview, a scene's picture)
  function drawSmall(Z, w, hh) {
    if (!small) small = target();
    size(small, w, hh);
    pass(small.fb, 0, 0, w, hh, mixP, u => { bindTex(0, Z.out.tex, u.a); bindTex(1, Z.out.tex, u.b); g.uniform2f(u.sa, 1, 1); g.uniform2f(u.sb, 1, 1); g.uniform1f(u.t, 1); });
  }
  function init() {
    reads.clear();
    blendP = program(VS, BLEND); mixP = program(VS, MIX);
    quad = g.createBuffer();
    g.bindBuffer(g.ARRAY_BUFFER, quad);
    g.bufferData(g.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, -1, 1, 1, -1, 1, 1]), g.STATIC_DRAW);
    g.enableVertexAttribArray(0);
    g.vertexAttribPointer(0, 2, g.FLOAT, false, 0, 0);
    g.pixelStorei(g.UNPACK_FLIP_Y_WEBGL, true); // textures upright in GL terms, like the canvas that is read back
    g.pixelStorei(g.UNPACK_COLORSPACE_CONVERSION_WEBGL, g.NONE);
    slots = [[target(), target()], [target(), target()]]; // ping-pong pairs: 0 = a zone's current look, 1 = the look it fades from
    cur = [0, 0]; area = [[1, 1], [1, 1]];                 // area = the zone size accumulated in each slot
    upload = texture(); uploadA = texture();
    zones = new Map();                                      // zone id -> { out: its picture, frozen: a copy to fade from }
    TW = 1; TH = 1; CW = 0; CH = 0;
    small = null;                                           // a zone's picture made small, for a preview (thumb)
    // Exact sampling needs full float precision in fragment shaders; without it the area is read back instead.
    smp = null;
    const hp = g.getShaderPrecisionFormat(g.FRAGMENT_SHADER, g.HIGH_FLOAT);
    if (hp && hp.precision >= 23) {
      const prog = program(SAMPLE_VS, SAMPLE_FS), maxT = g.getParameter(g.MAX_TEXTURE_SIZE), maxV = g.getParameter(g.MAX_VIEWPORT_DIMS);
      if (prog.ok) smp = { prog, buf: g.createBuffer(), frame: texture(), fw: 0, fh: 0, dst: target(), W: Math.min(1024, maxT, maxV[0]), maxRows: Math.min(maxT, maxV[1]), rows: 0, count: 0, n: -1, version: -1, out: null };
    }
  }
  init();
  canvas.addEventListener('webglcontextlost', e => e.preventDefault()); // so the browser restores it
  canvas.addEventListener('webglcontextrestored', init);
  const buf = (w, hh) => { if (!smallBuf || smallBuf.length !== w * hh * 4) smallBuf = new Uint8ClampedArray(w * hh * 4); return new Uint8Array(smallBuf.buffer); };
  // GL's rows go up from the bottom: the 2D canvas's go down
  const show = (c, raw, w, hh) => {
    const img = c.getContext('2d').createImageData(w, hh), row = w * 4;
    for (let y = 0; y < hh; y++) img.data.set(raw.subarray((hh - 1 - y) * row, (hh - y) * row), y * row);
    c.getContext('2d').putImageData(img, 0, 0);
  };
  const bindTex = (unit, t, loc) => { g.activeTexture(g.TEXTURE0 + unit); g.bindTexture(g.TEXTURE_2D, t); g.uniform1i(loc, unit); };
  const pass = (fb, x, y, w, h, prog, set) => { g.bindFramebuffer(g.FRAMEBUFFER, fb); g.viewport(x, y, w, h); g.useProgram(prog.p); set(prog.u); g.drawArrays(g.TRIANGLES, 0, 6); };
  return {
    ok: true, canvas,
    lost: () => g.isContextLost(),
    sampling: () => !!smp,
    // textures match the source canvases (tw × th); the output canvas is the composition (cw × ch)
    resize(tw, th, cw, ch) {
      if (tw !== TW || th !== TH) { TW = tw; TH = th; for (const pair of slots) for (const t of pair) size(t, tw, th); }
      if (cw !== CW || ch !== CH) { CW = canvas.width = cw; CH = canvas.height = ch; }
    },
    clear() { g.bindFramebuffer(g.FRAMEBUFFER, null); g.viewport(0, 0, CW, CH); g.clearColor(0, 0, 0, 1); g.clear(g.COLOR_BUFFER_BIT); },
    begin(slot, w, h) {
      cur[slot] = 0; area[slot] = [w, h];
      g.bindFramebuffer(g.FRAMEBUFFER, slots[slot][0].fb);
      g.clearColor(0, 0, 0, 1); g.clear(g.COLOR_BUFFER_BIT);
    },
    // alpha: drawing an effect's see-through colours as greys (sources.js, alphaDraw), after its colours are taken
    layer(slot, image, mode, opacity, alpha) {
      g.activeTexture(g.TEXTURE1); g.bindTexture(g.TEXTURE_2D, upload);
      g.texImage2D(g.TEXTURE_2D, 0, g.RGBA, g.RGBA, g.UNSIGNED_BYTE, image);
      const ai = alpha ? alpha() : null;
      if (ai) { g.activeTexture(g.TEXTURE2); g.bindTexture(g.TEXTURE_2D, uploadA); g.texImage2D(g.TEXTURE_2D, 0, g.RGBA, g.RGBA, g.UNSIGNED_BYTE, ai); }
      const from = slots[slot][cur[slot]], to = slots[slot][1 - cur[slot]], [w, h] = area[slot];
      pass(to.fb, 0, 0, w, h, blendP, u => { bindTex(0, from.tex, u.base); bindTex(1, upload, u.top); bindTex(2, uploadA, u.topA); g.uniform1i(u.useA, ai ? 1 : 0); g.uniform2f(u.scale, w / TW, h / TH); g.uniform1f(u.opacity, opacity); g.uniform1i(u.mode, mode); });
      cur[slot] = 1 - cur[slot];
    },
    // The zone's picture: its current look, crossfaded by t from slot 1 or from its frozen frame (from = null: no fade)
    zone(z, from, t) {
      let Z = zones.get(z.id);
      if (!Z) zones.set(z.id, Z = { out: target(), frozen: null });
      size(Z.out, z.w, z.h);
      const b = slots[0][cur[0]].tex, bw = area[0][0] / TW, bh = area[0][1] / TH;
      const [a, aw, ah] = from === 1 ? [slots[1][cur[1]].tex, area[1][0] / TW, area[1][1] / TH] : from === 'frozen' && Z.frozen ? [Z.frozen, 1, 1] : [b, bw, bh];
      pass(Z.out.fb, 0, 0, z.w, z.h, mixP, u => { bindTex(0, a, u.a); bindTex(1, b, u.b); g.uniform2f(u.sa, aw, ah); g.uniform2f(u.sb, bw, bh); g.uniform1f(u.t, from == null ? 1 : t); });
    },
    // Keep a copy of the zone's picture, to fade from when a fade is interrupted by another
    freeze(z) {
      const Z = zones.get(z.id);
      if (!Z || !Z.out.w) return false;
      if (!Z.frozen) Z.frozen = texture();
      g.bindFramebuffer(g.FRAMEBUFFER, Z.out.fb);
      g.activeTexture(g.TEXTURE0); g.bindTexture(g.TEXTURE_2D, Z.frozen);
      g.copyTexImage2D(g.TEXTURE_2D, 0, g.RGBA, 0, 0, Z.out.w, Z.out.h, 0);
      return true;
    },
    // Lay the zone's picture onto the output at its place, over what is there, by its opacity; only inside r
    // (composition pixels, y down) when given
    composite(z, opacity, r) {
      const Z = zones.get(z.id);
      g.enable(g.BLEND); g.blendColor(0, 0, 0, opacity); g.blendFunc(g.CONSTANT_ALPHA, g.ONE_MINUS_CONSTANT_ALPHA);
      if (r) { g.enable(g.SCISSOR_TEST); g.scissor(r.x, CH - r.y - r.h, r.w, r.h); }
      pass(null, z.x, CH - z.y - z.h, z.w, z.h, mixP, u => { bindTex(0, Z.out.tex, u.a); bindTex(1, Z.out.tex, u.b); g.uniform2f(u.sa, 1, 1); g.uniform2f(u.sb, 1, 1); g.uniform1f(u.t, 1); });
      g.disable(g.BLEND); g.disable(g.SCISSOR_TEST);
    },
    // The zone's last picture, small, into a 2D canvas (a preview): drawn at the canvas's size and read back, which
    // is little data. False when the zone has no picture yet.
    thumb(z, c) {
      const Z = zones.get(z.id), w = c.width, hh = c.height;
      if (!Z || !Z.out.w || !w || !hh) return false;
      // With WebGL2 the picture is read into a buffer on the GPU and shown a frame or two later, once the GPU is done:
      // reading it at once (readPixels) would make the page wait for all the GPU's work, and the output frame with it
      let R = gl2 && reads.get(c);
      if (R && R.fence) {
        const st = g.clientWaitSync(R.fence, 0, 0);
        if (st === g.TIMEOUT_EXPIRED) return true;   // not ready yet: the last picture stays
        g.deleteSync(R.fence); R.fence = null;
        if (st !== g.WAIT_FAILED && c.width === R.w && c.height === R.h) {
          const raw = buf(R.w, R.h);
          g.bindBuffer(g.PIXEL_PACK_BUFFER, R.buf); g.getBufferSubData(g.PIXEL_PACK_BUFFER, 0, raw); g.bindBuffer(g.PIXEL_PACK_BUFFER, null);
          show(c, raw, R.w, R.h);
        }
      }
      drawSmall(Z, w, hh);
      if (gl2) {
        if (!R) reads.set(c, R = { buf: g.createBuffer(), fence: null, w: 0, h: 0 });
        g.bindBuffer(g.PIXEL_PACK_BUFFER, R.buf);
        if (R.w !== w || R.h !== hh) { R.w = w; R.h = hh; g.bufferData(g.PIXEL_PACK_BUFFER, w * hh * 4, g.STREAM_READ); }
        g.readPixels(0, 0, w, hh, g.RGBA, g.UNSIGNED_BYTE, 0);
        g.bindBuffer(g.PIXEL_PACK_BUFFER, null);
        R.fence = g.fenceSync(g.SYNC_GPU_COMMANDS_COMPLETE, 0);
        g.flush();
        return true;
      }
      const raw = buf(w, hh);
      g.readPixels(0, 0, w, hh, g.RGBA, g.UNSIGNED_BYTE, raw);
      show(c, raw, w, hh);
      return true;
    },
    // The zone's picture now, w × hh, in a new 2D canvas: read at once (the page waits for the GPU this once), for a
    // scene's picture. Null when the zone has no picture yet.
    grab(z, w, hh) {
      const Z = zones.get(z.id);
      if (!Z || !Z.out.w) return null;
      drawSmall(Z, w, hh);
      const raw = new Uint8Array(w * hh * 4);
      g.readPixels(0, 0, w, hh, g.RGBA, g.UNSIGNED_BYTE, raw);
      const c = document.createElement('canvas');
      c.width = w; c.height = hh;
      show(c, raw, w, hh);
      return c;
    },
    // Preview canvases that are gone from the page (the panel drawn anew): their buffers go too
    forgetGone() {
      for (const [c, R] of [...reads]) if (!c.isConnected) { if (R.fence) g.deleteSync(R.fence); g.deleteBuffer(R.buf); reads.delete(c); }
    },
    prune(ids) {
      for (const [id, Z] of zones) {
        if (ids.has(id)) continue;
        g.deleteTexture(Z.out.tex); g.deleteFramebuffer(Z.out.fb); if (Z.frozen) g.deleteTexture(Z.frozen);
        zones.delete(id);
      }
    },
    // The output's colour at every fixture pixel: 4 bytes per pixel, in fixture order, 0 for pixels outside the
    // area bb (in composition pixels, y down). The layout of points is rebuilt when the geometry version changes.
    // Returns null if this GPU can't sample exactly; the caller then reads the area back with read().
    sample(bb, list, version) {
      const S = smp;
      if (!S) return null;
      let n = 0;
      for (const f of list) n += f._n;
      const rw = bb.x1 - bb.x0 + 1, rh = bb.y1 - bb.y0 + 1;
      if (S.version !== version || S.n !== n) {
        const rows = Math.max(1, Math.ceil(n / S.W));
        if (rows > S.maxRows) return null;
        const pts = new Float32Array(n * 4);
        let q = 0, c = 0;
        for (const f of list) {
          const P = f._pts;
          for (let i = 0; i < f._n; i++, q++) {
            const x = Math.floor(P[2 * i]), y = Math.floor(P[2 * i + 1]);
            if (!(x >= bb.x0 && x <= bb.x1 && y >= bb.y0 && y <= bb.y1)) continue;
            pts[c++] = q % S.W; pts[c++] = Math.floor(q / S.W); pts[c++] = (x - bb.x0 + 0.5) / rw; pts[c++] = (bb.y1 - y + 0.5) / rh;
          }
        }
        g.bindBuffer(g.ARRAY_BUFFER, S.buf);
        g.bufferData(g.ARRAY_BUFFER, pts.subarray(0, c), g.STATIC_DRAW);
        g.bindBuffer(g.ARRAY_BUFFER, quad);
        Object.assign(S, { count: c / 4, rows, n, version, out: new Uint8Array(S.W * rows * 4) });
        size(S.dst, S.W, rows);
      }
      // copy the area out of the output canvas, then read it at each pixel
      g.activeTexture(g.TEXTURE0); g.bindTexture(g.TEXTURE_2D, S.frame);
      if (S.fw !== rw || S.fh !== rh) { S.fw = rw; S.fh = rh; g.texImage2D(g.TEXTURE_2D, 0, g.RGB, rw, rh, 0, g.RGB, g.UNSIGNED_BYTE, null); }
      g.bindFramebuffer(g.FRAMEBUFFER, null);
      g.copyTexSubImage2D(g.TEXTURE_2D, 0, 0, 0, bb.x0, CH - 1 - bb.y1, rw, rh);
      g.bindFramebuffer(g.FRAMEBUFFER, S.dst.fb);
      g.viewport(0, 0, S.W, S.rows);
      g.clearColor(0, 0, 0, 0); g.clear(g.COLOR_BUFFER_BIT);
      if (S.count) {
        g.useProgram(S.prog.p);
        g.uniform1i(S.prog.u.frame, 0); g.uniform2f(S.prog.u.dsz, S.W, S.rows);
        g.bindBuffer(g.ARRAY_BUFFER, S.buf); g.vertexAttribPointer(0, 4, g.FLOAT, false, 0, 0);
        g.drawArrays(g.POINTS, 0, S.count);
        g.bindBuffer(g.ARRAY_BUFFER, quad); g.vertexAttribPointer(0, 2, g.FLOAT, false, 0, 0);
      }
      // With WebGL2 the colours are read into a buffer on the GPU, and picked up on the next frame: by then the GPU has
      // long finished that frame, so the page doesn't wait for this one. Waiting for this frame meant waiting for all
      // the GPU's work queued with it (the stage, the panels, the previews), and every move in the interface delayed
      // the output. The lights are a frame behind the picture (25 ms at 40 a second). Just after the layout changes the
      // colours are read at once, so they always belong to the fixtures as they are. (No fences: Chrome updates them
      // only now and then for a canvas that isn't on screen.)
      const layout = version + '|' + n;
      if (gl2) {
        if (!S.pbo) S.pbo = g.createBuffer();
        g.bindBuffer(g.PIXEL_PACK_BUFFER, S.pbo);
        const ready = S.pend === layout && S.have === layout;
        if (ready) g.getBufferSubData(g.PIXEL_PACK_BUFFER, 0, S.out);
        else { g.bindBuffer(g.PIXEL_PACK_BUFFER, null); g.readPixels(0, 0, S.W, S.rows, g.RGBA, g.UNSIGNED_BYTE, S.out); g.bindBuffer(g.PIXEL_PACK_BUFFER, S.pbo); S.have = layout; }
        if (S.pboSize !== S.out.length) { S.pboSize = S.out.length; g.bufferData(g.PIXEL_PACK_BUFFER, S.out.length, g.STREAM_READ); }
        g.readPixels(0, 0, S.W, S.rows, g.RGBA, g.UNSIGNED_BYTE, 0);
        g.bindBuffer(g.PIXEL_PACK_BUFFER, null);
        S.pend = layout;
        g.flush();
        return S.out;
      }
      g.readPixels(0, 0, S.W, S.rows, g.RGBA, g.UNSIGNED_BYTE, S.out);
      return S.out;
    },
    read(x, y, w, h, buf) { g.bindFramebuffer(g.FRAMEBUFFER, null); g.readPixels(x, y, w, h, g.RGBA, g.UNSIGNED_BYTE, buf); },
  };
})();

/* ---------- zones, looks and fades ---------- */
// Crossfade a zone from what it shows now to whatever its layers become next
function startFade(z, dur, scene = null) {
  if (!(dur > 0.01) || !mixer.ok) { z._fade = null; return; }
  const frozen = !!z._fade && mixer.freeze(z); // a fade is already running: continue from exactly what the zone shows now
  z._fade = { from: frozen ? null : cloneLayers(z.layers), start: clockT, dur, scene };
}
// Change a zone to one of its scenes, crossfading over fade seconds (0 cuts)
function recallScene(z, sc, fade) {
  startFade(z, fade, sc.id);
  z.layers = cloneLayers(sc.layers).map(L => Object.assign(L, { src: srcById(L.src) ? L.src : null }));
  z.scene = sc.id; z._tlAnim = false; z._stopping = null;
}
// Play a source in a layer of the selected zone (the selected layer by default), crossfading over the transition time
function loadSource(id, L = selLayer()) {
  const z = selZone();
  if (!z) return;
  if (!L) { L = newLayer(); z.layers.push(L); }
  ui.layer = L.id;
  if (L.src !== id) { startFade(z, project.settings.transition); L.src = id; }
  syncMedia();
  refreshScenes();
}
// Zones fully covered by an opaque zone above them, or at zero opacity, cannot be seen and are not drawn
function hiddenZone(i) {
  const zs = project.zones, z = zs[i];
  if (!(zoneLevel(z) > 0)) return true;
  for (let j = i + 1; j < zs.length; j++) {
    const o = zs[j];
    if (zoneLevel(o) >= 1 && o.x <= z.x && o.y <= z.y && o.x + o.w >= z.x + z.w && o.y + o.h >= z.y + z.h) return true;
  }
  return false;
}
let preview = null; // { layer, canvas }: the Content tab's live picture of the selected layer
function renderLook(layers, slot, z) {
  mixer.begin(slot, z.w, z.h);
  const level = zoneFollows(z) ? macrosOf(z).intensity.v : 1;   // the zone's Intensity macro, on scenes
  for (const L of layers) {
    if (!L.on || !(L.opacity > 0)) continue;
    const c = renderSource(srcById(L.src), L, z.w, z.h, z);
    if (!c) continue;
    if (slot === 0 && preview && preview.layer === L) drawPreview(c, z);
    mixer.layer(slot, c, BLEND_IDX[L.blend] || 0, L.opacity * level, alphaDraw);
  }
}
// Everything that only shows the picture (the stage, a layer's preview, the source under the mouse, the X-Fader's
// previews) is drawn on the same output frames, the view frames: every one up to 60 a second (as many as a screen
// shows), every second one above that. So a strobe or a fast line looks the same in all of them and as the LEDs get
// it, frame for frame, where each drawing at a rate of its own beat against the output in its own way.
const viewEvery = () => Math.max(1, Math.ceil(1000 / tickPeriod / 60));
const viewFrame = () => frameIndex % viewEvery() === 0;
function drawPreview(c, z) {
  const p = preview.canvas;
  if (!p.isConnected) { preview = null; return; }
  if (!viewFrame()) return;
  // cleared first: where the layer is see-through (a painting wiped, a fixture without a colour) the last picture
  // would stay under it
  const g = p.getContext('2d');
  g.clearRect(0, 0, p.width, p.height);
  g.drawImage(c, 0, c.height - z.h, z.w, z.h, 0, 0, p.width, p.height);
}
// A zone's picture now, w × hh, in a 2D canvas (a scene's picture). A zone the output doesn't draw (hidden under
// another, or at level 0) is drawn first, its layers as they are.
function zonePicture(z, w, hh, fresh) {
  if (!mixer.ok || mixer.lost()) return null;
  const i = project.zones.indexOf(z);
  // (drawn now: a zone the output leaves out, or other layers than it shows, as a scene's own; the next frame draws it again)
  if (fresh || (i >= 0 && hiddenZone(i))) { renderLook(z.layers, 0, z); mixer.zone(z, null, 1); }
  return mixer.grab(z, w, hh);
}
function renderContent() {
  if (!mixer.ok) { for (const f of project.fixtures) f._col.fill(0); return; }
  if (mixer.lost() || (gl && gl.isContextLost())) return; // GPU reset: hold the last colours until the browser restores it
  const s = project.settings, sel = selZone(), pv = !!preview && preview.canvas.isConnected && !document.hidden;
  mixer.resize(glCanvas.width, glCanvas.height, s.compW, s.compH);
  mixer.clear();
  // The crossfader's zones: the lower one is laid on whole where the upper one covers it, so the upper one's level
  // (x) alone mixes the two there, and the light stays even across the fade (not darker in the middle)
  const xf = xfZones(), zs = project.zones, lo = xf && (zs.indexOf(xf[0]) < zs.indexOf(xf[1]) ? xf[0] : xf[1]), up = xf && (lo === xf[0] ? xf[1] : xf[0]);
  zs.forEach((z, i) => {
    let t = 1;
    if (z._fade) { t = (clockT - z._fade.start) / z._fade.dur; if (t >= 1) { z._fade = null; syncMedia(); } }
    const show = !hiddenZone(i);
    // Hidden zones are not drawn. The selected one still is while its layer preview is on screen, and while it
    // fades, so a fade interrupted by another scene continues from its current picture; the crossfader's two are
    // always, for their previews and so the one faded out is ready.
    if (!show && !(z === sel && (pv || z._fade)) && !(xf && xf.includes(z))) return;
    const f = z._fade;
    renderLook(z.layers, 0, z);
    if (f && f.from) renderLook(f.from, 1, z);
    mixer.zone(z, f ? (f.from ? 1 : 'frozen') : null, t);
    if (!show) return;
    mixer.composite(z, zoneLevel(z));
    if (z === lo && zoneLevel(up) > 0) {
      const x0 = Math.max(z.x, up.x), y0 = Math.max(z.y, up.y), x1 = Math.min(z.x + z.w, up.x + up.w), y1 = Math.min(z.y + z.h, up.y + up.h);
      if (x1 > x0 && y1 > y0) mixer.composite(z, 1, { x: x0, y: y0, w: x1 - x0, h: y1 - y0 });
    }
  });
  sampleMix();
}

/* ---------- sampling, highlight and test patterns ---------- */
// Read the mixed frame at every fixture pixel and store the pixel's colour in f._col.
// There are two ways, with the same result: draw each pixel as a point into a small target and read that
// back (little data to transfer), or read back the whole area the fixtures cover. Which is faster depends
// on the GPU (software rendering draws points slowly), so they are timed against each other after the
// layout changes, at most every few seconds.
const samplePick = { gpu: true, version: -1, at: -1e9 };
function sampleMix() {
  const bb = fixtureBB;
  if (!bb) { for (const f of project.fixtures) f._col.fill(0); return; }
  if (mixer.sampling() && samplePick.version !== geomVersion && performance.now() - samplePick.at > 3000) pickSampling(bb);
  if (!(samplePick.gpu && sampleGpu(bb))) sampleArea(bb);
}
function sampleGpu(bb) {
  const got = mixer.sample(bb, project.fixtures, geomVersion);
  if (!got) return false;
  let k = 0;
  for (const f of project.fixtures) {
    const out = f._col, n = f._n;
    for (let i = 0, j = 0; i < n; i++, j += 3, k += 4) { out[j] = got[k]; out[j + 1] = got[k + 1]; out[j + 2] = got[k + 2]; }
  }
  return true;
}
function sampleArea(bb) {
  const H = project.settings.compH;
  const rw = bb.x1 - bb.x0 + 1, rh = bb.y1 - bb.y0 + 1;
  if (readBuf.length < rw * rh * 4) readBuf = new Uint8Array(rw * rh * 4);
  mixer.read(bb.x0, H - 1 - bb.y1, rw, rh, readBuf);
  for (const f of project.fixtures) {
    const out = f._col, P = f._pts, n = f._n;
    for (let i = 0; i < n; i++) {
      const x = Math.floor(P[2 * i]), y = Math.floor(P[2 * i + 1]);
      const j = 3 * i;
      if (x < bb.x0 || x > bb.x1 || y < bb.y0 || y > bb.y1) { out[j] = out[j + 1] = out[j + 2] = 0; continue; }
      const k = ((bb.y1 - y) * rw + (x - bb.x0)) * 4;
      out[j] = readBuf[k]; out[j + 1] = readBuf[k + 1]; out[j + 2] = readBuf[k + 2];
    }
  }
}
function pickSampling(bb) {
  samplePick.version = geomVersion; samplePick.at = performance.now();
  if (!sampleGpu(bb)) { samplePick.gpu = false; return; } // lays out the points; not timed
  const time = fn => { mixer.read(0, 0, 1, 1, readBuf); const t = performance.now(); fn(bb); return performance.now() - t; }; // after the frame's own work
  const gpu = Math.min(time(sampleGpu), time(sampleGpu)), area = Math.min(time(sampleArea), time(sampleArea));
  samplePick.gpu = gpu < area;
}
// Highlight: what the LEDs show instead of the content while it is on. Trace, Flood and Color check light the
// selected fixtures, or all of them when none is selected.
const HL_MODES = [
  ['trace', 'Trace', 'wiring: first red, last blue, a green runner'],
  ['flood', 'Flood', 'full white'],
  ['color', 'Color check', 'red, green, blue, white in turn'],
  ['spot', 'Spotlight', 'selected yellow, the rest blue'],
  ['pixel', 'Pixel finder', 'click a pixel on the stage'],
];
function testPattern(mode) {
  if (mode === 'white' || mode === 'black') { for (const f of project.fixtures) f._col.fill(mode === 'white' ? 255 : 0); return; }   // used by the tests
  if (mode === 'identify') mode = 'trace';   // its name before Highlight
  const all = !ui.sel.size, phase = Math.floor(clockT) % 4;
  const rgbw = [[255, 0, 0], [0, 255, 0], [0, 0, 255], [255, 255, 255]][phase];
  const pick = ui.pickPx && fxById(ui.pickPx.fid) ? ui.pickPx : null;
  for (const f of project.fixtures) {
    const c = f._col, n = f._n;
    if (mode === 'spot') { const k = ui.sel.has(f.id) ? [255, 190, 0] : [0, 40, 255]; for (let i = 0; i < n; i++) c.set(k, 3 * i); continue; }
    if (mode === 'pixel') { c.fill(0); if (pick && pick.fid === f.id && pick.i < n) c.set([255, 255, 255], 3 * pick.i); continue; }
    if (!all && !ui.sel.has(f.id)) { c.fill(0); continue; }
    if (mode === 'flood') { c.fill(255); continue; }
    if (mode === 'color') { for (let i = 0; i < n; i++) c.set(rgbw, 3 * i); continue; }
    // trace: dim white, first pixel red, last pixel blue, a green runner shows the wiring direction
    c.fill(40);
    const run = Math.floor(clockT * 12) % n;
    c.set([0, 255, 0], 3 * run);
    c.set([0, 0, 255], 3 * (n - 1));
    c.set([255, 0, 0], 0);
  }
}
function setHighlight(on, mode = ui.hlMode) {
  ui.hlMode = mode;
  ui.outputMode = on ? mode : 'content';
  if (!on || mode !== 'pixel') ui.pickPx = null;
  updateHighlightUI(); savePrefs();
  if (ui.rightTab === 'inspector') renderRight();
  if (on && mode === 'pixel') toast('Pixel finder: click a pixel on the stage to light just that one. ← → step to the next pixel.');
}
const toggleHighlight = () => setHighlight(ui.outputMode === 'content');
