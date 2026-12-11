'use strict';
// Sunlit Interstellar Ivory-Marble Palette, Travertine Promenade, Turquoise Canal & Colony Dome Architecture
const LU = {
  uTime: { value: 0 },
  uSunDir: { value: new THREE.Vector3(-0.38, 0.56, -0.74).normalize() },
  uFogA: { value: new THREE.Vector4(0.55, 0.81, 0.97, 0.0021) },
  uFogB: { value: new THREE.Vector4(1.00, 0.94, 0.82, 0.018) },
  uRes: { value: new THREE.Vector2(1920, 1080) },
};

(() => {
  const C = THREE.ShaderChunk;
  C.fog_pars_vertex = `#ifdef USE_FOG\nvarying vec3 vWP;\n#endif`;
  C.fog_vertex = `#ifdef USE_FOG\n vWP = (modelMatrix * vec4(transformed, 1.0)).xyz;\n#endif`;
  C.fog_pars_fragment = /* glsl */`#ifdef USE_FOG
    varying vec3 vWP; uniform vec4 uFogA, uFogB; uniform vec3 uSunDir;
    vec4 trFog(vec3 wp){
      vec3 fv = wp - cameraPosition; float fd = length(fv); vec3 fr = fv / max(fd, 1e-4);
      float hf = uFogB.w, fy = fr.y * hf * fd;
      float fi = uFogA.w * exp(-max(cameraPosition.y, -1.0) * hf) * fd * (abs(fy) > 1e-3 ? (1.0 - exp(-fy)) / fy : 1.0);
      float sd = max(dot(fr, uSunDir), 0.0);
      return vec4(mix(uFogA.rgb, uFogB.rgb, pow(sd, 2.5) * 0.72), 1.0 - exp(-fi));
    }
  #endif`;
  C.fog_fragment = `#ifdef USE_FOG\n { vec4 trf = trFog(vWP); gl_FragColor.rgb = mix(gl_FragColor.rgb, trf.rgb, trf.a); }\n#endif`;
})();

