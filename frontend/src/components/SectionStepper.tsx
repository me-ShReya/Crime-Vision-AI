import { motion } from "framer-motion";
import {
  Box,
  ChevronLeft,
  ChevronRight,
  FileCheck2,
  Radar,
  ScanSearch,
  UserCheck,
} from "lucide-react";

export type SectionId =
  | "overview"
  | "analysis"
  | "suspect"
  | "scene3d"
  | "report";

export interface StepItem {
  id: SectionId;
  label: string;
  shortLabel: string;
  icon: typeof Radar;
}

export const WORKFLOW_STEPS: StepItem[] = [
  { id: "overview", label: "Overview", shortLabel: "Overview", icon: Radar },
  { id: "analysis", label: "Live Analysis", shortLabel: "Analysis", icon: ScanSearch },
  { id: "suspect", label: "Suspect Match", shortLabel: "Suspect", icon: UserCheck },
  { id: "scene3d", label: "3D Crime Scene", shortLabel: "3D Scene", icon: Box },
  { id: "report", label: "Forensic Report", shortLabel: "Report", icon: FileCheck2 },
];

interface SectionStepperProps {
  activeSection: SectionId;
  onSelectSection: (id: SectionId) => void;
}

export default function SectionStepper({
  activeSection,
  onSelectSection,
}: SectionStepperProps) {
  const activeIndex = WORKFLOW_STEPS.findIndex((s) => s.id === activeSection);

  const stepBy = (delta: number) => {
    const nextIndex = Math.max(
      0,
      Math.min(WORKFLOW_STEPS.length - 1, activeIndex + delta),
    );
    onSelectSection(WORKFLOW_STEPS[nextIndex].id);
  };

  return (
    <div className="sticky top-[57px] z-20 border-b border-slate-400/15 bg-[#090D16]/85 px-3 py-2 backdrop-blur-xl">
      <div className="mx-auto flex max-w-[1380px] items-center justify-between gap-2">
        <div className="flex flex-1 items-center gap-1 overflow-x-auto py-0.5">
          {WORKFLOW_STEPS.map((step, index) => {
            const Icon = step.icon;
            const isActive = step.id === activeSection;
            return (
              <button
                key={step.id}
                type="button"
                onClick={() => onSelectSection(step.id)}
                className={`relative flex shrink-0 items-center gap-2 rounded-lg px-3 py-1.5 text-xs font-medium transition-colors ${
                  isActive
                    ? "text-cyan-100"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {isActive && (
                  <motion.span
                    layoutId="stepper-active-pill"
                    transition={{ type: "spring", stiffness: 360, damping: 30 }}
                    className="absolute inset-0 rounded-lg border border-cyan-400/45 bg-cyan-500/15 shadow-[0_0_18px_rgba(6,182,212,0.18)]"
                  />
                )}
                <span className="relative z-10 flex items-center gap-1.5">
                  <span className="font-mono text-[10px] text-cyan-400/80">
                    0{index + 1}
                  </span>
                  <Icon
                    className={`h-3.5 w-3.5 ${
                      isActive ? "text-cyan-300" : "text-slate-500"
                    }`}
                  />
                  <span className="hidden md:inline">{step.label}</span>
                  <span className="md:hidden">{step.shortLabel}</span>
                </span>
              </button>
            );
          })}
        </div>

        {/* Slideshow Prev / Next Controls */}
        <div className="hidden items-center gap-1 sm:flex">
          <button
            type="button"
            disabled={activeIndex <= 0}
            onClick={() => stepBy(-1)}
            title="Previous section"
            className="rounded-lg border border-slate-400/15 bg-slate-800/60 p-1.5 text-slate-300 transition hover:border-cyan-400/40 hover:text-cyan-200 disabled:opacity-30"
          >
            <ChevronLeft className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            disabled={activeIndex >= WORKFLOW_STEPS.length - 1}
            onClick={() => stepBy(1)}
            title="Next section"
            className="rounded-lg border border-slate-400/15 bg-slate-800/60 p-1.5 text-slate-300 transition hover:border-cyan-400/40 hover:text-cyan-200 disabled:opacity-30"
          >
            <ChevronRight className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>
    </div>
  );
}
