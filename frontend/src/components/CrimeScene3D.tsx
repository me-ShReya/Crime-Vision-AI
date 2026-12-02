import { Component, Suspense, useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { Grid, Html, Line, OrbitControls } from "@react-three/drei";
import * as THREE from "three";
import { motion } from "framer-motion";
import {
  Box,
  Crosshair,
  Eye,
  Focus,
  Maximize2,
  Radar,
  RotateCcw,
  ShieldAlert,
} from "lucide-react";
import type { Result } from "../api/types";

class SceneErrorBoundary extends Component<
  { fallback: ReactNode; children: ReactNode },
  { hasError: boolean }
> {
  state = { hasError: false };
  static getDerivedStateFromError() {
    return { hasError: true };
  }
  render() {
    if (this.state.hasError) return this.props.fallback;
    return this.props.children;
  }
}

export interface SceneMarker {
  id: string;
  label: string;
  category: "weapon" | "person" | "object";
  position: [number, number, number];
  size: [number, number, number];
  confidence: number | null;
  source: string;
  timestamp?: number;
}

type CameraPreset = "tactical" | "top" | "witness" | "weapon";

const WEAPON_PATTERN =
  /knife|handgun|gun|pistol|rifle|shotgun|smg|sniper|sword|bazooka|grenade|scissors|baseball bat|weapon/i;

function estimateFromBbox(
  bbox: number[],
  cls: string,
  width = 640,
  _height = 480,
): { pos: [number, number, number]; size: [number, number, number] } {
  const [x1, y1, x2, y2] = bbox;
  const boxH = Math.max(y2 - y1, 12);
  const boxW = Math.max(x2 - x1, 12);
  const hfov = (60 * Math.PI) / 180;
  const fx = width / (2 * Math.tan(hfov / 2));
  const realH = /person/i.test(cls)
    ? 1.7
    : WEAPON_PATTERN.test(cls)
      ? 0.35
      : 0.75;
  const depth = Math.min(12, Math.max(1.1, (realH * fx) / boxH));
  const cx = width / 2;
  const u = (x1 + x2) / 2;
  const xM = ((u - cx) * depth) / fx;
  const wM = Math.min(2.2, Math.max(0.25, (boxW * depth) / fx));
  return {
    pos: [Number(xM.toFixed(2)), 0, Number(depth.toFixed(2))],
    size: [Number(wM.toFixed(2)), realH, Number((wM * 0.6).toFixed(2))],
  };
}

export function extractSceneMarkers(results: Result[]): SceneMarker[] {
  const markers: SceneMarker[] = [];

  // 1. Direct scene_3d objects
  const scene3d = results.find((r) => r.module_name === "scene_3d");
  const rawObjects = scene3d?.metrics.outputs.objects;
  if (Array.isArray(rawObjects)) {
    rawObjects.forEach((obj, idx) => {
      const cls = String(obj.class || "object");
      const pos = Array.isArray(obj.position_m)
        ? obj.position_m
        : [0, 0, 3 + idx];
      const sz = Array.isArray(obj.size_m) ? obj.size_m : [0.6, 1.2, 0.5];
      const category: SceneMarker["category"] = WEAPON_PATTERN.test(cls)
        ? "weapon"
        : /person/i.test(cls)
          ? "person"
          : "object";
      const conf =
        typeof (obj as { max_confidence?: number }).max_confidence === "number"
          ? (obj as { max_confidence?: number }).max_confidence!
          : null;
      markers.push({
        id: `s3d-${idx}`,
        label: cls,
        category,
        position: [Number(pos[0] ?? 0), Number(pos[1] ?? 0), Number(pos[2] ?? 3)],
        size: [
          Math.max(0.22, Number(sz[0] ?? 0.5)),
          Math.max(0.22, Number(sz[1] ?? 1.0)),
          Math.max(0.22, Number(sz[2] ?? 0.5)),
        ],
        confidence: conf,
        source: "scene_3d",
      });
    });
  }

  // 2. Flagged weapon / anomaly frames from video_scan
  const videoScan = results.find((r) => r.module_name === "video_scan");
  const flagged = videoScan?.metrics.outputs.flagged_frames as
    | { t: number; cls: string; conf: number; bbox?: number[] }[]
    | undefined;
  if (Array.isArray(flagged)) {
    flagged.slice(0, 8).forEach((frame, idx) => {
      const est = Array.isArray(frame.bbox) && frame.bbox.length === 4
        ? estimateFromBbox(frame.bbox, frame.cls)
        : {
            pos: [
              Number(((idx - 0.5) * 1.1).toFixed(2)),
              0,
              Number((2.8 + idx * 0.7).toFixed(2)),
            ] as [number, number, number],
            size: [0.4, 0.4, 0.4] as [number, number, number],
          };

      const alreadyNear = markers.some(
        (m) =>
          m.label.toLowerCase() === frame.cls.toLowerCase() &&
          Math.hypot(m.position[0] - est.pos[0], m.position[2] - est.pos[2]) < 1.2,
      );
      if (!alreadyNear) {
        markers.push({
          id: `flag-${idx}`,
          label: frame.cls,
          category: WEAPON_PATTERN.test(frame.cls) ? "weapon" : "object",
          position: est.pos,
          size: est.size,
          confidence: typeof frame.conf === "number" ? frame.conf : null,
          source: "video_scan",
          timestamp: frame.t,
        });
      }
    });
  }

  // 3. Other timeline detections from video_scan if markers is still sparse
  const timeline = videoScan?.metrics.outputs.timeline as
    | { t: number; objects: { cls: string; conf: number; bbox?: number[] }[] }[]
    | undefined;
  if (Array.isArray(timeline) && markers.length < 4) {
    let added = 0;
    for (const step of timeline) {
      for (const obj of step.objects ?? []) {
        if (added >= 6) break;
        const est = Array.isArray(obj.bbox) && obj.bbox.length === 4
          ? estimateFromBbox(obj.bbox, obj.cls)
          : {
              pos: [((added % 3) - 1) * 1.4, 0, 3.2 + added * 0.6] as [
                number,
                number,
                number,
              ],
              size: [0.6, /person/i.test(obj.cls) ? 1.7 : 0.8, 0.5] as [
                number,
                number,
                number,
              ],
            };
        const exists = markers.some(
          (m) =>
            m.label.toLowerCase() === obj.cls.toLowerCase() &&
            Math.hypot(m.position[0] - est.pos[0], m.position[2] - est.pos[2]) < 1.3,
        );
        if (!exists) {
          markers.push({
            id: `tl-${step.t}-${added}`,
            label: obj.cls,
            category: WEAPON_PATTERN.test(obj.cls)
              ? "weapon"
              : /person/i.test(obj.cls)
                ? "person"
                : "object",
            position: est.pos,
            size: est.size,
            confidence: typeof obj.conf === "number" ? obj.conf : null,
            source: "video_scan",
            timestamp: step.t,
          });
          added++;
        }
      }
    }
  }

  // 4. Fallback: Image face detections from image_verify if no video/3d objects exist
  if (!markers.length) {
    const imgVerify = results.find((r) => r.module_name === "image_verify");
    const faces = imgVerify?.metrics.outputs.face_scores as
      | { index: number; bbox?: number[]; det_score?: number }[]
      | undefined;
    if (Array.isArray(faces) && faces.length > 0) {
      const w = Number(imgVerify?.metrics.inputs?.width ?? 640);
      const h = Number(imgVerify?.metrics.inputs?.height ?? 480);
      faces.forEach((f, idx) => {
        const est = Array.isArray(f.bbox) && f.bbox.length === 4
          ? estimateFromBbox(f.bbox, "person", w, h)
          : {
              pos: [(idx - 0.5) * 1.2, 0, 3.4] as [number, number, number],
              size: [0.65, 1.7, 0.45] as [number, number, number],
            };
        markers.push({
          id: `face-${idx}`,
          label: `Subject #${idx + 1}`,
          category: "person",
          position: est.pos,
          size: est.size,
          confidence: typeof f.det_score === "number" ? f.det_score : null,
          source: "image_verify",
        });
      });
    }
  }

  return markers;
}

function CameraController({
  preset,
  weaponFocus,
  controlsRef,
}: {
  preset: CameraPreset;
  weaponFocus: [number, number, number];
  controlsRef: React.RefObject<React.ComponentRef<typeof OrbitControls>>;
}) {
  const { camera } = useThree();
  const desiredPos = useRef(new THREE.Vector3(5.5, 4.6, -2.5));
  const desiredTarget = useRef(new THREE.Vector3(0, 0.7, 3.6));
  const animating = useRef(true);

  useEffect(() => {
    animating.current = true;
    if (preset === "top") {
      desiredPos.current.set(0, 10.5, 3.8);
      desiredTarget.current.set(0, 0, 3.7);
    } else if (preset === "witness") {
      desiredPos.current.set(0.2, 1.65, -0.4);
      desiredTarget.current.set(0, 0.9, 4.5);
    } else if (preset === "weapon") {
      desiredPos.current.set(
        weaponFocus[0] + 2.4,
        2.1,
        weaponFocus[2] - 2.3,
      );
      desiredTarget.current.set(weaponFocus[0], 0.5, weaponFocus[2]);
    } else {
      desiredPos.current.set(5.4, 4.4, -2.2);
      desiredTarget.current.set(0, 0.6, 3.6);
    }
  }, [preset, weaponFocus]);

  useFrame(() => {
    if (!animating.current) return;
    camera.position.lerp(desiredPos.current, 0.08);
    if (controlsRef.current) {
      controlsRef.current.target.lerp(desiredTarget.current, 0.08);
      controlsRef.current.update();
    }
    if (camera.position.distanceTo(desiredPos.current) < 0.05) {
      animating.current = false;
    }
  });

  return null;
}

function WeaponPulseMarker({
  marker,
  selected,
  onSelect,
}: {
  marker: SceneMarker;
  selected: boolean;
  onSelect: () => void;
}) {
  const ringRef = useRef<THREE.Mesh>(null);
  const ring2Ref = useRef<THREE.Mesh>(null);

  useFrame((state) => {
    const t = state.clock.getElapsedTime();
    if (ringRef.current) {
      const s = 1 + (t % 1.4) * 1.1;
      ringRef.current.scale.set(s, s, 1);
      const mat = ringRef.current.material as THREE.MeshBasicMaterial;
      mat.opacity = Math.max(0, 0.85 - (t % 1.4) * 0.6);
    }
    if (ring2Ref.current) {
      ring2Ref.current.rotation.z = t * 1.5;
    }
  });

  const [x, , z] = marker.position;

  return (
    <group position={[x, 0, z]} onClick={(e) => { e.stopPropagation(); onSelect(); }}>
      {/* Pulsing crimson ground ring */}
      <mesh ref={ringRef} rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.02, 0]}>
        <ringGeometry args={[0.35, 0.48, 32]} />
        <meshBasicMaterial color="#EF4444" transparent opacity={0.8} side={THREE.DoubleSide} />
      </mesh>
      <mesh ref={ring2Ref} rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.03, 0]}>
        <ringGeometry args={[0.55, 0.6, 6]} />
        <meshBasicMaterial color="#F59E0B" transparent opacity={0.75} side={THREE.DoubleSide} />
      </mesh>

      {/* Weapon target core */}
      <mesh position={[0, 0.45, 0]}>
        <octahedronGeometry args={[0.26, 0]} />
        <meshStandardMaterial
          color="#EF4444"
          emissive="#EF4444"
          emissiveIntensity={selected ? 1.4 : 0.8}
          roughness={0.2}
          metalness={0.5}
        />
      </mesh>

      {/* Vertical alert beacon */}
      <mesh position={[0, 1.35, 0]}>
        <cylinderGeometry args={[0.02, 0.02, 2.5, 8]} />
        <meshBasicMaterial color="#EF4444" transparent opacity={0.45} />
      </mesh>

      <Html position={[0, 1.25, 0]} center distanceFactor={9}>
        <button
          type="button"
          onClick={onSelect}
          className={`whitespace-nowrap rounded-lg border px-2 py-1 font-mono text-[10px] font-bold shadow-lg backdrop-blur-md transition ${
            selected
              ? "border-red-300 bg-red-600 text-white"
              : "border-red-400/70 bg-red-950/90 text-red-200 hover:bg-red-900"
          }`}
        >
          ⚠ {marker.label.toUpperCase()}
          {typeof marker.confidence === "number"
            ? ` · ${(marker.confidence * 100).toFixed(0)}%`
            : ""}
        </button>
      </Html>
    </group>
  );
}