const PixTex = (() => {
  const mkNearest = (cv, rx = 1, ry = 1) => {
    const t = new THREE.CanvasTexture(cv);
    if (rx > 1 || ry > 1) { t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(rx, ry); }
    t.magFilter = t.minFilter = THREE.NearestFilter; t.generateMipmaps = false;
    t.colorSpace = THREE.SRGBColorSpace;
    return t;
  };

  // Sunlit Warm Ivory-Limestone Travertine Flagstones + Subtle Geometric Colony Inlay Borders
  function plazaStone(accentHex = '#06d6a0', rep = 14) {
    const cv = document.createElement('canvas'); cv.width = 64; cv.height = 64;
    const g = cv.getContext('2d');
    g.fillStyle = '#9e907a'; g.fillRect(0, 0, 64, 64);
    const R = rng(31);
    const stones = ['#f2ece0', '#e9e0cf', '#dfd4c0', '#f6f1e7'];
    for (let row = 0; row < 8; row++) {
      const y = row * 8, off = (row % 2) * 8;
      for (let x = -8; x < 64; x += 16) {
        const sx = (x + off + 64) % 64;
        g.fillStyle = stones[Math.floor(R() * stones.length)];
        g.fillRect(sx + 1, y + 1, 14, 6);
        g.fillStyle = '#fbf8f2'; g.fillRect(sx + 1, y + 1, 14, 1);
        g.fillStyle = '#b5a58d'; g.fillRect(sx + 1, y + 6, 14, 1);
      }
    }
    // Subtle geometric inlaid colony-color & brushed-gold border pattern
    g.fillStyle = accentHex; g.globalAlpha = 0.65;
    g.fillRect(0, 0, 64, 2); g.fillRect(0, 0, 2, 64);
    g.fillStyle = '#d6b25e'; g.globalAlpha = 0.42;
    g.fillRect(2, 2, 60, 1); g.fillRect(2, 2, 1, 60);
    g.globalAlpha = 1.0;
    return mkNearest(cv, rep, rep);
  }

  // Sunlit Interstellar Ivory-Marble Facades: Limestone Pilasters, Arched Sapphire Glass & Colony Accents
  const FACADE_THEMES = [
    { wall: '#eee6d6', pil: '#faf6ed', trim: '#d5c8b2', sill: '#8f8068', glass: '#3f86bf', hiGlass: '#bfeaff', warmGlass: '#fff3cc' }, // Sunlit Marble & Sapphire
    { wall: '#e7decb', pil: '#f7f2e8', trim: '#cfc1aa', sill: '#85765e', glass: '#2c6fa3', hiGlass: '#a8e3ff', warmGlass: '#ffeeb8' }, // Travertine Colonade
    { wall: '#f2ece0', pil: '#ffffff', trim: '#d8ccb8', sill: '#8c7e66', glass: '#367cb5', hiGlass: '#c8f0ff', warmGlass: '#fff6d8' }, // High Ivory Citadel
    { wall: '#e4dac6', pil: '#f5efe2', trim: '#c9bba3', sill: '#7d7058', glass: '#297a94', hiGlass: '#b0f3f7', warmGlass: '#ffefc2' }, // Coastal Limestone
  ];
  function building(accentHex, warmRatio = 0.45, seed = 7) {
    const R = rng(seed);
    const ft = FACADE_THEMES[seed % FACADE_THEMES.length];
    const col = document.createElement('canvas'); col.width = 48; col.height = 112;
    const emi = document.createElement('canvas'); emi.width = 48; emi.height = 112;
    const gc = col.getContext('2d'), ge = emi.getContext('2d');
    gc.fillStyle = ft.wall; gc.fillRect(0, 0, 48, 112);
    ge.fillStyle = '#000000'; ge.fillRect(0, 0, 48, 112);

    // Stepped vertical Interstellar marble pilasters + horizontal stone cornices
    for (const px of [1, 22, 43]) {
      gc.fillStyle = ft.pil; gc.fillRect(px, 0, 4, 112);
      gc.fillStyle = ft.sill; gc.fillRect(px + 3, 0, 1, 112);
    }
    for (let y = 0; y < 112; y += 16) {
      gc.fillStyle = ft.pil; gc.fillRect(0, y, 48, 2);
      gc.fillStyle = ft.sill; gc.fillRect(0, y + 2, 48, 1);
    }
    // Clean colony frieze & vertical corner accent inlays
    gc.fillStyle = accentHex; gc.fillRect(0, 0, 48, 4); gc.fillRect(0, 18, 48, 2); gc.fillRect(0, 92, 48, 3);
    ge.fillStyle = accentHex; ge.fillRect(0, 1, 48, 2); ge.fillRect(2, 4, 1, 104); ge.fillRect(45, 4, 1, 104);

    // Ground-floor sunlit arcade / arched portico
    gc.fillStyle = ft.pil; gc.fillRect(0, 95, 48, 17);
    for (const ax of [7, 27]) {
      gc.fillStyle = ft.glass; gc.fillRect(ax, 98, 14, 12);
      gc.fillStyle = ft.warmGlass; gc.fillRect(ax + 2, 100, 10, 9);
      gc.fillStyle = ft.pil; gc.fillRect(ax, 98, 2, 2); gc.fillRect(ax + 12, 98, 2, 2);
      ge.fillStyle = '#ffe59c'; ge.fillRect(ax + 2, 100, 10, 9);
    }

    // Arched sapphire glass bays with sunlit marble headers
    for (let y = 7; y < 88; y += 10) {
      for (const x of [7, 14, 28, 35]) {
        const lit = R() < 0.70;
        const pane = !lit ? ft.glass : (R() < warmRatio ? ft.warmGlass : ft.hiGlass);
        gc.fillStyle = ft.pil; gc.fillRect(x, y, 5, 1);
        gc.fillStyle = pane; gc.fillRect(x, y + 1, 5, 6);
        gc.fillStyle = ft.glass; gc.fillRect(x, y + 1, 1, 1); gc.fillRect(x + 4, y + 1, 1, 1);
        gc.fillStyle = ft.sill; gc.fillRect(x, y + 7, 5, 1);
        if (lit) { ge.fillStyle = pane; ge.fillRect(x + 1, y + 2, 3, 4); }
      }
    }
    return { map: mkNearest(col), emissiveMap: mkNearest(emi) };
  }

  function roof(accentHex) {
    const cv = document.createElement('canvas'); cv.width = 16; cv.height = 16;
    const g = cv.getContext('2d');
    g.fillStyle = '#ebe3d3'; g.fillRect(0, 0, 16, 16);
    g.strokeStyle = accentHex; g.lineWidth = 2; g.strokeRect(1, 1, 14, 14);
    g.fillStyle = '#faf6ee'; g.fillRect(3, 3, 10, 10);
    g.fillStyle = '#d4c8b2'; g.fillRect(5, 5, 6, 6);
    return mkNearest(cv);
  }

  // Glowing Tactical Holo-Chart Surface for NW Colony Summit Table (replaces blank flat brown disk!)
  function holoTableChart() {
    const cv = document.createElement('canvas'); cv.width = 256; cv.height = 256;
    const g = cv.getContext('2d');
    const gr = g.createRadialGradient(128, 128, 12, 128, 128, 126);
    gr.addColorStop(0, '#0f4c6c'); gr.addColorStop(0.65, '#133154'); gr.addColorStop(1, '#1a2744');
    g.fillStyle = gr; g.fillRect(0, 0, 256, 256);
    // Concentric tactical radar rings & gold compass crosshairs
    g.strokeStyle = 'rgba(56, 224, 212, 0.55)'; g.lineWidth = 2;
    for (const r of [34, 66, 98, 118]) { g.beginPath(); g.arc(128, 128, r, 0, TAU); g.stroke(); }
    g.strokeStyle = 'rgba(255, 198, 72, 0.50)'; g.lineWidth = 2;
    g.beginPath(); g.moveTo(12, 128); g.lineTo(244, 128); g.moveTo(128, 12); g.lineTo(128, 244); g.stroke();
    // 4-Colony tactical quadrant pips & canal band
    g.fillStyle = 'rgba(28, 196, 214, 0.35)'; g.fillRect(16, 118, 224, 20);
    const nodes = [[76, 178, '#ff4757'], [76, 78, '#ffb81c'], [180, 178, '#2b9eff'], [180, 78, '#06d6a0']];
    for (const [nx, ny, col] of nodes) {
      g.fillStyle = col; g.beginPath(); g.arc(nx, ny, 12, 0, TAU); g.fill();
      g.strokeStyle = '#fff5cc'; g.lineWidth = 2.5; g.stroke();
    }
    g.fillStyle = '#8ef9f3'; g.beginPath(); g.arc(128, 128, 16, 0, TAU); g.fill();
    g.strokeStyle = '#ffd166'; g.lineWidth = 3; g.stroke();
    return mkNearest(cv);
  }

  function neonSign(text, bgHex, fgHex) {
    const cv = document.createElement('canvas'); cv.width = 256; cv.height = 64;
    const g = cv.getContext('2d');
    g.fillStyle = bgHex; g.fillRect(0, 0, 256, 64);
    g.strokeStyle = fgHex; g.lineWidth = 4; g.strokeRect(4, 4, 248, 56);
    g.fillStyle = fgHex; g.font = 'bold 24px monospace'; g.textAlign = 'center'; g.textBaseline = 'middle';
    g.fillText(text, 128, 33);
    return mkNearest(cv);
  }

  // Animated Vector/Pixel AI Sponsor Logo Painter (animated GIF-like emblem at phase 0..TAU)
  function drawAiLogo(g, key, cx, cy, r, phase = 0) {
    g.save();
    g.translate(cx, cy);
    const colMap = {
      grok:   { rim: '#ff4757', fill: '#fff1f3', ink: '#d62839', acc: '#ffb81c' },
      corp:   { rim: '#f59f00', fill: '#fff9eb', ink: '#0ca678', acc: '#102542' },
      gemini: { rim: '#1c7ed6', fill: '#eef7ff', ink: '#1971c2', acc: '#00c2cb' },
      claude: { rim: '#0ca678', fill: '#edfcf7', ink: '#e76f51', acc: '#f4a261' },
      mira:   { rim: '#ff4d8d', fill: '#fff0f6', ink: '#ff4d8d', acc: '#06d6a0' },
      flora:  { rim: '#20c997', fill: '#ecfdf5', ink: '#12b886', acc: '#ff4d8d' },
    };
    const p = colMap[key] || colMap.claude;
    const pulse = 1 + 0.06 * Math.sin(phase * 2);
    g.scale(pulse, pulse);

    // Bright circular medallion with crisp rim
    g.beginPath(); g.arc(0, 0, r, 0, TAU);
    g.fillStyle = p.fill; g.fill();
    g.lineWidth = Math.max(3, r * 0.14); g.strokeStyle = p.rim; g.stroke();

    if (key === 'corp') {
      // Iconic 6-petal rotating OpenAI hexagonal knot!
      g.rotate(phase);
      g.strokeStyle = p.ink; g.lineWidth = Math.max(2.2, r * 0.12);
      for (let i = 0; i < 6; i++) {
        g.save();
        g.rotate((i / 6) * TAU);
        g.beginPath();
        g.roundRect ? g.roundRect(-r * 0.22, -r * 0.62, r * 0.44, r * 0.72, r * 0.20) : g.strokeRect(-r * 0.20, -r * 0.58, r * 0.40, r * 0.65);
        g.stroke();
        g.restore();
      }
      g.beginPath(); g.arc(0, 0, r * 0.16, 0, TAU); g.fillStyle = p.rim; g.fill();
    } else if (key === 'gemini') {
      // Iconic 4-pointed curved Gemini star + orbiting sparkle!
      g.save();
      const sp = 1 + 0.12 * Math.sin(phase * 2);
      g.scale(sp, sp);
      g.fillStyle = p.ink;
      g.beginPath();
      const s = r * 0.70, k = r * 0.16;
      g.moveTo(0, -s); g.quadraticCurveTo(k, -k, s, 0);
      g.quadraticCurveTo(k, k, 0, s);
      g.quadraticCurveTo(-k, k, -s, 0);
      g.quadraticCurveTo(-k, -k, 0, -s);
      g.fill();
      g.restore();
      // Orbiting mini sparkle
      const mx = Math.cos(phase) * r * 0.58, my = Math.sin(phase) * r * 0.58, ms = r * 0.24;
      g.fillStyle = '#ffbe0b';
      g.beginPath(); g.moveTo(mx, my - ms); g.lineTo(mx + ms * 0.35, my); g.lineTo(mx, my + ms); g.lineTo(mx - ms * 0.35, my); g.closePath(); g.fill();
    } else if (key === 'claude') {
      // Iconic 10-ray Anthropic warm sunburst rotating cleanly!
      g.rotate(phase * 0.8);
      for (let i = 0; i < 10; i++) {
        g.save(); g.rotate((i / 10) * TAU);
        g.fillStyle = i % 2 === 0 ? p.ink : p.acc;
        g.fillRect(-r * 0.08, -r * 0.68, r * 0.16, r * 0.46);
        g.restore();
      }
      g.beginPath(); g.arc(0, 0, r * 0.18, 0, TAU); g.fillStyle = '#fff5e6'; g.fill();
    } else {
      // Grok / xAI bold dynamic slash-ring + orbiting comet glint
      g.strokeStyle = p.ink; g.lineWidth = Math.max(3, r * 0.16);
      g.beginPath(); g.arc(0, 0, r * 0.58, phase + 0.4, phase + TAU - 0.5); g.stroke();
      g.save(); g.rotate(0.45 + 0.12 * Math.sin(phase * 2));
      g.fillStyle = p.ink; g.fillRect(-r * 0.11, -r * 0.66, r * 0.22, r * 1.32);
      g.fillStyle = p.acc; g.fillRect(-r * 0.45, -r * 0.10, r * 0.90, r * 0.18);
      g.restore();
    }
    g.restore();
  }

  // Pre-bake 24-frame Animated GIF Sprite Sheet for hovering 3D Sponsor Totems!
  function makeLogoAtlas(key) {
    const frames = 24, sz = 96;
    const cv = document.createElement('canvas'); cv.width = frames * sz; cv.height = sz;
    const g = cv.getContext('2d');
    for (let i = 0; i < frames; i++) {
      const ph = (i / frames) * TAU;
      drawAiLogo(g, key, i * sz + 48, 48, 38, ph);
      // Sparkling perimeter dots like animated marquee GIF!
      for (let s = 0; s < 4; s++) {
        const a = ph + (s / 4) * TAU;
        g.fillStyle = s % 2 === 0 ? '#ffd84a' : '#ffffff';
        g.fillRect(i * sz + 48 + Math.cos(a) * 44 - 2, 48 + Math.sin(a) * 44 - 2, 4, 4);
      }
    }
    const tex = mkNearest(cv);
    const geos = [];
    for (let i = 0; i < frames; i++) {
      const geo = new THREE.PlaneGeometry(1, 1);
      const uv = geo.attributes.uv, u0 = i / frames, u1 = (i + 1) / frames;
      for (let k = 0; k < uv.count; k++) uv.setX(k, uv.getX(k) > 0.5 ? u1 : u0);
      geos.push(geo);
    }
    return { tex, geos, frames };
  }

  const CARD_THEMES = {
    grok:   { top: '#d62839', bot: '#ff6b4a', rim: '#ffe066', pill: '#9b1126', sub: '#fff3bf' },
    corp:   { top: '#e67700', bot: '#ffb81c', rim: '#1e3a8a', pill: '#b45309', sub: '#102242' },
    gemini: { top: '#1d4ed8', bot: '#0ea5e9', rim: '#ffe066', pill: '#1e3a8a', sub: '#e0f2fe' },
    claude: { top: '#047857', bot: '#06d6a0', rim: '#ffd166', pill: '#065f46', sub: '#ecfdf5' },
  };
  function _paintGradCard(g, w, h, topCol, botCol, rimCol, rad = 10) {
    const gr = g.createLinearGradient(0, 0, w, h);
    gr.addColorStop(0, topCol); gr.addColorStop(1, botCol);
    g.fillStyle = gr; g.fillRect(2, 2, w - 4, h - 4);
    g.fillStyle = 'rgba(255,255,255,0.14)'; g.fillRect(6, 6, w - 12, Math.max(8, (h - 12) * 0.28));
    g.strokeStyle = rimCol; g.lineWidth = rad > 6 ? 7 : 4; g.strokeRect(3, 3, w - 6, h - 6);
  }

  function sponsorArch(cfg) {
    const cv = document.createElement('canvas'); cv.width = 512; cv.height = 136;
    const g = cv.getContext('2d');
    const th = CARD_THEMES[cfg.key] || CARD_THEMES.claude;
    _paintGradCard(g, 512, 136, th.top, th.bot, th.rim, 10);
    g.fillStyle = th.pill; g.fillRect(6, 6, 500, 34);
    g.fillStyle = '#ffe066'; g.font = 'bold 19px monospace'; g.textAlign = 'center'; g.textBaseline = 'middle';
    g.fillText(`SPONSOR: ${cfg.sponsor}`, 256, 23);
    drawAiLogo(g, cfg.key, 66, 86, 36, 0.35);
    g.textAlign = 'left'; g.fillStyle = cfg.key === 'corp' ? '#0f172a' : '#ffffff'; g.font = 'bold 38px monospace';
    g.fillText(cfg.ai, 118, 72);
    g.fillStyle = cfg.key === 'corp' ? '#7c2d12' : th.sub; g.font = 'bold 19px monospace';
    g.fillText(cfg.cat, 118, 108);
    return mkNearest(cv);
  }

  function createColonyBoard(cfg) {
    const cv = document.createElement('canvas'); cv.width = 460; cv.height = 200;
    const g = cv.getContext('2d');
    const tex = mkNearest(cv);
    const th = CARD_THEMES[cfg.key] || CARD_THEMES.claude;
    const isCorp = cfg.key === 'corp';
    let lastSig = '';
    function draw(st = {}) {
      const lStep = Math.floor((st.t || 0) * 12) % 24;
      const sig = `${st.day || ''}|${st.alive ?? ''}|${st.crimes ?? ''}|${st.status || ''}|${lStep}`;
      if (sig === lastSig) return;
      lastSig = sig;
      _paintGradCard(g, 460, 200, th.top, th.bot, th.rim, 10);
      g.fillStyle = th.pill; g.fillRect(8, 8, 444, 48);
      g.fillStyle = '#ffe066'; g.font = 'bold 22px monospace'; g.textAlign = 'center'; g.textBaseline = 'middle';
      g.fillText(`${cfg.ai} (${cfg.sponsor})`, 230, 32);

      drawAiLogo(g, cfg.key, 64, 124, 38, (lStep / 24) * TAU);

      g.textAlign = 'left'; g.fillStyle = isCorp ? '#0f172a' : '#ffffff'; g.font = 'bold 26px monospace';
      g.fillText(`ALIVE ${st.alive ?? '--'} | CR ${st.crimes ?? 0}`, 120, 106);

      g.fillStyle = isCorp ? '#1e3a8a' : '#fef08a'; g.font = 'bold 20px monospace';
      g.fillText(`${st.status || 'ACTIVE'} · ${st.day || 'DAY 01'}`, 120, 158);
      tex.needsUpdate = true;
    }
    draw();
    return { tex, draw };
  }

  function nameTag(name, _role, fgHex = '#0ca678') {
    const cv = document.createElement('canvas'); cv.width = 272; cv.height = 46;
    const g = cv.getContext('2d');
    const bg = fgHex === '#ffb81c' ? ['#d97706', '#f59e0b', '#0f172a'] : fgHex === '#ff4757' ? ['#be123c', '#f43f5e', '#ffffff'] : fgHex === '#2b9eff' ? ['#1d4ed8', '#0284c7', '#ffffff'] : ['#047857', '#10b981', '#ffffff'];
    _paintGradCard(g, 272, 46, bg[0], bg[1], '#ffe066', 4);
    g.fillStyle = '#ffe066'; g.fillRect(4, 4, 12, 38);
    g.fillStyle = bg[2]; g.font = 'bold 21px monospace'; g.textAlign = 'center'; g.textBaseline = 'middle';
    g.fillText(name, 144, 24);
    return mkNearest(cv);
  }

  function bunting(c1 = '#ff4757', c2 = '#ffbe0b', c3 = '#06d6a0') {
    const cv = document.createElement('canvas'); cv.width = 256; cv.height = 48;
    const g = cv.getContext('2d');
    g.clearRect(0, 0, 256, 48);
    g.fillStyle = '#fff4cc'; g.fillRect(0, 4, 256, 3);
    const cols = [c1, c2, c3];
    for (let i = 0; i < 8; i++) {
      const x = i * 32 + 4;
      g.fillStyle = cols[i % 3];
      g.beginPath(); g.moveTo(x, 7); g.lineTo(x + 24, 7); g.lineTo(x + 12, 42); g.closePath(); g.fill();
      g.fillStyle = '#ffffff'; g.fillRect(x + 10, 2, 4, 4);
    }
    return mkNearest(cv, 2, 1);
  }

  function bubble(text, borderHex = '#f59f00') {
    const cv = document.createElement('canvas'); cv.width = 252; cv.height = 58;
    const g = cv.getContext('2d');
    g.clearRect(0, 0, 252, 58);
    const bg = borderHex === '#ff4757' || borderHex === '#ff4d8d' ? ['#be123c', '#f43f5e'] : borderHex === '#2b9eff' ? ['#1d4ed8', '#0ea5e9'] : borderHex === '#06d6a0' || borderHex === '#20c997' ? ['#047857', '#10b981'] : ['#d97706', '#f59e0b'];
    const gr = g.createLinearGradient(0, 4, 252, 44);
    gr.addColorStop(0, bg[0]); gr.addColorStop(1, bg[1]);
    g.fillStyle = gr; g.fillRect(4, 4, 244, 40);
    g.strokeStyle = '#ffe066'; g.lineWidth = 4; g.strokeRect(4, 4, 244, 40);
    g.fillStyle = '#ffe066'; g.fillRect(118, 44, 16, 10);
    g.fillStyle = '#ffffff'; g.font = 'bold 17px monospace'; g.textAlign = 'center'; g.textBaseline = 'middle';
    g.fillText(text, 126, 25);
    return mkNearest(cv);
  }

  function shadowBlob() {
    const cv = document.createElement('canvas'); cv.width = 16; cv.height = 16;
    const g = cv.getContext('2d');
    g.fillStyle = 'rgba(0,0,0,0.45)';
    g.fillRect(3, 5, 10, 6); g.fillRect(5, 4, 6, 8);
    return mkNearest(cv);
  }

  return { plazaStone, building, roof, holoTableChart, neonSign, drawAiLogo, makeLogoAtlas, sponsorArch, createColonyBoard, nameTag, bunting, bubble, shadowBlob };
})();
