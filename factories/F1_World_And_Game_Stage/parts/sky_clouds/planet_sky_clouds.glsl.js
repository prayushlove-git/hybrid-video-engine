// Factory 1 Shelf: Space-to-Ground Planetary Atmosphere & Fly-Through 3D Volumetric Cloud GLSL Module
// Pure WebGL2 / Three.js r187 (zero external npm dependencies; deterministic on uTime).

export const PLANET_SKY_CLOUDS_GLSL = /* glsl */ `
uniform float uTime;
uniform vec3 uSunDir;
uniform float uPlanetRadius;
uniform float uCloudBottomM;
uniform float uCloudTopM;
uniform float uCloudCoverage;

float f1Hash31(vec3 p) {
  p = fract(p * vec3(0.1031, 0.1030, 0.0973));
  p += dot(p, p.yxz + 33.33);
  return fract((p.x + p.y) * p.z);
}

float f1Noise3(vec3 x) {
  vec3 i = floor(x);
  vec3 f = fract(x);
  f = f * f * (3.0 - 2.0 * f);
  return mix(
    mix(mix(f1Hash31(i + vec3(0,0,0)), f1Hash31(i + vec3(1,0,0)), f.x),
        mix(f1Hash31(i + vec3(0,1,0)), f1Hash31(i + vec3(1,1,0)), f.x), f.y),
    mix(mix(f1Hash31(i + vec3(0,0,1)), f1Hash31(i + vec3(1,0,1)), f.x),
        mix(f1Hash31(i + vec3(0,1,1)), f1Hash31(i + vec3(1,1,1)), f.x), f.y),
    f.z
  );
}

float f1CloudFbm(vec3 p) {
  float v = 0.0;
  float a = 0.52;
  for (int i = 0; i < 4; i++) {
    v += a * f1Noise3(p);
    p = p * 2.03 + vec3(17.1, 31.7, 11.3);
    a *= 0.5;
  }
  return v;
}

float evalCloudDensity(vec3 worldPos) {
  float alt = length(worldPos) - uPlanetRadius;
  float h = clamp((alt - uCloudBottomM) / max(uCloudTopM - uCloudBottomM, 1.0), 0.0, 1.0);
  float heightProfile = smoothstep(0.0, 0.18, h) * smoothstep(1.0, 0.55, h);
  if (heightProfile <= 0.001) return 0.0;
  vec3 windOffset = vec3(uTime * 18.0, 0.0, uTime * 9.5);
  float base = f1CloudFbm((worldPos + windOffset) * 0.00042);
  float detail = f1Noise3((worldPos - windOffset * 0.6) * 0.0019);
  float d = base * 0.82 + detail * 0.18;
  return clamp((d - (1.0 - uCloudCoverage)) * 2.6, 0.0, 1.0) * heightProfile;
}

float evalCloudShadow(vec3 surfaceWorldPos, vec3 sunDir) {
  vec3 samplePos = surfaceWorldPos + sunDir * max(uCloudBottomM * 0.65, 400.0);
  float cov = f1CloudFbm((samplePos + vec3(uTime * 18.0, 0.0, uTime * 9.5)) * 0.00042);
  float sh = smoothstep(1.0 - uCloudCoverage, 1.0 - uCloudCoverage + 0.28, cov);
  return 1.0 - sh * 0.48;
}

vec3 evalPhysicalAtmosphere(vec3 rayDir, vec3 camPlanetPos, vec3 sunDir) {
  float altKm = max((length(camPlanetPos) - uPlanetRadius) * 0.001, 0.0);
  float spaceFactor = clamp(altKm / 42.0, 0.0, 1.0);
  vec3 upDir = normalize(camPlanetPos);
  float zenith = clamp(dot(rayDir, upDir), -0.35, 1.0);
  float sunMu = max(dot(rayDir, sunDir), 0.0);

  vec3 rayleighZenith = mix(vec3(0.11, 0.32, 0.74), vec3(0.01, 0.02, 0.06), spaceFactor);
  vec3 horizonGlow = mix(vec3(0.58, 0.79, 0.98), vec3(0.16, 0.46, 0.92), spaceFactor);
  float horizonBand = pow(1.0 - clamp(abs(zenith), 0.0, 1.0), 3.2);
  vec3 sky = mix(rayleighZenith, horizonGlow, horizonBand);

  // Henyey-Greenstein Mie forward solar scattering + crisp sun disc
  float g = 0.78;
  float mie = (1.0 - g * g) / (4.0 * 3.14159265 * pow(1.0 + g * g - 2.0 * g * sunMu, 1.5));
  sky += vec3(1.0, 0.91, 0.74) * min(mie * 0.045, 1.4);
  sky += vec3(1.4, 1.28, 1.05) * smoothstep(0.9994, 0.99985, sunMu);
  return sky;
}

vec4 evalVolumetricCloudRaymarch(vec3 rayOrigin, vec3 rayDir, float maxSceneDist, vec3 sunDir) {
  float stepLen = clamp((uCloudTopM - uCloudBottomM) / 14.0, 45.0, 220.0);
  float t = 60.0;
  vec3 accumCol = vec3(0.0);
  float transmittance = 1.0;

  for (int i = 0; i < 18; i++) {
    if (t > maxSceneDist || transmittance < 0.04) break;
    vec3 p = rayOrigin + rayDir * t;
    float dens = evalCloudDensity(p);
    if (dens > 0.005) {
      float lit = 1.0 - evalCloudDensity(p + sunDir * (stepLen * 1.4)) * 0.68;
      float silver = pow(max(dot(rayDir, sunDir), 0.0), 5.0) * 0.45;
      vec3 cloudLight = mix(vec3(0.46, 0.54, 0.66), vec3(1.04, 0.98, 0.90), clamp(lit + silver, 0.0, 1.0));
      float alpha = 1.0 - exp(-dens * 0.55);
      accumCol += transmittance * cloudLight * alpha;
      transmittance *= (1.0 - alpha);
    }
    t += stepLen;
  }
  return vec4(accumCol, 1.0 - transmittance);
}
`;
