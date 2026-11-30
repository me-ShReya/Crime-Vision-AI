import { useCallback } from "react";
import { api } from "../api/client";
import type { Artifact, Result } from "../api/types";
import { MODULE_LABELS } from "../api/types";
import { useAuthedBlob } from "../hooks/useAuthedBlob";
import ConfidenceBar from "./ConfidenceBar";
import OverlaySlider from "./OverlaySlider";
import ProvenanceChip from "./ProvenanceChip";
import ReviewControls from "./ReviewControls";

function toneFor(label: string | null): string {
  if (!label) return "border-white/15 bg-white/5 text-slate-300";
  if (/IDENTITY_NOT_VERIFIED|IDENTITY_INCONCLUSIVE/.test(label)) {
    return "border-danger/50 bg-danger/10 text-red-300";
  }
  if (/IDENTITY_VERIFIED/.test(label)) {
    return "border-ok/40 bg-ok/10 text-emerald-300";
  }
  if (/SYNTHETIC|ANOMALY|OBJECT_OF_INTEREST|INCONCLUSIVE|INSUFFICIENT/.test(label)) {
    return "border-danger/50 bg-danger/10 text-red-300";
  }
  if (/NO_|TRANSCRIBED|DETECTED/.test(label)) {
    return "border-ok/40 bg-ok/10 text-emerald-300";
  }
  return "border-accent/40 bg-accent/10 text-accent-soft";
}

function ArtifactImage({
  evidenceId,
  artifact,
}: {
  evidenceId: number;
  artifact: Artifact;
}) {
  const loader = useCallback(
    () => api.artifactBlob(evidenceId, artifact.name),
    [evidenceId, artifact.name],
  );
  const { url, error } = useAuthedBlob(loader);

  return (
    <figure className="overflow-hidden rounded-md border border-white/10 bg-black/40">
      {url ? (
        <img src={url} alt={artifact.label} className="block w-full" />
      ) : (
        <div className="flex h-28 items-center justify-center text-[11px] text-slate-500">
          {error ?? "loading…"}
        </div>
      )}
      <figcaption className="px-2 py-1.5 text-[10.5px] text-slate-400">
        {artifact.label}
      </figcaption>
    </figure>
  );
}

function ElaCompare({ evidenceId, artifact }: { evidenceId: number; artifact: Artifact }) {
  const originalLoader = useCallback(
    () => api.evidenceBlob(evidenceId),
    [evidenceId],
  );
  const elaLoader = useCallback(
    () => api.artifactBlob(evidenceId, artifact.name),
    [evidenceId, artifact.name],
  );
  const original = useAuthedBlob(originalLoader);
  const ela = useAuthedBlob(elaLoader);

  if (!original.url || !ela.url) {
    return (
      <div className="flex h-40 items-center justify-center rounded-md border border-white/10 text-[11px] text-slate-500">
        {original.error ?? ela.error ?? "loading comparison…"}
      </div>
    );
  }
  return <OverlaySlider before={original.url} after={ela.url} />;
}

