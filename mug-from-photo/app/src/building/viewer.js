// The built solid in a three.js scene that tries to look like a real mug on a table:
// glazed ceramic, baked ambient occlusion (dark inside, contact at the base), soft
// shadows, the photo's print on the outside. A new mug "prints" up from the table, seen
// first from the photo's own angle, then turns slowly until you take over.

import * as THREE from "three";
import { OrbitControls } from "three/addons/OrbitControls.js";
import { RoomEnvironment } from "three/addons/RoomEnvironment.js";
import { GLTFExporter } from "three/addons/GLTFExporter.js";
import { toCreasedNormals } from "three/addons/BufferGeometryUtils.js";
import { radiusAt } from "../description/mug.js";
import { REGIONS } from "./solid.js";

const ACCENT = new THREE.Color("#6fd3b5");
const ease = (t) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2);

export function createViewer(container) {
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.toneMapping = THREE.NeutralToneMapping;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  renderer.localClippingEnabled = true;
  container.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  const pmrem = new THREE.PMREMGenerator(renderer);
  scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.03).texture;
  scene.environmentIntensity = 0.9;

  const key = new THREE.DirectionalLight("#fff6ea", 1.6);
  key.position.set(-120, 220, 160);
  key.castShadow = true;
  key.shadow.mapSize.set(2048, 2048);
  key.shadow.radius = 6;
  key.shadow.bias = -0.0004;
  key.shadow.normalBias = 0.6;
  Object.assign(key.shadow.camera, { left: -120, right: 120, top: 120, bottom: -120, near: 10, far: 600 });
  scene.add(key);

  const ground = new THREE.Mesh(new THREE.PlaneGeometry(1200, 1200), new THREE.ShadowMaterial({ opacity: 0.16 }));
  ground.rotation.x = -Math.PI / 2;
  ground.receiveShadow = true;
  scene.add(ground);
  const contact = new THREE.Mesh(new THREE.CircleGeometry(1, 64), new THREE.MeshBasicMaterial({ map: contactTexture(), transparent: true, depthWrite: false }));
  contact.rotation.x = -Math.PI / 2;
  contact.position.y = 0.05;
  scene.add(contact);

  const camera = new THREE.PerspectiveCamera(28, 1, 1, 3000);
  camera.position.set(0, 90, 300);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.minDistance = 80;
  controls.maxDistance = 900;
  controls.maxPolarAngle = Math.PI * 0.495; // never under the table
  controls.addEventListener("start", () => { controls.autoRotate = false; });

  const ring = new THREE.Mesh(new THREE.TorusGeometry(1, 0.012, 8, 160), new THREE.MeshBasicMaterial({ color: ACCENT, transparent: true, opacity: 0 }));
  ring.rotation.x = Math.PI / 2;
  scene.add(ring);
  const clip = new THREE.Plane(new THREE.Vector3(0, -1, 0), 0);

  let mesh = null, reveal = null;
  const resize = () => {
    const { clientWidth: w, clientHeight: h } = container;
    renderer.setSize(w, h, false);
    camera.aspect = w / Math.max(h, 1);
    camera.updateProjectionMatrix();
  };
  new ResizeObserver(resize).observe(container);
  resize();

  renderer.setAnimationLoop((now) => {
    if (reveal) reveal.step(now);
    controls.update();
    renderer.render(scene, camera);
  });

  return {
    // view: { tilt (radians), side (+1 handle right, -1 left) } — where the photo was taken from.
    show(solid, mug, printCanvas, view = { tilt: 0.35, side: 1 }, { animate = true } = {}) {
      if (mesh) { mesh.geometry.dispose(); mesh.material.forEach((m) => { m.map?.dispose(); m.dispose(); }); scene.remove(mesh); }
      mesh = new THREE.Mesh(geometryOf(solid), materialsOf(mug, printCanvas));
      mesh.rotation.x = -Math.PI / 2; // the solid is Z-up (printing); three.js is Y-up
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      scene.add(mesh);

      const { x, y, z } = solid.report.sizeMm;
      const size = Math.max(x, y, z);
      contact.scale.setScalar(Math.max(x, y) * 0.62);
      controls.target.set(0, z * 0.48, 0);
      // Far enough that the whole mug fits, whichever way the stage is narrower.
      const vfov = (camera.fov * Math.PI) / 180, hfov = 2 * Math.atan(Math.tan(vfov / 2) * camera.aspect);
      const distance = (size * 0.62) / Math.tan(Math.min(vfov, hfov) / 2) + size * 0.5;
      // Start where the photo was taken from: the handle on the same side, the same tilt.
      const from = new THREE.Spherical(distance, Math.PI / 2 - view.tilt, view.side >= 0 ? 0 : Math.PI);
      const to = new THREE.Spherical(distance, Math.PI / 2 - 0.42, from.theta + 0.75);
      const radiusAtHeight = (h) => radiusAt(mug.body.profile, Math.min(Math.max(h / z, 0), 1)) * solid.report.scale;

      if (!animate) {
        reveal = null;
        setMaterialsClip(mesh, null);
        ring.material.opacity = 0;
        camera.position.setFromSpherical(to).add(controls.target);
        controls.autoRotate = true;
        controls.autoRotateSpeed = 0.6;
        return Promise.resolve();
      }
      setMaterialsClip(mesh, clip);
      controls.autoRotate = false;
      camera.position.setFromSpherical(from).add(controls.target);
      return new Promise((resolve) => {
        const start = performance.now(), printMs = 1500, turnMs = 1700;
        reveal = {
          step(now) {
            const t = Math.min((now - start) / printMs, 1), h = ease(t) * (z + 0.5);
            clip.constant = h;
            const r = radiusAtHeight(h);
            ring.scale.setScalar(r + 0.6);
            ring.position.y = h;
            ring.material.opacity = t < 1 ? 0.95 : Math.max(0, 0.95 - (now - start - printMs) / 300);
            const u = Math.min(Math.max((now - start - printMs * 0.55) / turnMs, 0), 1), e = ease(u);
            const s = new THREE.Spherical(distance, from.phi + (to.phi - from.phi) * e, from.theta + (to.theta - from.theta) * e);
            camera.position.setFromSpherical(s).add(controls.target);
            if (u >= 1 && t >= 1) {
              setMaterialsClip(mesh, null);
              ring.material.opacity = 0;
              reveal = null;
              controls.autoRotate = true;
              controls.autoRotateSpeed = 0.6;
              resolve();
            }
          },
        };
      });
    },
    async glb() {
      return new Promise((resolve, reject) => new GLTFExporter().parse(mesh, resolve, reject, { binary: true }));
    },
  };
}

