// Factory 1 Shelf: 4-Tap WebGL2 SDF Contact AO (Fast-SDF-AO) + Triplanar Biome PBR Splatmap + Alan Wake 2 SDF Wind Box
// Zero extra render passes; deterministic on uTime.

export const FAST_SDF_AO_AND_TRIPLANAR_GLSL = /* glsl */ `
uniform float uTime;

// Alan Wake 2 Signed Distance Box mask: wind = 1.0 outside rooms, smoothly 0.0 inside enclosed interiors
float sdBox3D(vec3 p, vec3 halfExtents) {
  vec3 q = abs(p) - halfExtents;
  return length(max(q, 0.0)) + min(max(q.x, max(q.y, q.z)), 0.0);
}

float evalInteriorCalmMask(vec3 worldPos, vec3 roomCenter, vec3 roomHalfExtents) {
  float d = sdBox3D(worldPos - roomCenter, roomHalfExtents);
  return smoothstep(-0.35, 1.85, d);
}

vec3 evalSdfWindSway(vec3 localPos, vec3 worldPos, vec3 roomCenter, vec3 roomHalfExtents, float heightNorm) {
  float windMask = evalInteriorCalmMask(worldPos, roomCenter, roomHalfExtents);
  float gust = sin(uTime * 2.3 + worldPos.x * 0.17 + worldPos.z * 0.13)
             + 0.45 * sin(uTime * 5.1 + worldPos.x * 0.41);
  float bend = heightNorm * heightNorm * windMask * 0.34;
  return localPos + vec3(gust * bend, -abs(gust) * bend * 0.18, gust * bend * 0.62);
}

// wrong-nebula/Fast-SDF-AO style 4-tap analytical/volume SDF Ambient Occlusion (zero extra passes)
float ao4TapSDF(vec3 worldPos, vec3 worldNormal, vec3 occluderCenter, vec3 occluderHalfExtents) {
  float occ = 0.0;
  float weight = 0.52;
  for (int i = 1; i <= 4; i++) {
    float h = 0.28 * float(i) * float(i) * 0.45;
    vec3 sampleP = worldPos + worldNormal * h;
    float d = max(sdBox3D(sampleP - occluderCenter, occluderHalfExtents), 0.0);
    occ += max(h - d, 0.0) * weight / max(h, 1e-3);
    weight *= 0.55;
  }
  return clamp(1.0 - occ * 0.72, 0.18, 1.0);
}

// Triplanar texture sampling eliminating UV stretching on steep cliffs & eroded mountains
vec3 sampleTriplanarRGB(sampler2D tex, vec3 worldPos, vec3 worldNormal, float tileScale) {
  vec3 w = pow(abs(worldNormal), vec3(4.0));
  w /= max(w.x + w.y + w.z, 1e-4);
  vec3 cx = texture2D(tex, worldPos.zy * tileScale).rgb;
  vec3 cy = texture2D(tex, worldPos.xz * tileScale).rgb;
  vec3 cz = texture2D(tex, worldPos.xy * tileScale).rgb;
  return cx * w.x + cy * w.y + cz * w.z;
}

// Altitude + Slope Biome Splatmap: Riverbank Sand -> Lush Forest Moss/Grass -> Stratified Cliff Rock -> Alpine Snow
vec3 evalTriplanarBiomeSplat(
  sampler2D tGrass,
  sampler2D tRock,
  sampler2D tSand,
  vec3 worldPos,
  vec3 upNormal,
  vec3 surfNormal,
  float elevationM
) {
  float slope = 1.0 - clamp(dot(surfNormal, upNormal), 0.0, 1.0);
  vec3 grass = sampleTriplanarRGB(tGrass, worldPos, surfNormal, 0.16);
  vec3 rock  = sampleTriplanarRGB(tRock,  worldPos, surfNormal, 0.09);
  vec3 sand  = sampleTriplanarRGB(tSand,  worldPos, surfNormal, 0.20);
  vec3 snow  = vec3(0.92, 0.95, 0.99);

  float sandW = 1.0 - smoothstep(-2.0, 9.5, elevationM);
  float snowW = smoothstep(145.0, 225.0, elevationM) * (1.0 - smoothstep(0.42, 0.70, slope));
  float cliffW = smoothstep(0.24, 0.52, slope);

  vec3 col = mix(grass, sand, sandW);
  col = mix(col, rock, cliffW);
  col = mix(col, snow, snowW);
  return col;
}
`;