function PersonMarker({
  marker,
  selected,
  onSelect,
}: {
  marker: SceneMarker;
  selected: boolean;
  onSelect: () => void;
}) {
  const [x, , z] = marker.position;
  const h = marker.size[1] || 1.7;

  return (
    <group position={[x, 0, z]} onClick={(e) => { e.stopPropagation(); onSelect(); }}>
      {/* Ground ring */}
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.02, 0]}>
        <ringGeometry args={[0.38, 0.46, 32]} />
        <meshBasicMaterial
          color={selected ? "#22D3EE" : "#06B6D4"}
          transparent
          opacity={0.75}
          side={THREE.DoubleSide}
        />
      </mesh>

      {/* Torso cylinder */}
      <mesh position={[0, h * 0.45, 0]}>
        <cylinderGeometry args={[0.2, 0.25, h * 0.6, 16]} />
        <meshStandardMaterial
          color={selected ? "#22D3EE" : "#0891B2"}
          emissive="#06B6D4"
          emissiveIntensity={selected ? 0.6 : 0.3}
          transparent
          opacity={0.75}
        />
      </mesh>

      {/* Head sphere */}
      <mesh position={[0, h * 0.85, 0]}>
        <sphereGeometry args={[0.16, 16, 16]} />
        <meshStandardMaterial
          color="#22D3EE"
          emissive="#06B6D4"
          emissiveIntensity={0.45}
        />
      </mesh>

      <Html position={[0, h + 0.3, 0]} center distanceFactor={9}>
        <button
          type="button"
          onClick={onSelect}
          className={`whitespace-nowrap rounded-md border px-2 py-0.5 font-mono text-[10px] backdrop-blur-md transition ${
            selected
              ? "border-cyan-300 bg-cyan-500 text-slate-950 font-bold"
              : "border-cyan-400/50 bg-[#090D16]/85 text-cyan-200 hover:border-cyan-300"
          }`}
        >
          {marker.label} · {z.toFixed(1)}m
        </button>
      </Html>
    </group>
  );
}

