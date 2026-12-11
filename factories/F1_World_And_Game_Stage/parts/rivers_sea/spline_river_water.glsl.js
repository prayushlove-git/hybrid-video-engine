// Factory 1 Shelf: Hydrology-Routed Spline River & Shallow-to-Deep Ocean Water GLSL Module
// Distilled from beautiful-water + Three.js r187 Water2 flow advection; deterministic on uTime.

export const SPLINE_RIVER_WATER_GLSL = /* glsl */ `
uniform float uTime;
uniform vec3 uSunDir;

float waterHash(vec2 p) {
  return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453123);
}

float waterNoise(vec2 p) {
  vec2 i = floor(p);
  vec2 f = fract(p);
  f = f * f * (3.0 - 2.0 * f);
  return mix(
    mix(waterHash(i), waterHash(i + vec2(1.0, 0.0)), f.x),
    mix(waterHash(i + vec2(0.0, 1.0)), waterHash(i + vec2(1.0, 1.0)), f.x),
    f.y
  );
}

float evalWaveSpectrum(vec2 xz, vec2 flowDir, float flowSpeed) {
  vec2 p1 = xz * 0.14 - flowDir * (uTime * flowSpeed * 1.35);
  vec2 p2 = xz * 0.37 - flowDir.yx * (uTime * flowSpeed * 0.85);
  return waterNoise(p1) * 0.62 + waterNoise(p2) * 0.38;
}

vec3 evalWaterNormal(vec2 xz, vec2 flowDir, float flowSpeed, float waveAmp) {
  float eps = 0.22;
  float hL = evalWaveSpectrum(xz - vec2(eps, 0.0), flowDir, flowSpeed);
  float hR = evalWaveSpectrum(xz + vec2(eps, 0.0), flowDir, flowSpeed);
  float hD = evalWaveSpectrum(xz - vec2(0.0, eps), flowDir, flowSpeed);
  float hU = evalWaveSpectrum(xz + vec2(0.0, eps), flowDir, flowSpeed);
  return normalize(vec3((hL - hR) * waveAmp, 1.0, (hD - hU) * waveAmp));
}

vec4 evalRiverAndOceanWater(
  vec3 worldPos,
  vec3 viewDir,
  vec2 flowDir,
  float flowSpeed,
  float waterDepthM
) {
  vec3 n = evalWaterNormal(worldPos.xz, flowDir, flowSpeed, 0.55);
  float fresnel = pow(1.0 - max(dot(n, viewDir), 0.0), 4.0);

  vec3 shallowTurquoise = vec3(0.07, 0.52, 0.58);
  vec3 deepOceanNavy = vec3(0.02, 0.11, 0.24);
  float depthT = clamp(waterDepthM / 14.0, 0.0, 1.0);
  vec3 bodyCol = mix(shallowTurquoise, deepOceanNavy, depthT);

  // Sky reflection + crisp solar specular glint
  vec3 reflSky = vec3(0.42, 0.68, 0.94);
  vec3 halfVec = normalize(uSunDir + viewDir);
  float spec = pow(max(dot(n, halfVec), 0.0), 96.0) * 1.35;

  // Shoreline & rapid whitewater foam where water is shallow or fast-flowing
  float foamNoise = evalWaveSpectrum(worldPos.xz * 2.1, flowDir, flowSpeed * 1.6);
  float shoreFoam = (1.0 - smoothstep(0.15, 2.2, waterDepthM)) * smoothstep(0.38, 0.72, foamNoise);
  float rapidFoam = smoothstep(1.8, 3.2, flowSpeed) * smoothstep(0.58, 0.84, foamNoise) * 0.45;
  float foam = clamp(shoreFoam + rapidFoam, 0.0, 1.0);

  vec3 col = mix(bodyCol, reflSky, clamp(0.12 + fresnel * 0.76, 0.0, 0.92));
  col += vec3(1.0, 0.95, 0.84) * spec;
  col = mix(col, vec3(0.94, 0.97, 1.0), foam);
  float alpha = clamp(0.76 + depthT * 0.22 + foam * 0.2, 0.0, 0.98);
  return vec4(col, alpha);
}
`;
