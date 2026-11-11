import * as THREE from "three";
import { OrbitControls } from "three/addons/OrbitControls.js";

const fallbackModel = {
  title: "卢瑟福核式原子模型",
  historical_note: "模型表达原子的正电荷和大部分质量集中在极小的原子核中，电子位于核外。轨迹线仅用于帮助观察空间关系，不表示玻尔式量子化轨道。",
  scale_note: "粒子大小与距离均为示意，未按真实比例绘制。",
};

function buildParticles(count) {
  const electrons = Array.from({ length: count }, (_, index) => {
    const angle = Math.PI * 2 * index / count;
    const band = (index % 3) - 1;
    const radius = 4 + 0.35 * (index % 2);
    return {
      id: `electron-${index + 1}`,
      kind: "electron",
      label: `电子 ${index + 1}`,
      charge: "negative",
      position: {
        x: radius * Math.cos(angle),
        y: 1.3 * band + 0.6 * Math.sin(angle * 2),
        z: radius * Math.sin(angle),
      },
    };
  });
  return [
    { id: "nucleus", kind: "positive_nucleus", label: "集中正电荷的原子核", charge: "positive", position: { x: 0, y: 0, z: 0 } },
    ...electrons,
  ];
}

function readModel() {
  const params = new URLSearchParams(window.location.search);
  const encoded = params.get("model");
  if (encoded) {
    try { return JSON.parse(encoded); } catch { /* Use the validated compact input below. */ }
  }
  const requested = Number.parseInt(params.get("electron_count") || "8", 10);
  const electronCount = Number.isInteger(requested) && requested >= 1 && requested <= 24 ? requested : 8;
  return { ...fallbackModel, model_id: "rutherford-nuclear-atom-1911", particles: buildParticles(electronCount) };
}

const model = readModel();
document.querySelector("#model-title").textContent = model.title;
document.querySelector("#historical-note").textContent = model.historical_note;
document.querySelector("#scale-note").textContent = model.scale_note;

const wrap = document.querySelector("#canvas-wrap");
const canvas = document.querySelector("#model-canvas");
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: false });
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.setClearColor(0x101614, 1);

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(42, 1, 0.1, 100);
const baseCamera = new THREE.Vector3(9, 6.5, 10);
camera.position.copy(baseCamera);

const controls = new OrbitControls(camera, canvas);
controls.enableDamping = true;
controls.dampingFactor = 0.07;
controls.minDistance = 4;
controls.maxDistance = 60;
controls.target.set(0, 0, 0);

scene.add(new THREE.HemisphereLight(0xddebe5, 0x26302c, 2.3));
const keyLight = new THREE.DirectionalLight(0xffffff, 2.8);
keyLight.position.set(5, 8, 6);
scene.add(keyLight);
const rimLight = new THREE.DirectionalLight(0x65b9dd, 1.4);
rimLight.position.set(-6, -2, -5);
scene.add(rimLight);

const selectable = [];
const nucleusMaterial = new THREE.MeshStandardMaterial({ color: 0xf0b44d, roughness: 0.3, metalness: 0.12, emissive: 0x3b2100 });
const electronMaterial = new THREE.MeshStandardMaterial({ color: 0x65b9dd, roughness: 0.24, metalness: 0.2, emissive: 0x062837 });

for (const particle of model.particles) {
  const isNucleus = particle.kind === "positive_nucleus";
  const geometry = new THREE.SphereGeometry(isNucleus ? 0.72 : 0.24, isNucleus ? 48 : 28, isNucleus ? 32 : 20);
  const mesh = new THREE.Mesh(geometry, (isNucleus ? nucleusMaterial : electronMaterial).clone());
  mesh.position.set(particle.position.x, particle.position.y, particle.position.z);
  mesh.userData.particle = particle;
  scene.add(mesh);
  selectable.push(mesh);
}

function addGuide(rotationX, rotationY, scaleY) {
  const points = Array.from({ length: 128 }, (_, index) => {
    const angle = Math.PI * 2 * index / 128;
    return new THREE.Vector3(4.35 * Math.cos(angle), scaleY * Math.sin(angle), 0);
  });
  const geometry = new THREE.BufferGeometry().setFromPoints(points);
  const material = new THREE.LineBasicMaterial({ color: 0x7d8a84, transparent: true, opacity: 0.38 });
  const line = new THREE.LineLoop(geometry, material);
  line.rotation.set(rotationX, rotationY, 0);
  scene.add(line);
}

addGuide(Math.PI / 2, 0, 2.4);
addGuide(Math.PI / 3, Math.PI / 5, 2.8);
addGuide(-Math.PI / 4, -Math.PI / 5, 2.6);

const raycaster = new THREE.Raycaster();
const pointer = new THREE.Vector2();
let selected = null;
let pointerStart = null;

function select(mesh) {
  if (selected) selected.material.emissiveIntensity = 1;
  selected = mesh;
  const label = document.querySelector("#selection-name");
  const dot = document.querySelector(".selection-dot");
  if (!mesh) {
    label.textContent = "未选择粒子";
    dot.style.background = "#7b8a84";
    return;
  }
  mesh.material.emissiveIntensity = 3.2;
  const particle = mesh.userData.particle;
  label.textContent = particle.label;
  dot.style.background = particle.kind === "electron" ? "#65b9dd" : "#f0b44d";
  window.parent.postMessage({ type: "chem-history:selection", modelId: model.model_id, particle }, "*");
}

canvas.addEventListener("pointerdown", (event) => {
  pointerStart = { x: event.clientX, y: event.clientY };
});

canvas.addEventListener("pointerup", (event) => {
  if (!pointerStart || Math.hypot(event.clientX - pointerStart.x, event.clientY - pointerStart.y) > 4) {
    pointerStart = null;
    return;
  }
  pointerStart = null;
  const rect = canvas.getBoundingClientRect();
  pointer.x = ((event.clientX - rect.left) / rect.width) * 2 - 1;
  pointer.y = -((event.clientY - rect.top) / rect.height) * 2 + 1;
  raycaster.setFromCamera(pointer, camera);
  select(raycaster.intersectObjects(selectable, false)[0]?.object ?? null);
});

function resetCamera() {
  const distanceScale = camera.aspect < 0.75 ? 0.9 / camera.aspect : 1;
  camera.position.copy(baseCamera).multiplyScalar(distanceScale);
  controls.target.set(0, 0, 0);
  controls.update();
  select(null);
}

document.querySelector("#reset-view").addEventListener("click", resetCamera);

let firstResize = true;
function resize() {
  const width = wrap.clientWidth;
  const height = wrap.clientHeight;
  renderer.setSize(width, height, false);
  camera.aspect = width / Math.max(height, 1);
  camera.updateProjectionMatrix();
  if (firstResize) {
    firstResize = false;
    resetCamera();
  }
}

new ResizeObserver(resize).observe(wrap);
resize();

function render() {
  controls.update();
  renderer.render(scene, camera);
  requestAnimationFrame(render);
}
render();