function GenericObjectMarker({
  marker,
  selected,
  onSelect,
}: {
  marker: SceneMarker;
  selected: boolean;
  onSelect: () => void;
}) {
  const [x, , z] = marker.position;
  const [w, h, d] = marker.size;

  return (
    <group position={[x, 0, z]} onClick={(e) => { e.stopPropagation(); onSelect(); }}>
      <mesh position={[0, h / 2, 0]}>
        <boxGeometry args={[w, h, d]} />
        <meshStandardMaterial
          color={selected ? "#10B981" : "#334155"}
          emissive={selected ? "#10B981" : "#06B6D4"}
          emissiveIntensity={selected ? 0.5 : 0.2}
          transparent
          opacity={0.65}
        />
      </mesh>
      <Html position={[0, h + 0.25, 0]} center distanceFactor={10}>
        <button
          type="button"
          onClick={onSelect}
          className={`whitespace-nowrap rounded-md border px-1.5 py-0.5 font-mono text-[9.5px] backdrop-blur-md ${
            selected
              ? "border-emerald-300 bg-emerald-500 text-slate-950 font-semibold"
              : "border-slate-400/40 bg-[#090D16]/85 text-slate-200"
          }`}
        >
          {marker.label}
        </button>
      </Html>
    </group>
  );
}

