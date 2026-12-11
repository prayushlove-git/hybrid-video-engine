/**
 * Reusable Deterministic WebGL2 Shader Pack (`cinema_shader_pack.js`)
 * Zero external dependencies. Seeded PRNG + Fixed Timestep `t = frame / 24.0`.
 * Passes included:
 *   1. Rec.2020 Troy Sobotka AgX Tone Mapping (`agxToneMap`)
 *   2. Soft Dual-Tap Highlight Glow / Halation (`softHalation`)
 *   3. Seeded Temporal Triangular Film Grain & 8-bit Anti-Banding Dither (`filmGrainDither`)
 *   4. Radial Optical Vignette & Atmospheric Depth Lift (`opticalDepthVignette`)
 *   5. Directional Soft Luma-Wipe Scene Transition (`lumaTransition`)
 */
export const CINEMA_GLSL_COMMON = `#version 300 es
precision highp float;

const mat3 SRGB_TO_REC2020 = mat3(
  vec3(0.6274, 0.0691, 0.0164),
  vec3(0.3293, 0.9195, 0.0880),
  vec3(0.0433, 0.0113, 0.8956)
);

const mat3 REC2020_TO_SRGB = mat3(
  vec3( 1.6605, -0.1246, -0.0182),
  vec3(-0.5876,  1.1329, -0.1006),
  vec3(-0.0728, -0.0083,  1.1187)
);

vec3 agxContrastApprox(vec3 x) {
  vec3 x2 = x * x;
  vec3 x4 = x2 * x2;
  return 15.5 * x4 * x2 - 40.14 * x4 * x + 31.96 * x4
       - 6.868 * x2 * x + 0.4298 * x2 + 0.1191 * x - 0.00232;
}

vec3 agxToneMap(vec3 linearSrgb, float exposure) {
  vec3 c = SRGB_TO_REC2020 * (max(linearSrgb, vec3(0.0)) * exposure);
  const mat3 inset = mat3(
    vec3(0.85662715, 0.13731897, 0.11189821),
    vec3(0.09512124, 0.76124199, 0.07679942),
    vec3(0.04825161, 0.10143904, 0.81130237)
  );
  const mat3 outset = mat3(
    vec3( 1.19687901, -0.05289685, -0.05297164),
    vec3(-0.05289102,  1.19688515, -0.05297042),
    vec3(-0.05289369, -0.05296850,  1.19687835)
  );
  c = inset * c;
  const float minEv = -12.47393119;
  const float maxEv =   4.02606881;
  c = clamp((log2(max(c, vec3(1e-6))) - minEv) / (maxEv - minEv), 0.0, 1.0);
  c = agxContrastApprox(c);
  c = outset * c;
  c = pow(max(c, vec3(0.0)), vec3(2.2));
  c = REC2020_TO_SRGB * c;
  return clamp(pow(max(c, vec3(0.0)), vec3(1.0 / 2.2)), 0.0, 1.0);
}

// Deterministic PCG/integer hash -> triangular [-1, 1] noise (eliminates 8-bit yuv420p banding)
float hash13(uvec3 p) {
  uvec3 q = p * uvec3(1597334673U, 3812015801U, 2798796415U);
  uint n = (q.x ^ q.y ^ q.z) * 1597334673U;
  n ^= (n >> 15U);
  return float(n) * (1.0 / 4294967295.0);
}

float triangularGrain(vec2 fragCoord, uint frameIndex, uint seed) {
  uvec2 px = uvec2(max(fragCoord, vec2(0.0)));
  float r1 = hash13(uvec3(px, frameIndex * 17U + seed));
  float r2 = hash13(uvec3(px + uvec2(73U, 19U), frameIndex * 31U + seed));
  return (r1 + r2) - 1.0; // triangular PDF in [-1, 1]
}

vec3 filmGrainDither(vec3 srgb, vec2 fragCoord, uint frameIndex, uint seed, float strength) {
  float g = triangularGrain(fragCoord, frameIndex, seed);
  // Shadow-protected perceptual grain + exact 1-LSB anti-banding dither
  float luma = dot(srgb, vec3(0.2126, 0.7152, 0.0722));
  float weight = mix(0.35, 1.0, smoothstep(0.02, 0.25, luma)) * (1.0 - 0.5 * smoothstep(0.8, 1.0, luma));
  return clamp(srgb + g * (strength * weight + (1.0 / 255.0)), 0.0, 1.0);
}

vec3 softHalation(vec3 baseLinear, float peakMask, vec3 tint, float amount) {
  return baseLinear + max(peakMask, 0.0) * tint * amount;
}

vec3 opticalDepthVignette(vec3 linearCol, vec2 uv, vec3 liftTint, float falloff) {
  vec2 d = (uv - 0.5) * vec2(16.0 / 9.0, 1.0);
  float r2 = dot(d, d);
  float vig = exp(-falloff * r2);
  // Never crush to #000000 pitch-black void; lift outer edges to deep slate
  return mix(liftTint, linearCol, vig);
}

vec3 lumaTransition(vec3 sceneA, vec3 sceneB, vec2 uv, float progress, float softness) {
  float grad = uv.x * 0.78 + uv.y * 0.22;
  float lumaA = dot(sceneA, vec3(0.2126, 0.7152, 0.0722));
  float mask = smoothstep(grad - softness, grad + softness, progress * (1.0 + softness * 2.0) - softness + (lumaA - 0.5) * 0.12);
  return mix(sceneA, sceneB, clamp(mask, 0.0, 1.0));
}
`;