function setMaterialsClip(mesh, plane) {
  for (const m of mesh.material) {
    m.clippingPlanes = plane ? [plane] : [];
    m.side = plane ? THREE.DoubleSide : THREE.FrontSide; // the cut shows the wall, not a hole
    m.needsUpdate = true;
  }
}

function geometryOf(solid) {
  const { positions, indices, regions, ao } = solid;
  const order = [...regions.keys()].sort((a, b) => regions[a] - regions[b] || a - b);
  const pos = new Float32Array(order.length * 9), uv = new Float32Array(order.length * 6), shade = new Float32Array(order.length * 9);
  const H = solid.report.sizeMm.z;
  order.forEach((t, n) => {
    const us = [];
    for (let k = 0; k < 3; k++) {
      const vi = indices[t * 3 + k], v = vi * 3;
      pos.set([positions[v], positions[v + 1], positions[v + 2]], n * 9 + k * 3);
      // Ambient occlusion as a vertex tint: strong inside the cup (that is where depth
      // shows), gentle outside so the print's whites stay white.
      const a = ao ? ao[vi] : 1;
      const light = regions[t] === 1 ? 0.16 + 0.84 * a ** 1.15 : 1 - 0.45 * (1 - a) ** 1.3;
      shade.fill(light, n * 9 + k * 3, n * 9 + k * 3 + 3);
      us.push((Math.atan2(positions[v + 1], positions[v]) / (2 * Math.PI) + 1) % 1);
      uv[n * 6 + k * 2 + 1] = positions[v + 2] / H;
    }
    if (Math.max(...us) - Math.min(...us) > 0.5) for (let k = 0; k < 3; k++) if (us[k] < 0.5) us[k] += 1; // across the seam
    us.forEach((u, k) => { uv[n * 6 + k * 2] = u; });
  });
  let g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  g.setAttribute("uv", new THREE.BufferAttribute(uv, 2));
  g.setAttribute("color", new THREE.BufferAttribute(shade, 3));
  let start = 0;
  for (let r = 0; r < REGIONS.length; r++) {
    const count = order.filter((t) => regions[t] === r).length;
    if (count) g.addGroup(start * 3, count * 3, r);
    start += count;
  }
  g = toCreasedNormals(g, (35 * Math.PI) / 180);
  return g;
}

// Glazed ceramic: a smooth clear coat over a slightly rougher base.
function materialsOf(mug, printCanvas) {
  return REGIONS.map((region) => {
    const material = new THREE.MeshPhysicalMaterial({
      color: new THREE.Color(mug.surface[region]),
      roughness: 0.42, metalness: 0, clearcoat: 0.75, clearcoatRoughness: 0.08, ior: 1.5, specularIntensity: 0.45,
      vertexColors: true,
    });
    if (region === "outside" && printCanvas) {
      const map = new THREE.CanvasTexture(printCanvas);
      map.colorSpace = THREE.SRGBColorSpace;
      map.wrapS = THREE.RepeatWrapping;
      map.anisotropy = 8;
      material.map = map;
      material.color.set("#ffffff");
    }
    return material;
  });
}

function contactTexture() {
  const c = document.createElement("canvas");
  c.width = c.height = 128;
  const g = c.getContext("2d");
  const grad = g.createRadialGradient(64, 64, 0, 64, 64, 64);
  grad.addColorStop(0, "rgba(0,0,0,0.42)");
  grad.addColorStop(0.5, "rgba(0,0,0,0.16)");
  grad.addColorStop(1, "rgba(0,0,0,0)");
  g.fillStyle = grad;
  g.fillRect(0, 0, 128, 128);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}
