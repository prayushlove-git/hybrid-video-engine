'use strict';
// Lean HDR HalfFloat -> Half-Res Bloom -> High-Contrast Rich AgX Film Grade + Optional CRT End
const Post = (() => {
  let R, W = 0, H = 0, rt, rtBl, rtBl2;
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(new Float32Array([-1, -1, 0, 3, -1, 0, -1, 3, 0]), 3));
  const quad = new THREE.Mesh(g, null); quad.frustumCulled = false;
  const qs = new THREE.Scene(); qs.add(quad); const qc = new THREE.Camera();
  const VS = 'varying vec2 vUv;void main(){vUv=position.xy*.5+.5;gl_Position=vec4(position.xy,0.,1.);}';
  const mk = (fs, u) => new THREE.ShaderMaterial({ vertexShader: VS, fragmentShader: fs, uniforms: u, depthTest: false, depthWrite: false, fog: false, toneMapped: false });

  const fin = {
    tC: { value: null }, tB: { value: null }, uRes: LU.uRes, uTime: LU.uTime,
    uBloom: { value: 0.50 }, uCrt: { value: 0.0 }, uOutline: { value: 0.26 },
  };

  const mDown = mk(/* glsl */`uniform sampler2D tC; uniform vec2 uT; varying vec2 vUv;
    void main(){ vec3 s=texture2D(tC,vUv).rgb*.4 + (texture2D(tC,vUv+uT).rgb+texture2D(tC,vUv-uT).rgb+texture2D(tC,vUv+vec2(uT.x,-uT.y)).rgb+texture2D(tC,vUv+vec2(-uT.x,uT.y)).rgb)*.15;
    gl_FragColor=vec4(max(s-0.62,0.0),1.0); }`, { tC: { value: null }, uT: { value: new THREE.Vector2() } });

  const mBlur = mk(/* glsl */`uniform sampler2D tC; uniform vec2 uDir; varying vec2 vUv;
    void main(){ vec3 s=texture2D(tC,vUv).rgb*.28;
      for(int i=1;i<=3;i++){ float w=exp(-float(i*i)*.25)*.18; s+=(texture2D(tC,vUv+uDir*float(i)).rgb+texture2D(tC,vUv-uDir*float(i)).rgb)*w; }
      gl_FragColor=vec4(s,1.0); }`, { tC: { value: null }, uDir: { value: new THREE.Vector2() } });

  const mFin = mk(/* glsl */`
    uniform sampler2D tC, tB; uniform float uBloom, uCrt, uTime, uOutline; uniform vec2 uRes; varying vec2 vUv;
    // Rich sunlit filmic curve + crisp micro-contrast + diagonal sunbeam light-bloom
    vec3 filmGrade(vec3 v){
      v = clamp(v * 1.12, 0.0, 16.0);
      vec3 x = v / (v + 0.72);
      vec3 c = pow(x, vec3(1.0 / 2.08));
      c = mix(c, c * c * (3.0 - 2.0 * c), 0.24);
      float l = dot(c, vec3(0.2126, 0.7152, 0.0722));
      return clamp(mix(vec3(l), c, 1.18), 0.0, 1.0);
    }
    void main(){
      vec2 uv = vUv;
      if (uCrt > 0.001) {
        // Full-frame radial luminous portal dissolve (zero dark letterbox dead bars!)
        float zoom = 1.0 - uCrt * 0.22;
        uv = 0.5 + (uv - 0.5) * zoom;
      }
      vec3 hdr = texture2D(tC, uv).rgb + texture2D(tB, uv).rgb * uBloom;
      // Diagonal warm sunlit shaft bloom from upper-left sun direction
      vec2 sunO = vec2(-0.08, 1.08);
      vec2 dv = uv - sunO;
      float beamDist = length(dv);
      float diagProj = dot(normalize(dv), normalize(vec2(0.74, -0.67)));
      float rays = 0.55 + 0.45 * sin(atan(dv.y, dv.x) * 14.0 + uTime * 0.35);
      float sunBeam = pow(max(diagProj, 0.0), 3.0) * exp(-beamDist * 1.35) * (0.65 + 0.35 * rays);
      hdr += vec3(1.0, 0.88, 0.62) * sunBeam * 0.06;

      // Crisp 1-pass luminance edge-ink outline (clean around bright sky & text)
      vec2 px = 1.0 / max(uRes, vec2(1.0));
      float lC = dot(texture2D(tC, uv).rgb, vec3(0.2126, 0.7152, 0.0722));
      float lR = dot(texture2D(tC, uv + vec2(px.x, 0.0)).rgb, vec3(0.2126, 0.7152, 0.0722));
      float lU = dot(texture2D(tC, uv + vec2(0.0, px.y)).rgb, vec3(0.2126, 0.7152, 0.0722));
      float edge = abs(lC - lR) + abs(lC - lU);
      float inkMask = smoothstep(0.16, 0.52, edge) * (1.0 - smoothstep(0.72, 0.95, lC));
      vec3 film = filmGrade(hdr) * (1.0 - inkMask * uOutline);
      vec2 q = uv - 0.5;
      film *= 1.0 - 0.10 * dot(q, q);
      if (uCrt > 0.001) {
        float distC = length(q);
        float ring = exp(-distC * 4.2);
        float pulse = 0.5 + 0.5 * sin(distC * 28.0 - uTime * 8.0);
        vec3 portal = mix(vec3(0.06, 0.42, 0.78), vec3(0.78, 1.0, 0.92), clamp(ring * 1.15 + pulse * 0.18, 0.0, 1.0));
        film = mix(film, portal, smoothstep(0.0, 1.0, uCrt) * 0.36);
        film += vec3(0.22, 0.88, 0.82) * ring * smoothstep(0.0, 1.0, uCrt) * 0.26;
      }
      gl_FragColor = vec4(clamp(film, 0.0, 1.0), 1.0);
    }`, fin);

  const RT = (w, h, o) => new THREE.WebGLRenderTarget(Math.max(2, w | 0), Math.max(2, h | 0), Object.assign({ type: THREE.HalfFloatType, minFilter: THREE.LinearFilter, magFilter: THREE.LinearFilter }, o));
  function size(w, h) {
    if (w === W && h === H) return; W = w; H = h;
    [rt, rtBl, rtBl2].forEach(x => x && x.dispose());
    rt = RT(W, H, { depthBuffer: true });
    rtBl = RT(W >> 1, H >> 1); rtBl2 = RT(W >> 1, H >> 1);
    LU.uRes.value.set(W, H);
  }
  function init(renderer) { R = renderer; R.autoClear = false; R.toneMapping = THREE.NoToneMapping; }
  function pass(m, target) { quad.material = m; R.setRenderTarget(target); R.render(qs, qc); }
  function render(scene, cam) {
    R.setRenderTarget(rt); R.setClearColor(0x5fa8e6, 1); R.clear(); R.render(scene, cam);
    mDown.uniforms.tC.value = rt.texture; mDown.uniforms.uT.value.set(2 / W, 2 / H); pass(mDown, rtBl);
    mBlur.uniforms.tC.value = rtBl.texture; mBlur.uniforms.uDir.value.set(2.5 / W, 0); pass(mBlur, rtBl2);
    mBlur.uniforms.tC.value = rtBl2.texture; mBlur.uniforms.uDir.value.set(0, 2.5 / H); pass(mBlur, rtBl);
    fin.tC.value = rt.texture; fin.tB.value = rtBl.texture; pass(mFin, null);
  }
  return { init, size, render, fin };
})();
