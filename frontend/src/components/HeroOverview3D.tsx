import { Component, Suspense, useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { Canvas, useFrame } from "@react-three/fiber";
import { Float, Line, Sphere } from "@react-three/drei";
import * as THREE from "three";
import { motion } from "framer-motion";
import {
  Activity,
  ArrowDownRight,
  Box,
  Cpu,
  FileCheck2,
  Fingerprint,
  Mic,
  ShieldCheck,
  Sparkles,
  Swords,
} from "lucide-react";
import { api } from "../api/client";
import type { DeploymentInfo, HealthOut, SystemModel } from "../api/types";

class WebGLErrorBoundary extends Component<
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

function ForensicNeuralGlobe({
  pointer,
}: {
  pointer: React.MutableRefObject<{ x: number; y: number }>;
}) {
  const groupRef = useRef<THREE.Group>(null);
  const ringRef1 = useRef<THREE.Mesh>(null);
  const ringRef2 = useRef<THREE.Mesh>(null);
  const scanLineRef = useRef<THREE.Mesh>(null);

  const nodePoints = useMemo(() => {
    const pts: THREE.Vector3[] = [];
    const count = 28;
    for (let i = 0; i < count; i++) {
      const phi = Math.acos(1 - (2 * (i + 0.5)) / count);
      const theta = Math.PI * (1 + Math.sqrt(5)) * i;
      const r = 1.48;
      pts.push(
        new THREE.Vector3(
          r * Math.sin(phi) * Math.cos(theta),
          r * Math.cos(phi),
          r * Math.sin(phi) * Math.sin(theta),
        ),
      );
    }
    return pts;
  }, []);

  const gridLines = useMemo(() => {
    const lines: [number, number, number][][] = [];
    const size = 6;
    const step = 0.75;
    for (let i = -size; i <= size; i += step) {
      lines.push([
        [i, -1.85, -size],
        [i, -1.85, size],
      ]);
      lines.push([
        [-size, -1.85, i],
        [size, -1.85, i],
      ]);
    }
    return lines;
  }, []);

  useFrame((state, delta) => {
    const t = state.clock.getElapsedTime();
    if (groupRef.current) {
      groupRef.current.rotation.y += delta * 0.22;
      const targetX = pointer.current.y * 0.24;
      const targetZ = -pointer.current.x * 0.18;
      groupRef.current.rotation.x = THREE.MathUtils.lerp(
        groupRef.current.rotation.x,
        targetX,
        0.05,
      );
      groupRef.current.rotation.z = THREE.MathUtils.lerp(
        groupRef.current.rotation.z,
        targetZ,
        0.05,
      );
    }
    if (ringRef1.current) {
      ringRef1.current.rotation.z = t * 0.35;
      ringRef1.current.rotation.x = Math.PI / 3 + Math.sin(t * 0.4) * 0.12;
    }
    if (ringRef2.current) {
      ringRef2.current.rotation.z = -t * 0.28;
      ringRef2.current.rotation.y = Math.PI / 4;
    }
    if (scanLineRef.current) {
      scanLineRef.current.position.y = Math.sin(t * 1.4) * 1.35;
    }
  });

  return (
    <>
      <ambientLight intensity={0.45} />
      <pointLight position={[4, 4, 4]} intensity={2.2} color="#06B6D4" />
      <pointLight position={[-4, -2, 3]} intensity={1.4} color="#10B981" />

      {/* Holographic floor grid */}
      <group position={[0, -0.35, 0]} rotation={[0.18, 0, 0]}>
        {gridLines.map((pts, idx) => (
          <Line
            key={idx}
            points={pts}
            color="#06B6D4"
            transparent
            opacity={0.14}
            lineWidth={0.8}
          />
        ))}
      </group>

      <Float speed={1.6} rotationIntensity={0.12} floatIntensity={0.35}>
        <group ref={groupRef}>
          {/* Outer wireframe icosahedron scanner */}
          <mesh>
            <icosahedronGeometry args={[1.45, 2]} />
            <meshBasicMaterial
              color="#06B6D4"
              wireframe
              transparent
              opacity={0.28}
            />
          </mesh>

          {/* Inner emerald neural core */}
          <mesh>
            <icosahedronGeometry args={[0.92, 1]} />
            <meshStandardMaterial
              color="#10B981"
              emissive="#06B6D4"
              emissiveIntensity={0.55}
              wireframe
              transparent
              opacity={0.5}
            />
          </mesh>

          {/* Solid translucent core */}
          <Sphere args={[0.58, 24, 24]}>
            <meshStandardMaterial
              color="#083344"
              emissive="#06B6D4"
              emissiveIntensity={0.35}
              transparent
              opacity={0.45}
              roughness={0.2}
              metalness={0.7}
            />
          </Sphere>

          {/* Telemetry nodes */}
          {nodePoints.map((pt, idx) => (
            <mesh key={idx} position={pt}>
              <sphereGeometry args={[idx % 5 === 0 ? 0.045 : 0.025, 8, 8]} />
              <meshBasicMaterial
                color={idx % 7 === 0 ? "#EF4444" : idx % 3 === 0 ? "#10B981" : "#22D3EE"}
              />
            </mesh>
          ))}

          {/* Orbital scanner rings */}
          <mesh ref={ringRef1}>
            <torusGeometry args={[1.9, 0.014, 12, 72]} />
            <meshBasicMaterial color="#06B6D4" transparent opacity={0.45} />
          </mesh>
          <mesh ref={ringRef2}>
            <torusGeometry args={[2.15, 0.01, 12, 72]} />
            <meshBasicMaterial color="#10B981" transparent opacity={0.3} />
          </mesh>

          {/* Sweeping laser equator */}
          <mesh ref={scanLineRef} rotation={[Math.PI / 2, 0, 0]}>
            <torusGeometry args={[1.52, 0.012, 8, 64]} />
            <meshBasicMaterial color="#22D3EE" transparent opacity={0.75} />
          </mesh>
        </group>
      </Float>
    </>
  );
}

interface HeroOverview3DProps {
  onStartAnalysis: () => void;
  activeCaseNumber?: string;
}

const CAPABILITIES = [
  {
    icon: ShieldCheck,
    title: "Visual & Audio Deepfake",
    desc: "ViT synthetic classifier, ELA residue, and Whisper + spectral screening",
    color: "text-cyan-300 border-cyan-400/30 bg-cyan-500/10",
  },
  {
    icon: Fingerprint,
    title: "Biometric Verification",
    desc: "ArcFace R50 & ECAPA-TDNN 1:1 suspect verification telemetry",
    color: "text-emerald-300 border-emerald-400/30 bg-emerald-500/10",
  },
  {
    icon: Swords,
    title: "Weapon & Anomaly Scan",
    desc: "YOLOv8n + weapons-v1 frame screening with flagged timestamp alerts",
    color: "text-red-300 border-red-400/30 bg-red-500/10",
  },
  {
    icon: Box,
    title: "3D Scene Reconstruction",
    desc: "Interactive Three.js spatial layout with tactical camera presets",
    color: "text-amber-300 border-amber-400/30 bg-amber-500/10",
  },
  {
    icon: Mic,
    title: "Grounded AI Copilot",
    desc: "Local Qwen2.5 forensic Q&A strictly grounded in case evidence",
    color: "text-sky-300 border-sky-400/30 bg-sky-500/10",
  },
  {
    icon: FileCheck2,
    title: "Court-Ready PDF Dossier",
    desc: "Hash-stamped chain-of-custody PDF report with SHA-256 verification",
    color: "text-cyan-200 border-slate-400/25 bg-slate-800/60",
  },
];

const HIGHLIGHT_PIPELINES = [
  { label: "ResNet-50 / ArcFace", match: /arcface/i },
  { label: "RetinaFace / SCRFD", match: /face|image_verify/i },
  { label: "ViT Deepfake", match: /synthetic-image/i },
  { label: "Whisper + Spectral", match: /whisper/i },
  { label: "YOLOv8 Weapon & 3D", match: /yolov8/i },
  { label: "Qwen2.5 Copilot", match: /qwen/i },
];

export default function HeroOverview3D({
  onStartAnalysis,
  activeCaseNumber,
}: HeroOverview3DProps) {
  const [health, setHealth] = useState<HealthOut | null>(null);
  const [models, setModels] = useState<SystemModel[]>([]);
  const [deployment, setDeployment] = useState<DeploymentInfo | null>(null);
  const [telemetryError, setTelemetryError] = useState(false);

  const pointer = useRef({ x: 0, y: 0 });

  useEffect(() => {
    let active = true;
    Promise.allSettled([api.health(), api.models(), api.deployment()]).then(
      ([hRes, mRes, dRes]) => {
        if (!active) return;
        if (hRes.status === "fulfilled") setHealth(hRes.value);
        else setTelemetryError(true);
        if (mRes.status === "fulfilled") setModels(mRes.value);
        if (dRes.status === "fulfilled") setDeployment(dRes.value);
      },
    );
    return () => {
      active = false;
    };
  }, []);

  const handleMouseMove = (event: React.MouseEvent<HTMLElement>) => {
    const rect = event.currentTarget.getBoundingClientRect();
    pointer.current.x = ((event.clientX - rect.left) / rect.width) * 2 - 1;
    pointer.current.y = ((event.clientY - rect.top) / rect.height) * 2 - 1;
  };

  const online = health ? health.status === "ok" : !telemetryError;

  return (
    <section
      id="section-overview"
      onMouseMove={handleMouseMove}
      className="relative overflow-hidden rounded-2xl border border-slate-400/15 bg-[#0F172A]/85 shadow-2xl"
    >
      {/* Subtle 3D Ambient Canvas Background */}
      <div className="pointer-events-none absolute inset-0 opacity-85">
        <WebGLErrorBoundary
          fallback={
            <div className="h-full w-full tactical-grid-bg opacity-50" />
          }
        >
          <Suspense fallback={<div className="h-full w-full tactical-grid-bg" />}>
            <Canvas
              dpr={[1, 1.5]}
              camera={{ position: [0, 0.35, 5.2], fov: 44 }}
              gl={{ antialias: true, alpha: true, powerPreference: "high-performance" }}
            >
              <ForensicNeuralGlobe pointer={pointer} />
            </Canvas>
          </Suspense>
        </WebGLErrorBoundary>
      </div>

      {/* Gradient readability scrim */}
      <div className="pointer-events-none absolute inset-0 bg-gradient-to-r from-[#090D16]/95 via-[#090D16]/75 to-[#090D16]/35" />

      <div className="relative z-10 space-y-6 p-5 sm:p-7">
        {/* Model Initialization Status Header */}
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-400/15 bg-[#090D16]/75 px-4 py-2.5 backdrop-blur-md">
          <div className="flex flex-wrap items-center gap-3">
            <span
              className={`inline-flex items-center gap-2 rounded-full border px-2.5 py-0.5 font-mono text-[11px] font-semibold ${
                online
                  ? "border-emerald-400/40 bg-emerald-500/15 text-emerald-300"
                  : "border-amber-400/40 bg-amber-500/15 text-amber-300"
              }`}
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  online ? "animate-pulse bg-emerald-400" : "bg-amber-400"
                }`}
              />
              {online ? "AI ENGINE ONLINE" : "ENGINE DEGRADED"}
            </span>

            <span className="flex items-center gap-1.5 font-mono text-[11px] text-cyan-300">
              <Cpu className="h-3.5 w-3.5" />
              {models.length || 11} Pipelines Loaded
            </span>

            {deployment && (
              <span className="hidden items-center gap-1.5 font-mono text-[11px] text-slate-400 md:inline-flex">
                <Activity className="h-3.5 w-3.5 text-cyan-400" />
                Queue {deployment.queue_depth}/{deployment.queue_capacity} ·{" "}
                {deployment.active_workers} worker(s) · {deployment.mode}
              </span>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {HIGHLIGHT_PIPELINES.map((pipe) => {
              const matched = models.some(
                (m) => pipe.match.test(m.name) || pipe.match.test(m.module),
              );
              return (
                <span
                  key={pipe.label}
                  className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 font-mono text-[10px] ${
                    matched || !models.length
                      ? "border-cyan-400/25 bg-cyan-500/10 text-cyan-200"
                      : "border-slate-600/30 bg-slate-800/40 text-slate-500"
                  }`}
                >
                  <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
                  {pipe.label}
                </span>
              );
            })}
          </div>
        </div>

        {/* Hero Overview Content */}
        <div className="grid items-center gap-6 lg:grid-cols-[1.35fr_0.9fr]">
          <motion.div
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.45 }}
            className="space-y-4"
          >
            <div className="inline-flex items-center gap-2 rounded-full border border-cyan-400/35 bg-cyan-500/10 px-3 py-1 font-mono text-[11px] text-cyan-300">
              <Sparkles className="h-3.5 w-3.5" />
              MULTIMODAL FORENSIC COMMAND CENTER
              {activeCaseNumber && (
                <span className="ml-1 border-l border-cyan-400/30 pl-2 text-emerald-300">
                  {activeCaseNumber}
                </span>
              )}
            </div>

            <h1 className="text-2xl font-bold tracking-tight text-white sm:text-3xl lg:text-4xl">
              Autonomous Multimodal Evidence Screening &{" "}
              <span className="bg-gradient-to-r from-cyan-300 via-cyan-400 to-emerald-300 bg-clip-text text-transparent">
                3D Scene Telemetry
              </span>
            </h1>

            <p className="max-w-2xl text-sm leading-relaxed text-slate-300">
              Crime Vision AI unifies offline deepfake detection, 1:1 biometric
              face and voice verification, weapon &amp; anomaly scanning,
              interactive 3D crime scene reconstruction, and hash-stamped PDF
              dossiers into a single chain-of-custody workspace.
            </p>

            <div className="flex flex-wrap items-center gap-3 pt-1">
              <motion.button
                whileHover={{ scale: 1.03 }}
                whileTap={{ scale: 0.98 }}
                onClick={onStartAnalysis}
                className="group inline-flex items-center gap-2.5 rounded-xl bg-gradient-to-r from-cyan-500 to-cyan-400 px-5 py-3 text-sm font-bold text-slate-950 shadow-[0_0_30px_rgba(6,182,212,0.35)] transition hover:shadow-[0_0_40px_rgba(6,182,212,0.55)]"
              >
                Start Live Analysis
                <ArrowDownRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5 group-hover:translate-y-0.5" />
              </motion.button>

              {health && (
                <div className="rounded-xl border border-slate-400/15 bg-[#090D16]/70 px-3.5 py-2 font-mono text-[11px] text-slate-400">
                  v{health.version} · mode:{" "}
                  <span className="text-cyan-300">{health.demo_mode}</span> ·
                  vault:{" "}
                  <span
                    className={
                      health.vault_writable
                        ? "text-emerald-300"
                        : "text-red-300"
                    }
                  >
                    {health.vault_writable ? "LOCKED-RW" : "READONLY"}
                  </span>
                </div>
              )}
            </div>
          </motion.div>

          {/* Capabilities Matrix */}
          <motion.div
            initial={{ opacity: 0, x: 18 }}
            animate={{ opacity: 1, x: 0 }}
            transition={{ duration: 0.5, delay: 0.1 }}
            className="grid gap-2.5 sm:grid-cols-2"
          >
            {CAPABILITIES.map((cap, idx) => {
              const Icon = cap.icon;
              return (
                <motion.div
                  key={cap.title}
                  initial={{ opacity: 0, y: 10 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ delay: 0.08 * idx }}
                  className="rounded-xl border border-slate-400/15 bg-[#1E293B]/65 p-3 backdrop-blur-md transition hover:border-cyan-400/40"
                >
                  <div className="flex items-center gap-2">
                    <span
                      className={`grid h-7 w-7 place-items-center rounded-lg border ${cap.color}`}
                    >
                      <Icon className="h-3.5 w-3.5" />
                    </span>
                    <h3 className="text-xs font-semibold text-slate-100">
                      {cap.title}
                    </h3>
                  </div>
                  <p className="mt-1.5 text-[11px] leading-relaxed text-slate-400">
                    {cap.desc}
                  </p>
                </motion.div>
              );
            })}
          </motion.div>
        </div>
      </div>
    </section>
  );
}