function CrimeSceneStage({
  markers,
  selectedId,
  onSelect,
  preset,
}: {
  markers: SceneMarker[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  preset: CameraPreset;
}) {
  const controlsRef = useRef<React.ComponentRef<typeof OrbitControls>>(null);
  const weaponMarker = markers.find((m) => m.category === "weapon") ?? markers[0];
  const weaponFocus: [number, number, number] = weaponMarker
    ? weaponMarker.position
    : [0, 0, 3.5];

  const primaryPerson = markers.find((m) => m.category === "person");

  return (
    <>
      <color attach="background" args={["#070B13"]} />
      <fog attach="fog" args={["#070B13", 10, 26]} />
      <ambientLight intensity={0.55} />
      <directionalLight position={[6, 10, 4]} intensity={1.1} color="#E0F2FE" />
      <pointLight position={[0, 3, 2]} intensity={1.2} color="#06B6D4" />

      <CameraController
        preset={preset}
        weaponFocus={weaponFocus}
        controlsRef={controlsRef}
      />
      <OrbitControls
        ref={controlsRef}
        enableDamping
        dampingFactor={0.07}
        maxPolarAngle={Math.PI / 2 - 0.04}
        minDistance={1.5}
        maxDistance={18}
      />

      {/* Tactical Grid */}
      <Grid
        position={[0, 0, 4]}
        args={[16, 16]}
        cellSize={0.5}
        cellThickness={0.5}
        cellColor="#1E293B"
        sectionSize={2}
        sectionThickness={1}
        sectionColor="#06B6D4"
        fadeDistance={18}
        infiniteGrid
      />

      {/* Environment Bounds Wireframe */}
      <mesh position={[0, 1.5, 4.5]}>
        <boxGeometry args={[10, 3, 9]} />
        <meshBasicMaterial color="#06B6D4" wireframe transparent opacity={0.08} />
      </mesh>

      {/* Camera Origin & FOV Frustum */}
      <group position={[0, 1.6, 0]}>
        <mesh>
          <boxGeometry args={[0.26, 0.18, 0.34]} />
          <meshStandardMaterial color="#38BDF8" emissive="#06B6D4" emissiveIntensity={0.6} />
        </mesh>
        {/* Frustum lines */}
        <Line points={[[0, 0, 0], [-2.8, -1.6, 5.5]]} color="#06B6D4" transparent opacity={0.35} />
        <Line points={[[0, 0, 0], [2.8, -1.6, 5.5]]} color="#06B6D4" transparent opacity={0.35} />
        <Line points={[[0, 0, 0], [-2.8, 1.2, 5.5]]} color="#06B6D4" transparent opacity={0.2} />
        <Line points={[[0, 0, 0], [2.8, 1.2, 5.5]]} color="#06B6D4" transparent opacity={0.2} />
        <Html position={[0, 0.35, 0]} center distanceFactor={10}>
          <span className="whitespace-nowrap rounded border border-cyan-400/40 bg-[#090D16]/90 px-1.5 py-0.5 font-mono text-[9.5px] text-cyan-300">
            CAM-01 (1.6m)
          </span>
        </Html>
      </group>

      {/* Trajectory / Distance Lines */}
      {markers.map((m) => (
        <Line
          key={`line-${m.id}`}
          points={[
            [0, 0.05, 0],
            [m.position[0], 0.05, m.position[2]],
          ]}
          color={m.category === "weapon" ? "#EF4444" : "#06B6D4"}
          transparent
          opacity={m.category === "weapon" ? 0.65 : 0.25}
          dashed
          dashSize={0.2}
          gapSize={0.12}
        />
      ))}

      {primaryPerson && weaponMarker && primaryPerson.id !== weaponMarker.id && (
        <Line
          points={[
            [primaryPerson.position[0], 0.9, primaryPerson.position[2]],
            [weaponMarker.position[0], 0.45, weaponMarker.position[2]],
          ]}
          color="#F59E0B"
          lineWidth={1.5}
          transparent
          opacity={0.75}
        />
      )}

      {/* Scene Object Markers */}
      {markers.map((marker) => {
        const isSel = marker.id === selectedId;
        if (marker.category === "weapon") {
          return (
            <WeaponPulseMarker
              key={marker.id}
              marker={marker}
              selected={isSel}
              onSelect={() => onSelect(marker.id)}
            />
          );
        }
        if (marker.category === "person") {
          return (
            <PersonMarker
              key={marker.id}
              marker={marker}
              selected={isSel}
              onSelect={() => onSelect(marker.id)}
            />
          );
        }
        return (
          <GenericObjectMarker
            key={marker.id}
            marker={marker}
            selected={isSel}
            onSelect={() => onSelect(marker.id)}
          />
        );
      })}
    </>
  );
}

interface CrimeScene3DProps {
  results: Result[];
  canRunScene3D?: boolean;
  onRunScene3D?: () => Promise<void>;
  busy?: boolean;
}

export default function CrimeScene3D({
  results,
  canRunScene3D = false,
  onRunScene3D,
  busy = false,
}: CrimeScene3DProps) {
  const markers = useMemo(() => extractSceneMarkers(results), [results]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [preset, setPreset] = useState<CameraPreset>("tactical");

  const weaponCount = markers.filter((m) => m.category === "weapon").length;
  const selectedMarker =
    markers.find((m) => m.id === selectedId) ?? markers[0] ?? null;

  useEffect(() => {
    if (markers.length && !selectedId) {
      const firstWeapon = markers.find((m) => m.category === "weapon");
      setSelectedId(firstWeapon?.id ?? markers[0].id);
    }
  }, [markers, selectedId]);

  return (
    <section id="section-scene3d" className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <span className="label text-cyan-400">
            04 · Spatial Telemetry &amp; Layout
          </span>
          <h2 className="mt-1 text-xl font-bold text-slate-100">
            Interactive 3D Crime Scene Reconstruction
          </h2>
          <p className="text-xs text-slate-400">
            Three.js tactical viewport reconstructing detected weapons,
            persons of interest, and camera sightlines from monocular spatial
            estimates.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {weaponCount > 0 && (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-red-500/45 bg-red-500/15 px-3 py-1 font-mono text-[11px] font-semibold text-red-300">
              <ShieldAlert className="h-3.5 w-3.5 animate-pulse" />
              {weaponCount} Weapon Marker{weaponCount === 1 ? "" : "s"} Active
            </span>
          )}
          {canRunScene3D && onRunScene3D && (
            <button
              type="button"
              disabled={busy}
              onClick={() => void onRunScene3D()}
              className="btn-ghost !py-1.5 !text-xs"
            >
              <Box className="h-3.5 w-3.5 text-cyan-300" />
              {busy ? "Reconstructing…" : "Run 3D Layout"}
            </button>
          )}
        </div>
      </div>

      {!markers.length ? (
        <div className="panel flex flex-col items-center justify-center gap-3 p-10 text-center">
          <div className="grid h-12 w-12 place-items-center rounded-2xl border border-cyan-400/25 bg-cyan-500/10 text-cyan-300">
            <Radar className="h-6 w-6" />
          </div>
          <div>
            <p className="text-sm font-semibold text-slate-200">
              3D Viewport Standby — No Spatial Detections Yet
            </p>
            <p className="mt-1 max-w-md text-xs text-slate-400">
              Run <span className="font-mono text-cyan-300">video_scan</span>,{" "}
              <span className="font-mono text-cyan-300">scene_3d</span>, or{" "}
              <span className="font-mono text-cyan-300">image_verify</span> on
              visual evidence to automatically project detected objects and
              weapons into this interactive 3D tactical grid.
            </p>
          </div>
        </div>
      ) : (
        <motion.div
          initial={{ opacity: 0, y: 14 }}
          animate={{ opacity: 1, y: 0 }}
          className="overflow-hidden rounded-2xl border border-cyan-400/25 bg-[#090D16] shadow-2xl"
        >
          {/* Camera Preset Bar */}
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-400/15 bg-[#0F172A]/90 px-4 py-2.5">
            <div className="flex flex-wrap items-center gap-1.5">
              {(
                [
                  ["tactical", "Tactical Orbit", Maximize2],
                  ["top", "Top-Down Tactical View", Radar],
                  ["witness", "Eye-Level Witness View", Eye],
                  ["weapon", "Weapon Focus", Crosshair],
                ] as const
              ).map(([key, label, Icon]) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => setPreset(key)}
                  className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-medium transition ${
                    preset === key
                      ? "border-cyan-400/60 bg-cyan-500/20 text-cyan-200"
                      : "border-slate-400/15 bg-slate-800/50 text-slate-300 hover:border-cyan-400/35"
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" />
                  {label}
                </button>
              ))}
            </div>

            <button
              type="button"
              onClick={() => setPreset("tactical")}
              className="inline-flex items-center gap-1 font-mono text-[10.5px] text-slate-400 hover:text-cyan-300"
            >
              <RotateCcw className="h-3 w-3" />
              Reset View
            </button>
          </div>

          <div className="grid lg:grid-cols-[1fr_290px]">
            {/* 3D WebGL Canvas */}
            <div className="relative h-[430px] w-full">
              <SceneErrorBoundary
                fallback={
                  <div className="flex h-full items-center justify-center tactical-grid-bg text-xs text-slate-400">
                    WebGL viewport unavailable in this browser context.
                  </div>
                }
              >
                <Suspense
                  fallback={
                    <div className="flex h-full items-center justify-center text-xs text-cyan-300">
                      Initializing 3D Crime Scene…
                    </div>
                  }
                >
                  <Canvas
                    dpr={[1, 1.75]}
                    camera={{ position: [5.4, 4.4, -2.2], fov: 48 }}
                  >
                    <CrimeSceneStage
                      markers={markers}
                      selectedId={selectedMarker?.id ?? null}
                      onSelect={setSelectedId}
                      preset={preset}
                    />
                  </Canvas>
                </Suspense>
              </SceneErrorBoundary>

              {/* Bottom-left HUD overlay */}
              <div className="pointer-events-none absolute bottom-3 left-3 rounded-lg border border-slate-400/20 bg-[#090D16]/85 px-3 py-1.5 font-mono text-[10px] text-slate-400 backdrop-blur-md">
                Drag to orbit · Scroll to zoom · Right-drag to pan · Click pins
                to inspect
              </div>
            </div>

            {/* Right Pin Telemetry Inspector */}
            <div className="flex flex-col justify-between border-t border-slate-400/15 bg-[#0F172A]/80 p-4 lg:border-l lg:border-t-0">
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <span className="label text-cyan-400">
                    3D Evidence Pins ({markers.length})
                  </span>
                  <Focus className="h-3.5 w-3.5 text-cyan-400" />
                </div>

                {selectedMarker && (
                  <div
                    className={`rounded-xl border p-3 ${
                      selectedMarker.category === "weapon"
                        ? "border-red-500/45 bg-red-500/10"
                        : "border-cyan-400/35 bg-cyan-500/10"
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-bold uppercase text-white">
                        {selectedMarker.label}
                      </span>
                      <span className="font-mono text-[10.5px] text-cyan-300">
                        {typeof selectedMarker.confidence === "number"
                          ? `${(selectedMarker.confidence * 100).toFixed(1)}%`
                          : "ESTIMATED"}
                      </span>
                    </div>
                    <dl className="mt-2 grid grid-cols-2 gap-1 font-mono text-[10.5px]">
                      <dt className="text-slate-400">Coords (X,Y,Z)</dt>
                      <dd className="text-right text-slate-200">
                        [{selectedMarker.position.join(", ")}]m
                      </dd>
                      <dt className="text-slate-400">Range from Cam</dt>
                      <dd className="text-right text-emerald-300">
                        {Math.hypot(
                          selectedMarker.position[0],
                          selectedMarker.position[2],
                        ).toFixed(2)}
                        m
                      </dd>
                      <dt className="text-slate-400">Source</dt>
                      <dd className="text-right text-slate-300">
                        {selectedMarker.source}
                      </dd>
                    </dl>
                  </div>
                )}

                <div className="max-h-[210px] space-y-1.5 overflow-y-auto pr-1">
                  {markers.map((m) => (
                    <button
                      key={m.id}
                      type="button"
                      onClick={() => setSelectedId(m.id)}
                      className={`flex w-full items-center justify-between rounded-lg border px-2.5 py-1.5 text-left text-xs transition ${
                        selectedMarker?.id === m.id
                          ? "border-cyan-400/50 bg-cyan-500/15 text-white"
                          : "border-slate-400/15 bg-[#090D16]/60 text-slate-300 hover:border-slate-400/35"
                      }`}
                    >
                      <span className="flex items-center gap-2 truncate">
                        <span
                          className={`h-2 w-2 rounded-full ${
                            m.category === "weapon"
                              ? "bg-red-500"
                              : m.category === "person"
                                ? "bg-cyan-400"
                                : "bg-emerald-400"
                          }`}
                        />
                        <span className="truncate capitalize">{m.label}</span>
                      </span>
                      <span className="font-mono text-[10px] text-slate-400">
                        {m.position[2].toFixed(1)}m
                      </span>
                    </button>
                  ))}
                </div>
              </div>

              <p className="mt-3 border-t border-slate-400/15 pt-2.5 text-[10.5px] leading-relaxed text-amber-300/90">
                Heuristic monocular layout (assumed 1.6m camera, 60° FOV) —
                investigative orientation only, not photogrammetric metrology.
              </p>
            </div>
          </div>
        </motion.div>
      )}
    </section>
  );
}
