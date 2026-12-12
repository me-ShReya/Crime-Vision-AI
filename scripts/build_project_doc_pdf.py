#!/usr/bin/env python3
"""
Build a print-ready A4 PDF from PROJECT_DOCUMENTATION.md.

Pipeline: Markdown + inline vector SVG figures -> styled HTML -> headless Edge/Chrome (Playwright) -> PDF,
with a cover page, two-pass Table of Contents page numbering, and running page footers.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import html
import re
import sys
from pathlib import Path

import markdown
import pymupdf
from playwright.async_api import async_playwright
from pypdf import PdfReader, PdfWriter

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "PROJECT_DOCUMENTATION.md"
BUILD = ROOT / "build" / "doc_pdf"
OUT = ROOT / "Crime-Vision-AI-Documentation.pdf"

TITLE = "Crime Vision AI"
SUBTITLE = "Project Documentation & Implementation Guide"
EDITION = "Complete Architecture, Milestones, Workflows & Web Interface Reference"
VERSION = "Final Documentation Edition"
AUTHOR = "Crime Vision AI Project"

# --------------------------------------------------------------------------
# Inline Vector SVG Figures (replacing Mermaid blocks cleanly offline)
# --------------------------------------------------------------------------

SVG_FIGURES = [
    # Figure 1: System & Deployment Topology
    """
    <div class="figure-box">
      <svg viewBox="0 0 760 400" xmlns="http://www.w3.org/2000/svg" class="diagram-svg">
        <defs>
          <marker id="arr1" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
            <path d="M 0 1 L 10 5 L 0 9 z" fill="#1d3f63"/>
          </marker>
        </defs>

        <!-- Browser -->
        <rect x="130" y="10" width="500" height="44" rx="6" fill="#eef4fa" stroke="#15304d" stroke-width="1.5"/>
        <text x="380" y="29" text-anchor="middle" font-size="11" font-weight="700" fill="#10243a">Browser Client (React 18 · TypeScript · Vite · Tailwind · Three.js · Framer Motion)</text>
        <text x="380" y="44" text-anchor="middle" font-size="9" fill="#486581">Login · Command Center · Live Analysis · Suspect Match · 3D Scene · Forensic Report · Copilot</text>

        <line x1="380" y1="54" x2="380" y2="78" stroke="#1d3f63" stroke-width="1.4" marker-end="url(#arr1)"/>
        <text x="390" y="70" font-size="8.5" fill="#486581">HTTPS / Multipart / WebSocket + JWT Bearer</text>

        <!-- Nginx Gateway -->
        <rect x="170" y="80" width="420" height="38" rx="6" fill="#15304d" stroke="#10243a" stroke-width="1.5"/>
        <text x="380" y="98" text-anchor="middle" font-size="11" font-weight="700" fill="#ffffff">Nginx Gateway (:8000) — Single Host Port &amp; WebSocket Upgrade</text>
        <text x="380" y="111" text-anchor="middle" font-size="8.5" fill="#cbd5e1">Routes /api/ws/cctv &amp; /api/cctv to Stream · All Other API &amp; SPA Routes to API</text>

        <!-- Split arrows to API & Stream -->
        <line x1="270" y1="118" x2="195" y2="148" stroke="#1d3f63" stroke-width="1.4" marker-end="url(#arr1)"/>
        <line x1="490" y1="118" x2="565" y2="148" stroke="#1d3f63" stroke-width="1.4" marker-end="url(#arr1)"/>

        <!-- API Replicas -->
        <rect x="35" y="150" width="320" height="48" rx="6" fill="#ffffff" stroke="#1d3f63" stroke-width="1.5"/>
        <text x="195" y="170" text-anchor="middle" font-size="10.5" font-weight="700" fill="#10243a">Stateless API Replicas (FastAPI + Uvicorn)</text>
        <text x="195" y="185" text-anchor="middle" font-size="8.5" fill="#486581">Auth, Custody, Cases, Jobs, Results, Qwen Chat, Reports</text>

        <!-- Stream Replicas -->
        <rect x="405" y="150" width="320" height="48" rx="6" fill="#ffffff" stroke="#1d3f63" stroke-width="1.5"/>
        <text x="565" y="170" text-anchor="middle" font-size="10.5" font-weight="700" fill="#10243a">Stateless Stream Replicas (FastAPI + Uvicorn)</text>
        <text x="565" y="185" text-anchor="middle" font-size="8.5" fill="#486581">Transient CCTV Frames / Batches &amp; WebSocket Inference</text>

        <!-- Arrows to Postgres & Redis -->
        <line x1="160" y1="198" x2="160" y2="232" stroke="#1d3f63" stroke-width="1.4" marker-end="url(#arr1)"/>
        <line x1="255" y1="198" x2="495" y2="232" stroke="#1d3f63" stroke-width="1.4" marker-end="url(#arr1)"/>
        <line x1="565" y1="198" x2="290" y2="232" stroke="#1d3f63" stroke-width="1.4" marker-end="url(#arr1)"/>

        <!-- Postgres -->
        <rect x="35" y="234" width="330" height="46" rx="6" fill="#f7f9fb" stroke="#b5651d" stroke-width="1.5"/>
        <text x="200" y="254" text-anchor="middle" font-size="10.5" font-weight="700" fill="#7a3f10">PostgreSQL 16 / SQLite WAL (System of Record)</text>
        <text x="200" y="268" text-anchor="middle" font-size="8.5" fill="#4a3a2a">Cases, Evidence Hashes, Jobs, Results, Append-Only Audit Triggers</text>

        <!-- Redis -->
        <rect x="405" y="234" width="320" height="46" rx="6" fill="#f7f9fb" stroke="#b5651d" stroke-width="1.5"/>
        <text x="565" y="254" text-anchor="middle" font-size="10.5" font-weight="700" fill="#7a3f10">Redis 7 Streams (Job Dispatch Accelerator)</text>
        <text x="565" y="268" text-anchor="middle" font-size="8.5" fill="#4a3a2a">XADD / XREADGROUP Notifications (Non-Authoritative)</text>

        <!-- Arrows to Worker -->
        <line x1="220" y1="280" x2="310" y2="306" stroke="#1d3f63" stroke-width="1.4" marker-end="url(#arr1)" marker-start="url(#arr1)"/>
        <line x1="540" y1="280" x2="450" y2="306" stroke="#1d3f63" stroke-width="1.4" marker-end="url(#arr1)"/>

        <!-- Worker -->
        <rect x="190" y="308" width="380" height="36" rx="6" fill="#eef4fa" stroke="#15304d" stroke-width="1.5"/>
        <text x="380" y="325" text-anchor="middle" font-size="10.5" font-weight="700" fill="#10243a">CPU Worker Replicas (FOR UPDATE SKIP LOCKED)</text>
        <text x="380" y="337" text-anchor="middle" font-size="8.5" fill="#486581">11 Lazy Specialist Pipelines · Per-Module Thread Locks · Crash Recovery</text>

        <!-- Vault & Weights -->
        <line x1="290" y1="344" x2="210" y2="360" stroke="#1d3f63" stroke-width="1.3" marker-end="url(#arr1)"/>
        <line x1="470" y1="344" x2="550" y2="360" stroke="#1d3f63" stroke-width="1.3" marker-end="url(#arr1)"/>

        <rect x="45" y="362" width="315" height="30" rx="5" fill="#ffffff" stroke="#627d98" stroke-width="1.2"/>
        <text x="202" y="381" text-anchor="middle" font-size="9" font-weight="600" fill="#243b53">Shared Evidence Vault (originals/ + artifacts/)</text>

        <rect x="400" y="362" width="315" height="30" rx="5" fill="#ffffff" stroke="#627d98" stroke-width="1.2"/>
        <text x="557" y="381" text-anchor="middle" font-size="9" font-weight="600" fill="#243b53">Local Model Cache (local_files_only=True)</text>
      </svg>
    </div>
    """,

    # Figure 2: Data Model & Custody ER Diagram
    """
    <div class="figure-box">
      <svg viewBox="0 0 760 270" xmlns="http://www.w3.org/2000/svg" class="diagram-svg">
        <defs>
          <marker id="arr2" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">
            <path d="M 0 1 L 10 5 L 0 9 z" fill="#1d3f63"/>
          </marker>
        </defs>

        <!-- USERS -->
        <rect x="20" y="20" width="165" height="86" rx="5" fill="#ffffff" stroke="#15304d" stroke-width="1.4"/>
        <rect x="20" y="20" width="165" height="22" rx="4" fill="#15304d"/>
        <text x="102" y="35" text-anchor="middle" font-size="10" font-weight="700" fill="#ffffff">USERS</text>
        <text x="30" y="56" font-size="8.5" fill="#243b53">PK  id : int</text>
        <text x="30" y="70" font-size="8.5" fill="#243b53">    name, email : str</text>
        <text x="30" y="84" font-size="8.5" fill="#243b53">    role : ADMIN | EXAMINER</text>

        <!-- CASES -->
        <rect x="235" y="20" width="195" height="86" rx="5" fill="#ffffff" stroke="#15304d" stroke-width="1.4"/>
        <rect x="235" y="20" width="195" height="22" rx="4" fill="#15304d"/>
        <text x="332" y="35" text-anchor="middle" font-size="10" font-weight="700" fill="#ffffff">CASES</text>
        <text x="245" y="56" font-size="8.5" fill="#243b53">PK  id : int</text>
        <text x="245" y="70" font-size="8.5" fill="#243b53">    case_number, title : str</text>
        <text x="245" y="84" font-size="8.5" fill="#243b53">    status, lead_officer_id</text>
        <text x="245" y="98" font-size="8.5" fill="#243b53">    created_at, closed_at</text>

        <!-- AUDIT_LOGS -->
        <rect x="20" y="155" width="190" height="96" rx="5" fill="#fbf7f2" stroke="#b5651d" stroke-width="1.4"/>
        <rect x="20" y="155" width="190" height="22" rx="4" fill="#b5651d"/>
        <text x="115" y="170" text-anchor="middle" font-size="10" font-weight="700" fill="#ffffff">AUDIT_LOGS (Append-Only)</text>
        <text x="30" y="191" font-size="8.5" fill="#4a3a2a">PK  id : int</text>
        <text x="30" y="205" font-size="8.5" fill="#4a3a2a">FK  user_id, case_id</text>
        <text x="30" y="219" font-size="8.5" fill="#4a3a2a">    action, entity_type, entity_id</text>
        <text x="30" y="233" font-size="8.5" fill="#4a3a2a">    timestamp (Trigger-Protected)</text>

        <!-- EVIDENCE -->
        <rect x="495" y="20" width="240" height="96" rx="5" fill="#ffffff" stroke="#15304d" stroke-width="1.4"/>
        <rect x="495" y="20" width="240" height="22" rx="4" fill="#15304d"/>
        <text x="615" y="35" text-anchor="middle" font-size="10" font-weight="700" fill="#ffffff">EVIDENCE (Immutable)</text>
        <text x="505" y="56" font-size="8.5" fill="#243b53">PK  id : int · FK case_id</text>
        <text x="505" y="70" font-size="8.5" fill="#243b53">    modality : IMAGE|VIDEO|AUDIO|DNA|DOC</text>
        <text x="505" y="84" font-size="8.5" fill="#243b53">    sha256_hash, mime_type, file_size</text>
        <text x="505" y="98" font-size="8.5" fill="#243b53">    stored_path -> originals/ (read-only)</text>

        <!-- ANALYSIS_JOBS -->
        <rect x="255" y="155" width="205" height="96" rx="5" fill="#ffffff" stroke="#1d3f63" stroke-width="1.4"/>
        <rect x="255" y="155" width="205" height="22" rx="4" fill="#1d3f63"/>
        <text x="357" y="170" text-anchor="middle" font-size="10" font-weight="700" fill="#ffffff">ANALYSIS_JOBS</text>
        <text x="265" y="191" font-size="8.5" fill="#243b53">PK  id : int · FK case_id, evidence_id</text>
        <text x="265" y="205" font-size="8.5" fill="#243b53">    module_name : str</text>
        <text x="265" y="219" font-size="8.5" fill="#243b53">    status : QUEUED|RUNNING|DONE|FAILED</text>
        <text x="265" y="233" font-size="8.5" fill="#243b53">    queued_at, started_at, finished_at</text>

        <!-- ANALYSIS_RESULTS -->
        <rect x="495" y="155" width="240" height="96" rx="5" fill="#eef4fa" stroke="#15304d" stroke-width="1.4"/>
        <rect x="495" y="155" width="240" height="22" rx="4" fill="#15304d"/>
        <text x="615" y="170" text-anchor="middle" font-size="10" font-weight="700" fill="#ffffff">ANALYSIS_RESULTS</text>
        <text x="505" y="191" font-size="8.5" fill="#243b53">PK  id : int · FK job_id, case_id</text>
        <text x="505" y="205" font-size="8.5" fill="#243b53">    prediction_label, confidence</text>
        <text x="505" y="219" font-size="8.5" fill="#243b53">    review_status : PENDING|VERIFIED|DISMISSED</text>
        <text x="505" y="233" font-size="8.5" fill="#243b53">    metrics_json, artifacts_json -> artifacts/</text>

        <!-- Relations -->
        <line x1="185" y1="62" x2="233" y2="62" stroke="#1d3f63" stroke-width="1.3" marker-end="url(#arr2)"/>
        <text x="209" y="56" text-anchor="middle" font-size="8" fill="#486581">1..N</text>

        <line x1="430" y1="62" x2="493" y2="62" stroke="#1d3f63" stroke-width="1.3" marker-end="url(#arr2)"/>
        <text x="462" y="56" text-anchor="middle" font-size="8" fill="#486581">1..N</text>

        <line x1="102" y1="106" x2="102" y2="153" stroke="#b5651d" stroke-width="1.3" marker-end="url(#arr2)"/>
        <line x1="265" y1="106" x2="175" y2="153" stroke="#b5651d" stroke-width="1.3" marker-end="url(#arr2)"/>

        <line x1="357" y1="106" x2="357" y2="153" stroke="#1d3f63" stroke-width="1.3" marker-end="url(#arr2)"/>
        <line x1="560" y1="116" x2="430" y2="153" stroke="#1d3f63" stroke-width="1.3" marker-end="url(#arr2)"/>

        <line x1="460" y1="203" x2="493" y2="203" stroke="#1d3f63" stroke-width="1.3" marker-end="url(#arr2)"/>
        <text x="477" y="197" text-anchor="middle" font-size="8" fill="#486581">1:1</text>
      </svg>
    </div>
    """,

    # Figure 3: Five-Milestone Workflow
    """
    <div class="figure-box">
      <svg viewBox="0 0 760 112" xmlns="http://www.w3.org/2000/svg" class="diagram-svg">
        <defs>
          <marker id="arr3" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">
            <path d="M 0 1 L 10 5 L 0 9 z" fill="#b5651d"/>
          </marker>
        </defs>

        <rect x="8" y="18" width="134" height="76" rx="6" fill="#15304d"/>
        <text x="75" y="38" text-anchor="middle" font-size="9.5" font-weight="700" fill="#ffffff">Milestone 1</text>
        <text x="75" y="54" text-anchor="middle" font-size="8.2" fill="#cbd5e1">Environment Setup,</text>
        <text x="75" y="66" text-anchor="middle" font-size="8.2" fill="#cbd5e1">Model Provisioning &amp;</text>
        <text x="75" y="78" text-anchor="middle" font-size="8.2" fill="#cbd5e1">Day-0 Gate</text>

        <line x1="142" y1="56" x2="158" y2="56" stroke="#b5651d" stroke-width="1.8" marker-end="url(#arr3)"/>

        <rect x="160" y="18" width="134" height="76" rx="6" fill="#1d3f63"/>
        <text x="227" y="38" text-anchor="middle" font-size="9.5" font-weight="700" fill="#ffffff">Milestone 2</text>
        <text x="227" y="54" text-anchor="middle" font-size="8.2" fill="#cbd5e1">Backend Custody,</text>
        <text x="227" y="66" text-anchor="middle" font-size="8.2" fill="#cbd5e1">DB Triggers &amp;</text>
        <text x="227" y="78" text-anchor="middle" font-size="8.2" fill="#cbd5e1">JWT Auth Layer</text>

        <line x1="294" y1="56" x2="310" y2="56" stroke="#b5651d" stroke-width="1.8" marker-end="url(#arr3)"/>

        <rect x="312" y="18" width="134" height="76" rx="6" fill="#15304d"/>
        <text x="379" y="38" text-anchor="middle" font-size="9.5" font-weight="700" fill="#ffffff">Milestone 3</text>
        <text x="379" y="54" text-anchor="middle" font-size="8.2" fill="#cbd5e1">11 AI Pipelines,</text>
        <text x="379" y="66" text-anchor="middle" font-size="8.2" fill="#cbd5e1">Grounded Chat &amp;</text>
        <text x="379" y="78" text-anchor="middle" font-size="8.2" fill="#cbd5e1">PDF Dossiers</text>

        <line x1="446" y1="56" x2="462" y2="56" stroke="#b5651d" stroke-width="1.8" marker-end="url(#arr3)"/>

        <rect x="464" y="18" width="134" height="76" rx="6" fill="#1d3f63"/>
        <text x="531" y="38" text-anchor="middle" font-size="9.5" font-weight="700" fill="#ffffff">Milestone 4</text>
        <text x="531" y="54" text-anchor="middle" font-size="8.2" fill="#cbd5e1">Forensic Command</text>
        <text x="531" y="66" text-anchor="middle" font-size="8.2" fill="#cbd5e1">Center UI &amp;</text>
        <text x="531" y="78" text-anchor="middle" font-size="8.2" fill="#cbd5e1">3D Visualization</text>

        <line x1="598" y1="56" x2="614" y2="56" stroke="#b5651d" stroke-width="1.8" marker-end="url(#arr3)"/>

        <rect x="616" y="18" width="136" height="76" rx="6" fill="#b5651d"/>
        <text x="684" y="38" text-anchor="middle" font-size="9.5" font-weight="700" fill="#ffffff">Milestone 5</text>
        <text x="684" y="54" text-anchor="middle" font-size="8.2" fill="#fdf4e3">Docker Compose</text>
        <text x="684" y="66" text-anchor="middle" font-size="8.2" fill="#fdf4e3">Scaling, Hardening</text>
        <text x="684" y="78" text-anchor="middle" font-size="8.2" fill="#fdf4e3">&amp; Verification</text>
      </svg>
    </div>
    """,

    # Figure 4: Hash-First Ingestion Sequence
    """
    <div class="figure-box">
      <svg viewBox="0 0 760 230" xmlns="http://www.w3.org/2000/svg" class="diagram-svg">
        <defs>
          <marker id="arr4" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">
            <path d="M 0 1 L 10 5 L 0 9 z" fill="#15304d"/>
          </marker>
        </defs>

        <!-- Lifelines -->
        <rect x="18" y="10" width="110" height="28" rx="4" fill="#15304d"/>
        <text x="73" y="28" text-anchor="middle" font-size="9" font-weight="700" fill="#ffffff">Browser (JWT)</text>
        <line x1="73" y1="38" x2="73" y2="215" stroke="#9fb3c8" stroke-dasharray="4 3"/>

        <rect x="168" y="10" width="120" height="28" rx="4" fill="#15304d"/>
        <text x="228" y="28" text-anchor="middle" font-size="9" font-weight="700" fill="#ffffff">Evidence Router</text>
        <line x1="228" y1="38" x2="228" y2="215" stroke="#9fb3c8" stroke-dasharray="4 3"/>

        <rect x="328" y="10" width="126" height="28" rx="4" fill="#1d3f63"/>
        <text x="391" y="28" text-anchor="middle" font-size="9" font-weight="700" fill="#ffffff">Sniffer &amp; SHA-256</text>
        <line x1="391" y1="38" x2="391" y2="215" stroke="#9fb3c8" stroke-dasharray="4 3"/>

        <rect x="490" y="10" width="116" height="28" rx="4" fill="#b5651d"/>
        <text x="548" y="28" text-anchor="middle" font-size="9" font-weight="700" fill="#ffffff">Vault originals/</text>
        <line x1="548" y1="38" x2="548" y2="215" stroke="#9fb3c8" stroke-dasharray="4 3"/>

        <rect x="636" y="10" width="108" height="28" rx="4" fill="#15304d"/>
        <text x="690" y="28" text-anchor="middle" font-size="9" font-weight="700" fill="#ffffff">DB &amp; Audit</text>
        <line x1="690" y1="38" x2="690" y2="215" stroke="#9fb3c8" stroke-dasharray="4 3"/>

        <!-- Messages -->
        <line x1="73" y1="62" x2="224" y2="62" stroke="#15304d" stroke-width="1.3" marker-end="url(#arr4)"/>
        <text x="148" y="56" text-anchor="middle" font-size="8.2" fill="#10243a">1. POST /api/cases/{id}/evidence</text>

        <line x1="228" y1="90" x2="387" y2="90" stroke="#15304d" stroke-width="1.3" marker-end="url(#arr4)"/>
        <text x="308" y="84" text-anchor="middle" font-size="8.2" fill="#10243a">2. Stream bytes, sniff MIME &amp; hash SHA-256</text>

        <line x1="391" y1="118" x2="686" y2="118" stroke="#15304d" stroke-width="1.3" marker-end="url(#arr4)"/>
        <text x="538" y="112" text-anchor="middle" font-size="8.2" fill="#10243a">3. Check duplicate (case_id, sha256_hash)</text>

        <line x1="228" y1="146" x2="544" y2="146" stroke="#b5651d" stroke-width="1.3" marker-end="url(#arr4)"/>
        <text x="386" y="140" text-anchor="middle" font-size="8.2" fill="#7a3f10">4. Write read-only originals/{prefix}/{hash}.{ext}</text>

        <line x1="228" y1="174" x2="686" y2="174" stroke="#15304d" stroke-width="1.3" marker-end="url(#arr4)"/>
        <text x="458" y="168" text-anchor="middle" font-size="8.2" fill="#10243a">5. Insert Evidence row + append-only audit row</text>

        <line x1="228" y1="202" x2="77" y2="202" stroke="#1d3f63" stroke-width="1.3" stroke-dasharray="5 3" marker-end="url(#arr4)"/>
        <text x="152" y="196" text-anchor="middle" font-size="8.2" fill="#1d3f63">6. 201 EvidenceOut (id, modality, sha256)</text>
      </svg>
    </div>
    """,

    # Figure 5: Analysis Pipeline Orchestration
    """
    <div class="figure-box">
      <svg viewBox="0 0 760 280" xmlns="http://www.w3.org/2000/svg" class="diagram-svg">
        <defs>
          <marker id="arr5" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">
            <path d="M 0 1 L 10 5 L 0 9 z" fill="#1d3f63"/>
          </marker>
        </defs>

        <rect x="20" y="10" width="210" height="36" rx="5" fill="#eef4fa" stroke="#15304d" stroke-width="1.3"/>
        <text x="125" y="26" text-anchor="middle" font-size="9" font-weight="700" fill="#10243a">Evidence Ingested</text>
        <text x="125" y="38" text-anchor="middle" font-size="8" fill="#486581">IMAGE · VIDEO · AUDIO · DNA · DOC</text>

        <line x1="230" y1="28" x2="262" y2="28" stroke="#1d3f63" stroke-width="1.3" marker-end="url(#arr5)"/>

        <rect x="265" y="10" width="215" height="36" rx="5" fill="#ffffff" stroke="#15304d" stroke-width="1.3"/>
        <text x="372" y="26" text-anchor="middle" font-size="9" font-weight="700" fill="#10243a">POST /api/analyze</text>
        <text x="372" y="38" text-anchor="middle" font-size="8" fill="#486581">Create Durable Job Row (QUEUED)</text>

        <line x1="480" y1="28" x2="512" y2="28" stroke="#1d3f63" stroke-width="1.3" marker-end="url(#arr5)"/>

        <rect x="515" y="10" width="225" height="36" rx="5" fill="#15304d"/>
        <text x="627" y="26" text-anchor="middle" font-size="9" font-weight="700" fill="#ffffff">Worker Claim &amp; Lock</text>
        <text x="627" y="38" text-anchor="middle" font-size="8" fill="#cbd5e1">SKIP LOCKED + Per-Module Lock</text>

        <!-- Fan-out to 3 pipeline groups -->
        <line x1="627" y1="46" x2="128" y2="82" stroke="#1d3f63" stroke-width="1.3" marker-end="url(#arr5)"/>
        <line x1="627" y1="46" x2="380" y2="82" stroke="#1d3f63" stroke-width="1.3" marker-end="url(#arr5)"/>
        <line x1="627" y1="46" x2="632" y2="82" stroke="#1d3f63" stroke-width="1.3" marker-end="url(#arr5)"/>

        <rect x="18" y="84" width="220" height="58" rx="5" fill="#ffffff" stroke="#1d3f63" stroke-width="1.3"/>
        <text x="128" y="101" text-anchor="middle" font-size="9.5" font-weight="700" fill="#10243a">Core 5 Screening Modules</text>
        <text x="128" y="115" text-anchor="middle" font-size="8" fill="#486581">image_verify · face_match · video_scan</text>
        <text x="128" y="128" text-anchor="middle" font-size="8" fill="#486581">audio_scan · genetic_screen</text>

        <rect x="270" y="84" width="220" height="58" rx="5" fill="#ffffff" stroke="#1d3f63" stroke-width="1.3"/>
        <text x="380" y="101" text-anchor="middle" font-size="9.5" font-weight="700" fill="#10243a">Extended Vision &amp; Identity</text>
        <text x="380" y="115" text-anchor="middle" font-size="8" fill="#486581">identity_match (1:1 opt-in) · scene_describe</text>
        <text x="380" y="128" text-anchor="middle" font-size="8" fill="#486581">scene_3d · text_scan</text>

        <rect x="522" y="84" width="220" height="58" rx="5" fill="#ffffff" stroke="#1d3f63" stroke-width="1.3"/>
        <text x="632" y="101" text-anchor="middle" font-size="9.5" font-weight="700" fill="#10243a">Case Correlation Modules</text>
        <text x="632" y="115" text-anchor="middle" font-size="8" fill="#486581">forensic_timeline (5s proximity links)</text>
        <text x="632" y="128" text-anchor="middle" font-size="8" fill="#486581">evidence_fusion (cross-modal brief)</text>

        <!-- Fan-in to Envelope -->
        <line x1="128" y1="142" x2="320" y2="168" stroke="#1d3f63" stroke-width="1.3" marker-end="url(#arr5)"/>
        <line x1="380" y1="142" x2="380" y2="168" stroke="#1d3f63" stroke-width="1.3" marker-end="url(#arr5)"/>
        <line x1="632" y1="142" x2="440" y2="168" stroke="#1d3f63" stroke-width="1.3" marker-end="url(#arr5)"/>

        <rect x="145" y="170" width="470" height="40" rx="5" fill="#fbf7f2" stroke="#b5651d" stroke-width="1.4"/>
        <text x="380" y="187" text-anchor="middle" font-size="9.5" font-weight="700" fill="#7a3f10">Standardized ModuleResult Envelope</text>
        <text x="380" y="200" text-anchor="middle" font-size="8.2" fill="#4a3a2a">Label · Confidence (or null) · Outputs · Provenance · Runtime · Limitations · Warnings</text>

        <line x1="380" y1="210" x2="380" y2="230" stroke="#1d3f63" stroke-width="1.3" marker-end="url(#arr5)"/>

        <rect x="85" y="232" width="590" height="38" rx="5" fill="#eef4fa" stroke="#15304d" stroke-width="1.4"/>
        <text x="380" y="248" text-anchor="middle" font-size="9.2" font-weight="700" fill="#10243a">Persist to analysis_results + Write Vault artifacts/</text>
        <text x="380" y="261" text-anchor="middle" font-size="8" fill="#486581">Feeds Examiner Review (VERIFIED_LEAD / DISMISSED) · Grounded Qwen Chat · ReportLab PDF Dossier</text>
      </svg>
    </div>
    """,
]

BASE_CSS = """
* { box-sizing: border-box; }
html, body { margin: 0; padding: 0; }
body {
  font-family: "Segoe UI", "Segoe UI Symbol", system-ui, -apple-system, sans-serif;
  font-size: 9.4pt;
  line-height: 1.52;
  color: #1f2933;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
p { margin: 0 0 7pt; orphans: 3; widows: 3; }
strong { color: #10243a; }
em { color: #334e68; }
a { color: #15304d; text-decoration: none; }

h1, h2, h3, h4 {
  font-family: "Segoe UI Semibold", "Segoe UI", system-ui, sans-serif;
  color: #10243a;
  break-after: avoid;
  page-break-after: avoid;
}
h1 { font-size: 19pt; margin: 0 0 10pt; }
h2 {
  font-size: 13.5pt;
  margin: 18pt 0 8pt;
  padding-bottom: 3pt;
  border-bottom: 1.6pt solid #15304d;
}
h3 { font-size: 10.6pt; margin: 12pt 0 5pt; color: #1d3f63; }

ul, ol { margin: 0 0 8pt; padding-left: 16pt; }
li { margin: 0 0 3pt; }
li > ul, li > ol { margin-top: 2pt; margin-bottom: 2pt; }

hr {
  border: 0;
  border-top: 0.6pt solid #d7dee6;
  margin: 14pt 0;
}

code {
  font-family: "Cascadia Mono", Consolas, "Courier New", monospace;
  font-size: 0.87em;
  background: #eef2f6;
  padding: 0.6pt 2.4pt;
  border-radius: 2pt;
  color: #12324f;
}

table {
  width: 100%;
  border-collapse: collapse;
  margin: 8pt 0 13pt;
  font-size: 8.3pt;
  line-height: 1.38;
}
thead { display: table-header-group; }
th {
  background: #15304d;
  color: #ffffff;
  text-align: left;
  font-weight: 600;
  padding: 4.5pt 6pt;
  border: 0.5pt solid #15304d;
  vertical-align: bottom;
}
td {
  padding: 4.5pt 6pt;
  border: 0.5pt solid #dfe6ed;
  vertical-align: top;
  overflow-wrap: anywhere;
}
tbody tr:nth-child(even) { background: #f7f9fb; }
tbody tr { break-inside: avoid; page-break-inside: avoid; }

.figure-box {
  margin: 10pt 0 4pt;
  padding: 6pt;
  border: 0.6pt solid #d7dee6;
  border-radius: 4pt;
  background: #ffffff;
  break-inside: avoid;
  page-break-inside: avoid;
}
.diagram-svg {
  width: 100%;
  height: auto;
  display: block;
  font-family: "Segoe UI", system-ui, sans-serif;
}

.toc-page { break-after: page; page-break-after: always; }
.toc-title {
  font-size: 17pt;
  margin: 0 0 4pt;
  padding-bottom: 4pt;
  border-bottom: 1.6pt solid #15304d;
}
.toc-note { font-size: 8.6pt; color: #627d98; margin: 0 0 12pt; }
.toc-row {
  display: flex;
  align-items: baseline;
  padding: 4pt 0;
  border-bottom: 0.5pt dotted #d7dee6;
  font-size: 9.4pt;
}
.toc-label { flex: 0 1 auto; }
.toc-label a { color: #1d3f63; }
.toc-leader {
  flex: 1 1 auto;
  border-bottom: 0.5pt dotted #c9d4df;
  margin: 0 5pt 2.4pt;
  min-width: 12mm;
}
.toc-num {
  flex: 0 0 auto;
  color: #486581;
  font-variant-numeric: tabular-nums;
  font-size: 9pt;
}
"""

COVER_CSS = """
@page { size: A4; }
html, body { margin: 0; padding: 0; }
body {
  font-family: "Segoe UI", "Segoe UI Symbol", system-ui, sans-serif;
  color: #1f2933;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
.cover {
  height: 247mm;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
}
.eyebrow {
  font-size: 8.4pt;
  letter-spacing: 2.6pt;
  text-transform: uppercase;
  color: #627d98;
  font-weight: 600;
}
.rule {
  height: 3pt;
  background: #b5651d;
  width: 34mm;
  margin: 7pt 0 0;
}
h1 {
  font-family: "Segoe UI Semibold", "Segoe UI", sans-serif;
  font-size: 40pt;
  line-height: 1.02;
  color: #10243a;
  margin: 0 0 6pt;
  letter-spacing: -0.8pt;
}
.subtitle {
  font-size: 16.5pt;
  color: #334e68;
  margin: 0 0 16pt;
  font-weight: 400;
}
.edition {
  font-size: 10.5pt;
  color: #486581;
  margin: 0 0 4pt;
}
.version {
  display: inline-block;
  font-size: 9pt;
  font-weight: 600;
  letter-spacing: 1.2pt;
  text-transform: uppercase;
  color: #ffffff;
  background: #15304d;
  padding: 3pt 8pt;
  margin-top: 6pt;
}
.meta { width: 100%; border-collapse: collapse; margin-top: 22pt; }
.meta th {
  text-align: left;
  font-size: 8.4pt;
  color: #627d98;
  font-weight: 600;
  padding: 5pt 10pt 5pt 0;
  border-top: 0.5pt solid #d7dee6;
  width: 36mm;
  vertical-align: top;
}
.meta td {
  font-size: 8.8pt;
  color: #243b53;
  padding: 5pt 0;
  border-top: 0.5pt solid #d7dee6;
  vertical-align: top;
}
.disclaimer {
  background: #fbf7f2;
  border-left: 3pt solid #b5651d;
  padding: 8pt 11pt;
  font-size: 8.4pt;
  line-height: 1.45;
  color: #4a3a2a;
}
.disclaimer b { color: #7a3f10; }
.generated {
  font-size: 8pt;
  color: #829ab1;
  margin-top: 9pt;
}
"""

FOOTER = """
<table style="width:100%;border:0;font-size:7.6px;color:#829ab1;
              font-family:Segoe UI,Arial,sans-serif;padding:0 15mm;">
  <tr>
    <td style="text-align:left;border:0;">Crime Vision AI &mdash; Project Documentation</td>
    <td style="text-align:right;border:0;">Page <span class="pageNumber"></span> of <span class="totalPages"></span></td>
  </tr>
</table>
"""


def build_cover() -> str:
    today = dt.date.today().strftime("%d %B %Y")
    rows = [
        ("Scope", "Complete Project Description, Scenarios, Architecture, 5 Milestones & Web UI"),
        ("Runtime Model", "CPU-only · Self-hosted local models · Zero external cloud inference"),
        ("Custody Model", "Hash-first SHA-256 ingest · Read-only vault · Append-only audit triggers"),
        ("Modules", "11 registered specialist pipelines + grounded Qwen2.5 chat + fast-batch CCTV"),
        ("Deployment", "Local SQLite WAL mode & multi-replica Docker Compose (Nginx/Postgres/Redis)"),
        ("Generated", today),
    ]
    rows_html = "".join(
        f"<tr><th>{html.escape(k)}</th><td>{html.escape(v)}</td></tr>"
        for k, v in rows
    )
    return f"""
<div class="cover">
  <div>
    <div class="eyebrow">Comprehensive Project Documentation</div>
    <div class="rule"></div>
  </div>
  <div>
    <h1>{TITLE}</h1>
    <div class="subtitle">{SUBTITLE}</div>
    <div class="edition">{EDITION}</div>
    <div class="version">{VERSION}</div>
    <table class="meta">{rows_html}</table>
  </div>
  <div>
    <div class="disclaimer">
      <b>Decision-support prototype.</b> Every automated output is an investigative
      lead requiring review by a qualified examiner. Outputs are never a verdict,
      identification, or determination of guilt.
    </div>
    <div class="generated">
      CPU-only · offline local inference · React 18 + Three.js Command Center · FastAPI + ReportLab
    </div>
  </div>
</div>
"""


def inject_svg_placeholders(md_text: str) -> str:
    idx = 0

    def _repl(_match: re.Match[str]) -> str:
        nonlocal idx
        if idx < len(SVG_FIGURES):
            token = f"\n\n<div data-fig='{idx}'></div>\n\n"
            idx += 1
            return token
        return _match.group(0)

    return re.sub(r"```mermaid\s*[\s\S]*?```", _repl, md_text)


def restore_svg_figures(html_text: str) -> str:
    for idx, svg_html in enumerate(SVG_FIGURES):
        html_text = html_text.replace(f"<div data-fig='{idx}'></div>", svg_html.strip())
    return html_text


def build_body_html(
    body_md: str, toc_pages: dict[str, int] | None = None
) -> tuple[str, list[dict[str, str]], str]:
    body_md = inject_svg_placeholders(body_md)
    md = markdown.Markdown(
        extensions=["tables", "fenced_code", "toc", "sane_lists", "md_in_html"],
        extension_configs={"toc": {"toc_depth": "2-2", "permalink": False}},
    )
    body_html = restore_svg_figures(md.convert(body_md))

    headings: list[dict[str, str]] = []
    rows: list[str] = []
    for token in md.toc_tokens:
        if token["level"] != 2:
            continue
        name = html.unescape(token["name"])
        number = re.match(r"^(\d+)\.", name)
        key = f"{number.group(1)}." if number else name[:24]
        headings.append({"id": token["id"], "name": name, "key": key})

        page = toc_pages.get(token["id"]) if toc_pages else None
        page_text = str(page) if page else ""
        rows.append(
            "<div class='toc-row'>"
            f"<span class='toc-label'><a href='#{token['id']}'>{html.escape(name)}</a></span>"
            "<span class='toc-leader'></span>"
            f"<span class='toc-num'>{page_text}</span>"
            "</div>"
        )

    toc_html = "<div class='toc'>" + "".join(rows) + "</div>"
    return body_html, headings, toc_html


def find_heading_pages(pdf_path: Path, headings: list[dict[str, str]]) -> dict[str, int]:
    doc = pymupdf.open(str(pdf_path))
    found: dict[str, int] = {}
    remaining = {h["id"]: h["key"] for h in headings}

    for index in range(1, doc.page_count):
        for block in doc[index].get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                spans = line.get("spans", [])
                if not spans or max(s.get("size", 0) for s in spans) < 8.5:
                    continue
                text = "".join(s["text"] for s in spans).strip()
                for heading_id, key in list(remaining.items()):
                    if text.startswith(key):
                        found[heading_id] = index + 1
                        remaining.pop(heading_id)
    doc.close()
    return found


async def render_pdf(html_path: Path, pdf_path: Path, with_footer: bool) -> None:
    async with async_playwright() as p:
        browser = None
        last_error: Exception | None = None
        for channel in ("msedge", "chrome"):
            try:
                browser = await p.chromium.launch(channel=channel)
                break
            except Exception as exc:
                last_error = exc
        if browser is None:
            raise RuntimeError(f"No Chromium-based browser available: {last_error}")

        page = await browser.new_page()
        await page.goto(html_path.as_uri(), wait_until="load")
        await page.emulate_media(media="print")

        options = {
            "path": str(pdf_path),
            "format": "A4",
            "print_background": True,
            "margin": {
                "top": "17mm",
                "bottom": "20mm" if with_footer else "17mm",
                "left": "15mm",
                "right": "15mm",
            },
        }
        if with_footer:
            options["display_header_footer"] = True
            options["header_template"] = "<div></div>"
            options["footer_template"] = FOOTER
        else:
            options["display_header_footer"] = False

        await page.pdf(**options)
        await browser.close()


def wrap_body(toc_html: str, body_html: str) -> str:
    return (
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        f"<title>{TITLE} — Project Documentation</title><style>{BASE_CSS}</style></head><body>"
        "<div class='toc-page'>"
        "<h1 class='toc-title'>Table of Contents</h1>"
        "<p class='toc-note'>Crime Vision AI — Complete Project Documentation</p>"
        f"{toc_html}"
        "</div>"
        f"{body_html}"
        "</body></html>"
    )


async def main() -> None:
    if not SRC.exists():
        sys.exit(f"Missing source document: {SRC}")

    BUILD.mkdir(parents=True, exist_ok=True)
    raw = SRC.read_text(encoding="utf-8")
    # Strip top H1 title + horizontal rule so cover page handles title cleanly
    lines = raw.splitlines()
    if lines and lines[0].startswith("# "):
        lines = lines[1:]
    while lines and lines[0].strip() in ("", "---"):
        lines = lines[1:]
    body_md = "\n".join(lines)

    cover_html = (
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        f"<title>{TITLE} — Cover</title><style>{COVER_CSS}</style></head>"
        f"<body>{build_cover()}</body></html>"
    )

    cover_path = BUILD / "cover.html"
    body_path = BUILD / "body.html"
    cover_pdf = BUILD / "cover.pdf"
    body_pdf = BUILD / "body.pdf"

    cover_path.write_text(cover_html, encoding="utf-8")
    await render_pdf(cover_path, cover_pdf, with_footer=False)

    body_html, headings, toc_html = build_body_html(body_md)
    body_path.write_text(wrap_body(toc_html, body_html), encoding="utf-8")
    await render_pdf(body_path, body_pdf, with_footer=True)

    toc_pages = find_heading_pages(body_pdf, headings)
    body_html, _, toc_html = build_body_html(body_md, toc_pages)
    body_path.write_text(wrap_body(toc_html, body_html), encoding="utf-8")
    await render_pdf(body_path, body_pdf, with_footer=True)

    writer = PdfWriter()
    writer.append(str(cover_pdf))
    writer.append(str(body_pdf))
    writer.add_metadata(
        {
            "/Title": f"{TITLE} — Project Documentation",
            "/Author": AUTHOR,
            "/Subject": "Project Description, Scenarios, Architecture, Prerequisites, 5 Milestones, Web Pages, Conclusion",
        }
    )

    with OUT.open("wb") as handle:
        writer.write(handle)

    print(f"Wrote {OUT.name}: {len(writer.pages)} pages, {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    asyncio.run(main())
