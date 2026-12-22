"use client";
import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import type { Part, Preview } from "@/lib/api";

const COLORS: Record<string, number> = { front: 0xd9c19c, back: 0xf4ecdf, drawer: 0xe4e8ea, wpc: 0x9c7a55 };
const WOOD = 0xead9bf, PICK = 0x5fb0cc, EDGE = 0x6b5535;

interface Stage { scene: THREE.Scene; camera: THREE.PerspectiveCamera; controls: OrbitControls; group: THREE.Group; draw: () => void }

export default function Viewer3D({ design, selected, onSelect, hideFronts }: {
  design: Preview; selected?: string; onSelect: (code?: string) => void; hideFronts: boolean;
}) {
  const host = useRef<HTMLDivElement>(null);
  const stage = useRef<Stage>(null);
  const pick = useRef(onSelect);
  pick.current = onSelect;
  const [failed, setFailed] = useState(false);
  const { width, height, depth } = design;

  useEffect(() => {
    const el = host.current!;
    let renderer: THREE.WebGLRenderer;
    try { renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true }); } catch { setFailed(true); return; }
    renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    el.append(renderer.domElement);
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(35, 1, 10, 60000);
    scene.add(new THREE.HemisphereLight(0xffffff, 0xb9c2c7, 2.4));
    const sun = new THREE.DirectionalLight(0xffffff, 1.6);
    sun.position.set(1, 2, 2.5);
    scene.add(sun);
    const group = new THREE.Group();
    scene.add(group);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enablePan = true;
    // Digambar hanya saat ada perubahan, supaya laptop tidak bekerja terus-menerus.
    const draw = () => renderer.render(scene, camera);
    controls.addEventListener("change", draw);
    const resize = new ResizeObserver(() => {
      const { clientWidth: w, clientHeight: h } = el;
      if (!w || !h) return;
      renderer.setSize(w, h);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      draw();
    });
    resize.observe(el);
    let down = { x: 0, y: 0 };
    const press = (e: PointerEvent) => { down = { x: e.clientX, y: e.clientY }; };
    const click = (e: MouseEvent) => {
      if (Math.hypot(e.clientX - down.x, e.clientY - down.y) > 5) return;
      const r = renderer.domElement.getBoundingClientRect();
      const at = new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, 1 - ((e.clientY - r.top) / r.height) * 2);
      const ray = new THREE.Raycaster();
      ray.setFromCamera(at, camera);
      const hit = ray.intersectObjects(group.children, false).find((h) => h.object instanceof THREE.Mesh);
      pick.current(hit?.object.userData.code);
    };
    renderer.domElement.addEventListener("pointerdown", press);
    renderer.domElement.addEventListener("click", click);
    stage.current = { scene, camera, controls, group, draw };
    return () => {
      resize.disconnect();
      controls.dispose();
      clear(group);
      renderer.dispose();
      renderer.domElement.remove();
      stage.current = null;
    };
  }, []);

  useEffect(() => {
    const s = stage.current;
    if (!s) return;
    clear(s.group);
    for (const p of design.components) if (!(hideFronts && p.group === "front")) addPart(s.group, p, p.code === selected);
    s.draw();
  }, [design, selected, hideFronts]);

  // Kamera hanya diatur ulang bila ukuran luar berubah, supaya sudut pandang pengguna tidak hilang.
  useEffect(() => {
    const s = stage.current;
    if (!s) return;
    const size = Math.max(width, height, depth);
    s.controls.target.set(width / 2, height / 2, -depth / 2);
    s.camera.position.set(width / 2 + size * 0.95, height / 2 + size * 0.45, size * 1.75);
    s.controls.update();
    s.draw();
  }, [width, height, depth]);

  if (failed) return <p className="p-6 text-mute">Browser ini tidak bisa menampilkan 3D. Ukuran komponen tetap ada di tabel.</p>;
  return <div ref={host} role="img" aria-label="Model 3D furnitur. Klik komponen untuk melihat ukurannya." className="size-full cursor-grab touch-none active:cursor-grabbing" />;
}

function addPart(group: THREE.Group, p: Part, picked: boolean) {
  for (const b of p.boxes) {
    const geo = new THREE.BoxGeometry(b.dx, b.dz, b.dy);
    const mesh = new THREE.Mesh(geo, new THREE.MeshLambertMaterial({
      color: picked ? PICK : (COLORS[p.group] ?? WOOD), polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1,
    }));
    // Mesin: y = depan ke belakang, z = atas. Three.js: y = atas, z menghadap penonton.
    mesh.position.set(b.x + b.dx / 2, b.z + b.dz / 2, -(b.y + b.dy / 2));
    mesh.userData.code = p.code;
    const line = new THREE.LineSegments(new THREE.EdgesGeometry(geo), new THREE.LineBasicMaterial({ color: EDGE }));
    line.position.copy(mesh.position);
    group.add(mesh, line);
  }
}

function clear(group: THREE.Group) {
  for (const o of [...group.children] as (THREE.Mesh | THREE.LineSegments)[]) {
    o.geometry.dispose();
    (o.material as THREE.Material).dispose();
    group.remove(o);
  }
}
