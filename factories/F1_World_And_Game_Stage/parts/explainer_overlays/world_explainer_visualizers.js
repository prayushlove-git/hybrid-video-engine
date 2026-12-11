// Factory 1 Shelf: Reusable In-World 3D Explainer Visualizers
// Lets every video episode zoom into a permanent district/room and toggle live AAA engine mechanics in 3D space.

export function createAcUnityCrowdRings(THREE, center = [0, 0.12, 0]) {
  const group = new THREE.Group();
  group.name = "Explainer_ACUnity_AI_Recycling_Rings";
  const tiers = [
    { rInner: 11.75, rOuter: 12.0, color: 0x06d6a0, label: "<12m Full BoneDry IK & Physics" },
    { rInner: 39.65, rOuter: 40.0, color: 0xf59e0b, label: "12-40m Puppet VAT Ring" },
    { rInner: 89.5,  rOuter: 90.0, color: 0x48cae4, label: ">40m Low-Bone Flow-Field Swarm" },
  ];
  for (const t of tiers) {
    const geo = new THREE.RingGeometry(t.rInner, t.rOuter, 72);
    geo.rotateX(-Math.PI / 2);
    const mat = new THREE.MeshBasicMaterial({
      color: t.color,
      side: THREE.DoubleSide,
      transparent: true,
      opacity: 0.72,
      depthWrite: false,
    });
    const ring = new THREE.Mesh(geo, mat);
    ring.userData.tierLabel = t.label;
    group.add(ring);
  }
  group.position.set(center[0], center[1], center[2]);
  return group;
}

export function createSdfWindBoxGizmo(THREE, halfExtents = [7, 4, 7]) {
  const geo = new THREE.BoxGeometry(halfExtents[0] * 2, halfExtents[1] * 2, halfExtents[2] * 2);
  const edges = new THREE.EdgesGeometry(geo);
  const line = new THREE.LineSegments(
    edges,
    new THREE.LineBasicMaterial({ color: 0x38bdf8, transparent: true, opacity: 0.68 })
  );
  line.name = "Explainer_AlanWake2_SDF_WindBox";
  geo.dispose();
  return line;
}

export function updateSpriteStackExplode(stackMeshes, explodeFactor) {
  const clamped = Math.max(0, Math.min(1, explodeFactor));
  for (let i = 0; i < stackMeshes.length; i++) {
    const m = stackMeshes[i];
    const baseY = m.userData.baseSliceY ?? i * 0.08;
    m.position.y = baseY + i * clamped * 0.34;
  }
}