function Distribution({
  title,
  values,
}: {
  title: string;
  values: Record<string, number>;
}) {
  const entries = Object.entries(values).sort((a, b) => b[1] - a[1]);
  return (
    <div>
      <p className="label mb-1">{title}</p>
      <div className="space-y-1">
        {entries.map(([name, value]) => (
          <div key={name} className="flex items-center gap-2">
            <span className="w-28 shrink-0 text-[11.5px] capitalize text-slate-400">
              {name.replaceAll("_", " ")}
            </span>
            <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-white/10">
              <div
                className="h-full rounded-full bg-accent"
                style={{ width: `${Math.max(2, value * 100)}%` }}
              />
            </div>
            <span className="w-10 text-right font-mono text-[10.5px] text-slate-400">
              {(value * 100).toFixed(0)}%
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

function OutputDetails({ result }: { result: Result }) {
  const output = result.metrics.outputs;

  if (result.module_name === "face_match") {
    return (
      <div className="flex items-center gap-4 rounded-md border border-white/10 bg-white/[0.02] px-3 py-2">
        <div>
          <p className="label">Cosine similarity</p>
          <p className="font-mono text-xl text-slate-100">
            {typeof output.cosine === "number" ? output.cosine.toFixed(3) : "n/a"}
          </p>
        </div>
        <div className="text-[11px] leading-relaxed text-slate-500">
          <p>
            match ≥ {output.thresholds?.match ?? "—"} · inconclusive ≥{" "}
            {output.thresholds?.inconclusive ?? "—"}
          </p>
          <p>Similarity is not identity.</p>
        </div>
      </div>
    );
  }

  if (result.module_name === "identity_match") {
    const analyses = output.analyses ?? {};
    const profile = output.profile;
    return (
      <div className="space-y-2">
        <div className="flex flex-wrap gap-2">
          {Object.entries(analyses).map(([channel, analysis]) => (
            <span
              key={channel}
              className="chip border-white/10 bg-white/5 text-slate-300"
            >
              {channel}
              <span className="font-mono text-slate-200">
                {typeof analysis.score === "number"
                  ? analysis.score.toFixed(3)
                  : "n/a"}
              </span>
              <span className="text-slate-500">{analysis.status ?? "—"}</span>
            </span>
          ))}
        </div>
        {profile ? (
          <div className="rounded-md border border-amber-400/30 bg-amber-400/5 px-3 py-2">
            <p className="label">Enrolled demo profile</p>
            <p className="text-sm text-slate-100">{profile.display_name}</p>
            {Object.entries(profile.details ?? {}).length ? (
              <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-[11.5px] text-slate-400">
                {Object.entries(profile.details ?? {}).map(([key, value]) => (
                  <div key={key} className="contents">
                    <dt className="text-slate-500">{key}</dt>
                    <dd>{String(value)}</dd>
                  </div>
                ))}
              </dl>
            ) : null}
            <p className="mt-1 text-[10.5px] text-amber-300/80">
              {profile.disclaimer}
            </p>
          </div>
        ) : (
          <p className="text-[11.5px] text-slate-500">
            Identity not verified — no profile released.
          </p>
        )}
      </div>
    );
  }

  if (result.module_name === "video_scan") {
    const classes = output.classes ?? {};
    return (
      <div className="space-y-2">
        <div className="flex flex-wrap gap-1.5">
          {Object.entries(classes).length ? (
            Object.entries(classes).map(([name, count]) => (
              <span key={name} className="chip border-white/10 bg-white/5 text-slate-300">
                {name}
                <span className="font-mono text-slate-500">×{count}</span>
              </span>
            ))
          ) : (
            <span className="text-[12px] text-slate-500">No objects above threshold.</span>
          )}
        </div>
        {output.flagged_frames?.length ? (
          <p className="text-[11.5px] text-amber-300">
            {output.flagged_frames.length} frame(s) flagged:{" "}
            {output.flagged_frames
              .slice(0, 3)
              .map((frame) => `${frame.cls} @ ${frame.t}s`)
              .join(", ")}
          </p>
        ) : null}
        <p className="text-[11px] text-slate-500">
          {output.frames_sampled ?? 0} frames sampled from{" "}
          {output.duration_s?.toFixed(1) ?? "?"}s.
        </p>
      </div>
    );
  }

  if (result.module_name === "audio_scan") {
    return (
      <div className="space-y-2">
        <div className="flex flex-wrap items-center gap-3 text-[11.5px] text-slate-400">
          <span>
            language <span className="font-mono text-slate-200">{output.language}</span>
          </span>
          <span>
            duration{" "}
            <span className="font-mono text-slate-200">{output.duration_s?.toFixed(1)}s</span>
          </span>
          <span>
            synthetic suspicion{" "}
            <span className="font-mono text-amber-300">
              {((output.synthetic_suspicion ?? 0) * 100).toFixed(0)}%
            </span>
          </span>
        </div>
        {output.transcript && (
          <details className="rounded-md border border-white/10 bg-black/20 px-3 py-2">
            <summary className="cursor-pointer text-[11.5px] text-slate-400">
              Transcript ({output.segments?.length ?? 0} segments)
            </summary>
            <div className="mt-2 max-h-48 space-y-1.5 overflow-auto pr-2">
              {output.segments?.map((segment, index) => (
                <p key={index} className="text-[12px] leading-relaxed text-slate-300">
                  <span className="mr-2 font-mono text-[10.5px] text-accent-soft">
                    {segment.start.toFixed(1)}s
                  </span>
                  {segment.text}
                </p>
              ))}
            </div>
          </details>
        )}
      </div>
    );
  }

  if (result.module_name === "scene_describe") {
    return (
      <div className="space-y-2">
        <p className="text-[12px] text-slate-300">{String(output.summary ?? "")}</p>
        <details className="rounded-md border border-white/10 bg-black/20 px-3 py-2">
          <summary className="cursor-pointer text-[11.5px] text-slate-400">
            Captions ({output.captions?.length ?? 0})
          </summary>
          <div className="mt-2 max-h-48 space-y-1 overflow-auto">
            {output.captions?.map((caption, index) => (
              <p key={index} className="text-[11.5px] text-slate-300">
                <span className="mr-2 font-mono text-[10.5px] text-accent-soft">
                  {caption.t.toFixed(1)}s
                </span>
                {caption.caption}
              </p>
            ))}
          </div>
        </details>
      </div>
    );
  }

  if (result.module_name === "scene_3d") {
    return (
      <div className="space-y-2 text-[11.5px] text-slate-400">
        <p>
          {String(output.object_count ?? 0)} estimated object(s) across{" "}
          {String(output.frames_sampled ?? 0)} frame(s).
        </p>
        <div className="flex flex-wrap gap-1.5">
          {output.objects?.slice(0, 8).map((object, index) => (
            <span key={index} className="chip border-white/10 bg-white/5 text-slate-300">
              {object.class} @ {object.position_m[2]}m
            </span>
          ))}
        </div>
        <p className="text-[10.5px] text-amber-300">Heuristic layout — not a measurement.</p>
      </div>
    );
  }

  if (result.module_name === "text_scan" || result.module_name === "evidence_fusion") {
    const narrative =
      result.module_name === "text_scan" ? output.summary : output.brief;
    return (
      <div className="space-y-2">
        <p className="text-[12px] leading-relaxed text-slate-300">{String(narrative ?? "")}</p>
        {Array.isArray(output.correlations) && output.correlations.length ? (
          <p className="text-[11px] text-amber-300">
            {output.correlations.length} candidate link(s) — review required.
          </p>
        ) : null}
      </div>
    );
  }

  if (result.module_name === "forensic_timeline") {
    return (
      <div className="space-y-2 text-[11.5px] text-slate-400">
        <p>
          {String(output.events_count ?? 0)} event(s) ·{" "}
          {String(output.correlations_count ?? 0)} candidate link(s).
        </p>
        <p className="text-[10.5px] text-amber-300">
          Temporal proximity is a lead, not proof of a relationship.
        </p>
      </div>
    );
  }

  if (result.module_name === "genetic_screen") {
    return (
      <div className="grid gap-3 sm:grid-cols-3">
        {output.eye && <Distribution title="Eye colour" values={output.eye} />}
        {output.hair && <Distribution title="Hair colour" values={output.hair} />}
        {output.skin && <Distribution title="Skin colour" values={output.skin} />}
      </div>
    );
  }

  return (
    <div className="flex flex-wrap gap-3 text-[11.5px] text-slate-400">
      <span>
        faces <span className="font-mono text-slate-200">{String(output.faces ?? 0)}</span>
      </span>
      <span>
        max synthetic score{" "}
        <span className="font-mono text-slate-200">
          {typeof output.max_fake_score === "number"
            ? output.max_fake_score.toFixed(3)
            : "n/a"}
        </span>
      </span>
      {typeof output.ela_p95 === "number" && (
        <span>
          ELA p95 <span className="font-mono text-slate-200">{output.ela_p95.toFixed(1)}</span>
        </span>
      )}
    </div>
  );
}

export default function ResultCard({
  result,
  canReview,
  onReview,
}: {
  result: Result;
  canReview: boolean;
  onReview: (resultId: number, status: "VERIFIED_LEAD" | "DISMISSED") => Promise<void>;
}) {
  const metrics = result.metrics;
  const ela = result.artifacts.find((artifact) => artifact.kind === "ela");
  const images = result.artifacts.filter(
    (artifact) => artifact.kind !== "ela" && /\.(png|jpe?g)$/i.test(artifact.name),
  );

  return (
    <article className="panel">
      <header className="panel-head">
        <div className="flex flex-wrap items-center gap-2">
          <h3 className="text-sm font-semibold text-slate-100">
            {MODULE_LABELS[result.module_name] ?? result.module_name}
          </h3>
          <span className={`chip ${toneFor(result.prediction_label)}`}>
            {result.prediction_label ?? "NO LABEL"}
          </span>
        </div>
        <ReviewControls
          result={result}
          canReview={canReview}
          onReview={(status) => onReview(result.id, status)}
        />
      </header>

      <div className="space-y-3 p-4">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <ConfidenceBar value={result.confidence} />
          <div className="flex flex-col items-end gap-1.5">
            <ProvenanceChip provenance={metrics.model.provenance} />
            <span className="font-mono text-[10.5px] text-slate-500">
              {metrics.model.name} · {metrics.runtime.device} · {metrics.runtime.latency_ms} ms
            </span>
          </div>
        </div>

        <OutputDetails result={result} />

        {ela && <ElaCompare evidenceId={result.evidence_id} artifact={ela} />}

        {images.length > 0 && (
          <div className="grid gap-2 sm:grid-cols-2">
            {images.slice(0, 4).map((artifact) => (
              <ArtifactImage
                key={artifact.name}
                evidenceId={result.evidence_id}
                artifact={artifact}
              />
            ))}
          </div>
        )}

        {metrics.warnings.length > 0 && (
          <ul className="space-y-1 rounded-md border border-warn/25 bg-warn/[0.06] px-3 py-2">
            {metrics.warnings.map((warning, index) => (
              <li key={index} className="text-[11.5px] leading-relaxed text-amber-200/90">
                ⚠ {warning}
              </li>
            ))}
          </ul>
        )}

        {metrics.limitations.length > 0 && (
          <div>
            <p className="label mb-1">Limitations</p>
            <ul className="space-y-1">
              {metrics.limitations.map((limitation, index) => (
                <li key={index} className="text-[11.5px] leading-relaxed text-slate-500">
                  • {limitation}
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </article>
  );
}
