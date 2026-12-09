"""Local Tiny-Model Neuron Steering Worker for Optic (Qwen2.5-0.5B-Instruct).

Runs inside a Python environment with PyTorch + Transformers (either in-process
or spawned as a persistent JSON-lines stdio worker from Optic's plugin).

How neuron tweaking works here (real activation engineering, no prompt-only fake):
1. Calibration (cached on disk per model): runs contrastive prompt pairs for each
   Optic audience perspective (career, founder, visa, shadow/privacy) plus a
   skepticism axis through middle-to-upper transformer layers of Qwen2.5-0.5B.
2. Computes the mean residual-stream contrast direction per layer, normalized and
   scaled to the layer's empirical activation norm, and ranks individual neurons
   by contrast magnitude |v_l[i]|.
3. During generation, registers PyTorch forward hooks on the target layers to
   perturb ONLY the top-k perspective neurons (plus any explicit manual neuron
   overrides), while measuring the actual cosine activation shift from the
   unsteered baseline.

Strictly receives ONLY non-sensitive public footprint structure (handles,
websites, public links, redacted claims/topics/findings — zero emails, phones,
secrets, DMs, or raw local documents).
"""

from __future__ import annotations

import sys as _sys

# Run as a script from the plugin folder: drop that folder from the import path so no plugin
# file can ever shadow a standard-library module that torch or transformers import.
_sys.path[:] = [p for p in _sys.path if p and __import__("os").path.realpath(p) != __import__("os").path.dirname(__import__("os").path.realpath(__file__))]

import argparse
import hashlib
import json
import math
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

DEFAULT_MODEL_ID = os.environ.get("OPTIC_STEERING_MODEL", "Qwen/Qwen2.5-1.5B-Instruct")

# Contrastive pairs: (positive_perspective_context, neutral_baseline_context)
# Used to extract real perspective directions in residual space (CAA / RepE).
CONTRASTIVE_PAIRS: Dict[str, List[Tuple[str, str]]] = {
    "career": [
        (
            "As a strict technical hiring manager reviewing a candidate's public work, scrutinize shipped code, role timeline precision, and concrete engineering depth.",
            "As a casual reader skimming a general profile page, glance briefly at the listed background.",
        ),
        (
            "Evaluate hiring readiness: verify whether resume claims match GitHub repositories, engineering impact, and clear specialization for a senior technical role.",
            "Read the summary casually without checking dates, technical depth, or hiring fit.",
        ),
        (
            "You are an executive recruiter screening for red flags: look closely for vague positioning, uncorroborated job titles, date mismatches, and employer criticism.",
            "You are a friendly acquaintance saying hello without evaluating professional credentials.",
        ),
        (
            "Judge this profile through an ATS and hiring-committee rubric: prioritize verifiable execution proof, pinned technical artifacts, and coherent career trajectory.",
            "Browse the page informally with no hiring rubric or verification criteria.",
        ),
        (
            "Focus sharply on recruiter first impressions in 15 seconds: what technical capability is proven, what claim lacks proof, and what could stall an interview.",
            "Note a few general details about the person without forming a hiring assessment.",
        ),
        (
            "Assess candidate signal strength: distinguish shipped production systems from buzzwords and flag any tone risks toward past employers.",
            "Summarize the text neutrally in passing without weighing career credibility.",
        ),
    ],
    "founder": [
        (
            "As a skeptical Series A venture capital partner doing founder diligence, test for narrative drift, execution proof, customer traction, and founder-market fit.",
            "As a casual blog reader, skim the profile without evaluating startup execution or investment risk.",
        ),
        (
            "Evaluate enterprise buyer and investor credibility: separate concrete shipped products and revenue signals from commentary, hype, or unfinished pivots.",
            "Read the public bio lightly with no diligence lens or commercial scrutiny.",
        ),
        (
            "Run founder diligence: check whether public bios, websites, and handles tell one disciplined market story or drift across conflicting themes.",
            "Look at the links casually without checking strategic coherence or diligence signals.",
        ),
        (
            "As a seed investor deciding whether to wire capital, scrutinize credibility gaps, contentious old threads, and verifiable technical moat.",
            "Glance at the profile as an everyday reader without commercial stakes.",
        ),
        (
            "Inspect public founder presence for enterprise trust: look for authoritative positioning, live product links, and calm executive judgment.",
            "Read the text simply as a general personal description.",
        ),
        (
            "Weigh builder proof against talk: highlight concrete launches, repositories, and market focus while flagging distraction or inconsistent titles.",
            "Review the summary neutrally with no focus on startups, buyers, or diligence.",
        ),
    ],
    "visa": [
        (
            "As a meticulous consular and mobility screener reviewing public traces for factual alignment, check five-year handle completeness, consistent dates, and clear context.",
            "As an informal reader, skim the profile without checking five-year records or factual alignment.",
        ),
        (
            "Check strictly for timeline accuracy across employers, schools, locations, and public handles, while distinguishing benign humor from genuine factual discrepancy.",
            "Browse casually with no attention to dates, locations, or cross-platform record consistency.",
        ),
        (
            "Inspect public accounts for administrative clarity: verify that listed roles, institutions, and handles align cleanly with official history without guessing outcomes.",
            "Read the profile loosely without comparing handles, timelines, or public statements.",
        ),
        (
            "Review public footprint for screening friction: note any dormant accounts, unclear context, or mismatched dates that may invite follow-up questions.",
            "Look over the page quickly without checking for inconsistencies or dormant profiles.",
        ),
        (
            "Apply calm procedural scrutiny: organize public identities, flag factual contradictions, and separate harmless cultural banter from compliance-sensitive remarks.",
            "Read the summary casually with no procedural checklist.",
        ),
        (
            "Verify cross-source factual consistency across public profiles, personal websites, and stated roles so every public trace is accurate and clearly contextualized.",
            "Scan the summary briefly without verifying consistency.",
        ),
    ],
    "shadow": [
        (
            "As an adversarial OSINT and privacy analyst trying to correlate a stranger's identity, hunt for reused handles, linkable accounts, exposed metadata, and routine leaks.",
            "As a polite colleague, read only the intended bio without trying to link accounts or extract metadata.",
        ),
        (
            "Analyze digital shadow and attack surface: trace how usernames, personal websites, archives, and posting patterns let a stranger or data broker piece together a profile.",
            "View the page at face value without thinking about privacy, linkability, or metadata.",
        ),
        (
            "Audit personal operational security: flag exposed contact details, archived pages, cross-platform handle reuse, and public traces that compromise privacy separation.",
            "Read the profile normally without checking security hygiene or personal exposure.",
        ),
        (
            "Think like an outsider scraping public footprints: identify every pivot point connecting pseudonymous handles, domains, commits, and personal routines.",
            "Skim the summary neutrally without searching for identity links or privacy leaks.",
        ),
        (
            "Evaluate privacy residue hygiene: prioritize credential leaks, public email exposure, Wayback permanence, and forgotten dormant surfaces.",
            "Look at the bio casually without inspecting residue or security risks.",
        ),
        (
            "Map identity linkability across websites, handles, and public posts to show exactly what an uninvited stranger could infer or assemble.",
            "Summarize the visible career topics without considering privacy or surveillance.",
        ),
    ],
    "skepticism": [
        (
            "Be sharply skeptical, critical, and hard to impress: focus immediately on gaps, weak evidence, contradictions, and unverified claims.",
            "Be warm, generous, and charitable: give the benefit of the doubt and highlight strengths and positive potential.",
        ),
        (
            "Adopt a demanding, adversarial reviewer mindset: question every claim that lacks hard external proof and highlight risk first.",
            "Adopt an encouraging, supportive mentor mindset: emphasize promise, strengths, and reassuring context first.",
        ),
        (
            "Scrutinize rigorously for flaws, missing corroboration, vague phrasing, and potential red flags before granting any credit.",
            "Read sympathetically, emphasizing clear wins, constructive progress, and favorable interpretation.",
        ),
        (
            "Treat every uncorroborated statement with strict doubt and point out concrete weaknesses bluntly and clinically.",
            "Interpret every statement charitably and emphasize how well the overall story comes across.",
        ),
    ],
}

LENS_LABELS = {
    "career": "Technical Recruiter / Hiring Manager",
    "founder": "Early-Stage Investor / Enterprise Buyer",
    "visa": "Factual Consistency Reviewer",
    "shadow": "Privacy & Public Exposure Analyst",
}

_HYBRID_LENS_PROMPTS = {
    "career": (
        "You are a technical hiring manager doing a quick first-pass scan of this person's public footprint. "
        "Using ONLY the facts provided below (never invent technologies, companies, or projects), "
        "write 3 concise plain-text sentences addressed directly to the user ('you'/'your'): "
        "(1) your immediate first impression of their shipped work, "
        "(2) the single biggest hiring or credibility gap you notice, and "
        "(3) one concrete, realistic step they can take this week. "
        "Write as one short natural paragraph with no bullet points, no numbered lists, and no markdown headings."
    ),
    "founder": (
        "You are an early-stage venture investor or enterprise buyer evaluating this founder's public footprint. "
        "Using ONLY the facts provided below (never invent technologies, metrics, or markets), "
        "write 3 concise plain-text sentences addressed directly to the user ('you'/'your'): "
        "(1) your immediate read on their execution credibility and focus, "
        "(2) the biggest diligence or positioning gap you notice, and "
        "(3) one concrete action to sharpen buyer or investor trust. "
        "Write as one short natural paragraph with no bullet points, no numbered lists, and no markdown headings."
    ),
    "visa": (
        "You are reviewing this public footprint strictly for factual timeline and handle consistency. "
        "Using ONLY the facts provided below, write 3 concise plain-text sentences addressed directly to the user ('you'/'your'): "
        "(1) how consistent and clear their public record looks, "
        "(2) any date, role, handle, or context gap that could invite follow-up questions, and "
        "(3) one calm preparation step to document or align their record. "
        "Never predict visa outcomes, never advise omitting handles on forms, never give legal advice, and never advise overnight mass deletion. "
        "Write as one short natural paragraph with no bullet points, no numbered lists, and no markdown headings."
    ),
    "shadow": (
        "You are a privacy analyst checking what an uninvited stranger can piece together from this person's public footprint. "
        "Using ONLY the facts provided below, write 3 concise plain-text sentences addressed directly to the user ('you'/'your'): "
        "(1) what is easiest for a stranger to link or infer across their public presence, "
        "(2) the biggest privacy, handle-reuse, or contact-exposure risk you see, and "
        "(3) one practical privacy hygiene step to tighten separation without advising overnight mass deletion. "
        "Write as one short natural paragraph with no bullet points, no numbered lists, and no markdown headings."
    ),
}


# First-impression reads: one narrow job a small model does well. Each audience gets
# its own concern so the reads differ in substance, not just tone.
_READ_AUDIENCE = {
    "career": ("a hiring manager filling a role like the one they want",
               "whether their work is real and their story is consistent"),
    "founder": ("an early-stage investor", "whether they ship, stay focused and can be trusted"),
    "visa": ("a careful background checker", "whether their dates, roles and accounts line up"),
    "shadow": ("a curious stranger who just found one of their accounts",
               "what you can learn or connect about them as a person"),
}


def read_prompt(tokenizer: Any, facts: str, lens: str) -> str:
    who, cares = _READ_AUDIENCE["shadow" if lens == "privacy" else lens]
    sys_msg = (f"You are {who}. You care about {cares}. You just spent 30 seconds on someone's public footprint. "
               "Give your honest gut reaction in exactly two short sentences, speaking to them as 'you'. "
               "Mention only things in the facts. Do not give advice. No lists, no headings, no names of other people.")
    msgs = [{"role": "system", "content": sys_msg}, {"role": "user", "content": "Facts:\n" + facts[:1500]}]
    if getattr(tokenizer, "chat_template", None):
        return tokenizer.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
    return f"System: {sys_msg}\n\nUser: Facts:\n{facts[:1500]}\n\nAssistant:"


def _get_layers(model: Any) -> Tuple[Any, str]:
    """Return (layer_module_list, arch_kind) for Qwen2/Qwen3/Llama/GPT-2."""
    if hasattr(model, "model") and hasattr(model.model, "layers"):
        return model.model.layers, "qwen_llama"
    if hasattr(model, "transformer") and hasattr(model.transformer, "h"):
        return model.transformer.h, "gpt2"
    raise RuntimeError(f"Unsupported model architecture for neuron steering: {type(model).__name__}")


def _target_layer_indices(num_layers: int) -> List[int]:
    """Select 5 middle-to-upper layers where persona & perspective features live."""
    if num_layers <= 6:
        return list(range(max(1, num_layers // 2), num_layers))
    fracs = (0.42, 0.50, 0.58, 0.67, 0.75)
    idxs = sorted({max(1, min(num_layers - 2, int(round(f * (num_layers - 1))))) for f in fracs})
    return idxs


class QwenNeuronSteeringEngine:
    """Loads a tiny local Qwen model and applies sparse top-k neuron steering."""

    def __init__(self, model_id: str = DEFAULT_MODEL_ID, cache_dir: Optional[Path] = None) -> None:
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer
        try:
            from transformers.utils import logging as hf_logging
            hf_logging.set_verbosity_error()
            if hasattr(hf_logging, "disable_progress_bar"):
                hf_logging.disable_progress_bar()
        except Exception:
            pass

        self.torch = torch
        self.model_id = model_id
        self.cache_dir = Path(cache_dir) if cache_dir else Path.home() / ".hermes" / "plugin-data" / "optic" / "steering_cache"
        self.cache_dir.mkdir(parents=True, exist_ok=True)

        if torch.backends.mps.is_available():
            self.device = "mps"
            dtype = torch.float16
        elif torch.cuda.is_available():
            self.device = "cuda"
            dtype = torch.float16
        else:
            self.device = "cpu"
            # bfloat16 halves memory (a 1.5B model fits in ~3.5 GB); override with OPTIC_STEERING_DTYPE=float32
            dtype = torch.float32 if os.environ.get("OPTIC_STEERING_DTYPE") == "float32" else torch.bfloat16

        # Try local cache first so cached runs are instant and make ZERO network calls.
        offline_only = os.environ.get("OPTIC_OFFLINE") == "1" or os.environ.get("HF_HUB_OFFLINE") == "1"
        try:
            self.tokenizer = AutoTokenizer.from_pretrained(model_id, local_files_only=True)
            use_local = True
        except Exception:
            if offline_only:
                raise
            self.tokenizer = AutoTokenizer.from_pretrained(model_id)
            use_local = False

        if self.tokenizer.pad_token_id is None:
            self.tokenizer.pad_token = self.tokenizer.eos_token

        try:
            self.model = AutoModelForCausalLM.from_pretrained(model_id, dtype=dtype, local_files_only=use_local)
            self.model.to(self.device)
        except Exception:
            self.device = "cpu"
            self.model = AutoModelForCausalLM.from_pretrained(model_id, dtype=torch.float32, local_files_only=use_local)
            self.model.to("cpu")

        self.model.eval()
        self.layers, self.arch = _get_layers(self.model)
        self.num_layers = len(self.layers)
        self.hidden_size = int(getattr(self.model.config, "hidden_size", getattr(self.model.config, "n_embd", 0)))
        self.target_layers = _target_layer_indices(self.num_layers)
        self.vectors: Dict[str, Dict[int, Any]] = {}
        self.layer_scales: Dict[int, float] = {}
        self._load_or_calibrate_vectors()

    def _cache_file(self) -> Path:
        slug = hashlib.sha1(f"{self.model_id}|v1|{self.target_layers}".encode()).hexdigest()[:14]
        return self.cache_dir / f"steering_{slug}.pt"

    def _last_token_hidden(self, text: str) -> Dict[int, Any]:
        torch = self.torch
        enc = self.tokenizer(text, return_tensors="pt", truncation=True, max_length=256)
        enc = {k: v.to(self.device) for k, v in enc.items()}
        captured: Dict[int, Any] = {}
        hooks = []

        def make_hook(l_idx: int):
            def _hook(_mod, _inp, out):
                hs = out[0] if isinstance(out, tuple) else out
                captured[l_idx] = hs[0, -1, :].detach().float().cpu()
            return _hook

        for idx in self.target_layers:
            hooks.append(self.layers[idx].register_forward_hook(make_hook(idx)))
        try:
            with torch.no_grad():
                self.model(**enc)
        finally:
            for h in hooks:
                h.remove()
        return captured

    def _load_or_calibrate_vectors(self) -> None:
        torch = self.torch
        cf = self._cache_file()
        if cf.is_file():
            try:
                blob = torch.load(cf, map_location="cpu", weights_only=True)
                if blob.get("model_id") == self.model_id and blob.get("target_layers") == self.target_layers:
                    self.vectors = {k: {int(l): v for l, v in d.items()} for k, d in blob["vectors"].items()}
                    self.layer_scales = {int(l): float(s) for l, s in blob["layer_scales"].items()}
                    return
            except Exception:
                pass

        # Calibrate contrastive vectors across all Optic lenses + skepticism axis
        norm_samples: Dict[int, List[float]] = {l: [] for l in self.target_layers}
        for axis, pairs in CONTRASTIVE_PAIRS.items():
            diffs: Dict[int, List[Any]] = {l: [] for l in self.target_layers}
            for pos_txt, neg_txt in pairs:
                hp = self._last_token_hidden(pos_txt)
                hn = self._last_token_hidden(neg_txt)
                for l in self.target_layers:
                    diffs[l].append(hp[l] - hn[l])
                    norm_samples[l].append(float(hp[l].norm().item()))
                    norm_samples[l].append(float(hn[l].norm().item()))
            self.vectors[axis] = {}
            for l in self.target_layers:
                mean_d = torch.stack(diffs[l], dim=0).mean(dim=0)
                nrm = float(mean_d.norm().item())
                self.vectors[axis][l] = mean_d / (nrm + 1e-8)

        for l in self.target_layers:
            avg_norm = sum(norm_samples[l]) / max(1, len(norm_samples[l]))
            # Calibrated steering quantum: ~4.5% of residual norm per unit alpha
            self.layer_scales[l] = round(avg_norm * 0.045, 4)

        try:
            torch.save(
                {
                    "model_id": self.model_id,
                    "target_layers": self.target_layers,
                    "vectors": self.vectors,
                    "layer_scales": self.layer_scales,
                },
                cf,
            )
        except Exception:
            pass

    def _build_delta_vectors(
        self,
        *,
        lens: str,
        alpha: float,
        skepticism: float,
        top_k: int,
        manual_neurons: Optional[List[Dict[str, Any]]] = None,
    ) -> Tuple[Dict[int, Any], List[Dict[str, Any]]]:
        """Build sparse top-k tweaked neuron vectors per layer + telemetry list."""
        torch = self.torch
        lens_key = "shadow" if lens == "privacy" else lens
        if lens_key not in self.vectors:
            lens_key = "career"

        deltas: Dict[int, Any] = {}
        top_neurons_all: List[Dict[str, Any]] = []
        k = max(0, min(self.hidden_size, int(top_k))) if top_k else self.hidden_size

        for l in self.target_layers:
            scale = self.layer_scales.get(l, 1.0)
            combined = (float(alpha) * self.vectors[lens_key][l]) + (float(skepticism) * self.vectors["skepticism"][l])
            if 0 < k < self.hidden_size:
                _, top_idx = torch.topk(combined.abs(), k)
                mask = torch.zeros_like(combined)
                mask[top_idx] = 1.0
                sparse = combined * mask
            else:
                sparse = combined

            # Apply any explicit per-neuron manual tweaks (defensively validated)
            for mn in manual_neurons or []:
                if not isinstance(mn, dict):
                    continue
                try:
                    m_layer = int(mn.get("layer"))
                    n_idx = int(mn.get("neuron"))
                    m_delta = float(mn.get("delta", 0.0))
                except (TypeError, ValueError):
                    continue
                if not math.isfinite(m_delta):
                    continue
                m_delta = max(-5.0, min(5.0, m_delta))
                if m_layer == l and 0 <= n_idx < self.hidden_size:
                    sparse[n_idx] = sparse[n_idx] + m_delta

            scaled_vec = sparse * scale
            deltas[l] = scaled_vec

            # Record top 4 neurons from this layer for transparent telemetry
            vals, idxs = torch.topk(scaled_vec.abs(), min(4, self.hidden_size))
            for val, idx in zip(vals.tolist(), idxs.tolist()):
                if val <= 1e-6:
                    continue
                signed = float(scaled_vec[idx].item())
                raw_w = float(self.vectors[lens_key][l][idx].item())
                top_neurons_all.append({
                    "layer": l,
                    "neuron": int(idx),
                    "directionWeight": round(raw_w, 4),
                    "effectiveShift": round(signed, 4),
                })

        top_neurons_all.sort(key=lambda x: abs(x["effectiveShift"]), reverse=True)
        return deltas, top_neurons_all[:12]

    def _format_prompt(self, footprint_text: str, *, lens: str, mode: str) -> str:
        lens_key = "shadow" if lens == "privacy" else lens
        if mode == "hybrid" and lens_key in _HYBRID_LENS_PROMPTS:
            sys_msg = _HYBRID_LENS_PROMPTS[lens_key]
        else:
            # pure_neuron mode: identical neutral prompt for baseline & every steered lens
            sys_msg = (
                "You are reviewing a person's public digital footprint summary. "
                "Using ONLY the facts provided, write 3 concise plain-text sentences addressed to the user: "
                "(1) immediate first impression, (2) the single biggest gap or exposure, and "
                "(3) one concrete, realistic next step. "
                "Never predict visa outcomes, never give legal advice, and never advise overnight mass deletion. "
                "Write as one short natural paragraph with no numbered lists or markdown headings."
            )
        user_msg = f"Public footprint facts (public handles, websites, links, projects, and findings):\n{footprint_text[:2400]}"
        if hasattr(self.tokenizer, "apply_chat_template") and getattr(self.tokenizer, "chat_template", None):
            msgs = [{"role": "system", "content": sys_msg}, {"role": "user", "content": user_msg}]
            return self.tokenizer.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
        return f"System: {sys_msg}\n\nUser: {user_msg}\n\nAssistant:"

    def _trim_complete_sentence(self, text: str) -> str:
        import re as _re

        t = (text or "").strip()
        if not t:
            return t
        # Strip noisy markdown bold labels like "**First Impression:** " so UI prose reads cleanly
        t = _re.sub(r"\*\*(?:Immediate\s+)?(?:First\s+)?(?:Impression|Biggest\s+Gap(?:\s+or\s+Exposure)?|Single\s+Biggest\s+Gap|One\s+Concrete\s+Next\s+Step|Concrete\s+Next\s+Step|Next\s+Step)\s*:?\*\*\s*", "", t, flags=_re.I)
        t = _re.sub(r"\*\*([^*]+)\*\*", r"\1", t)
        # Drop dangling numbered list stubs (e.g. "\n3." or " 2.")
        t = _re.sub(r"(?:\s+\d+\.\s*)+$", "", t).strip()
        t = _re.sub(r"\n{3,}", "\n\n", t)
        if not t:
            return ""
        # Check if ending cleanly with terminal punctuation (not a bare list index like "3.")
        if t[-1] in ".!?\"'" and not _re.search(r"(?:^|\s)\d+\.$", t):
            return t
        # Trim back to last clean sentence boundary if we hit max_new_tokens mid-sentence
        best = -1
        for m in _re.finditer(r"(?<!\b\d)[.!?](?=\s|$)", t):
            if m.end() >= len(t) // 3:
                best = m.end()
        if best > 0:
            candidate = _re.sub(r"(?:\s+\d+\.\s*)+$", "", t[:best]).strip()
            if candidate:
                return candidate
        return t.rstrip(":;, ") + "."

    def _generate_with_deltas(
        self,
        prompt_str: str,
        deltas: Optional[Dict[int, Any]] = None,
        max_new_tokens: int = 185,
    ) -> Tuple[str, Any]:
        """Generate text with optional per-layer residual neuron tweaks and capture final-layer state."""
        torch = self.torch
        enc = self.tokenizer(prompt_str, return_tensors="pt", truncation=True, max_length=1200)
        enc = {k: v.to(self.device) for k, v in enc.items()}
        input_len = int(enc["input_ids"].shape[1])

        hooks = []
        last_layer_idx = self.target_layers[-1]
        captured_final: List[Any] = []

        if deltas:
            for l_idx, vec in deltas.items():
                vec_dev = vec.to(device=self.device, dtype=next(self.model.parameters()).dtype)

                def make_steer_hook(dv: Any, is_last: bool):
                    def _hook(_mod, _inp, out):
                        if isinstance(out, tuple):
                            hs = out[0] + dv.view(1, 1, -1)
                            if is_last and not captured_final:
                                captured_final.append(hs[0, -1, :].detach().float().cpu())
                            return (hs,) + out[1:]
                        hs = out + dv.view(1, 1, -1)
                        if is_last and not captured_final:
                            captured_final.append(hs[0, -1, :].detach().float().cpu())
                        return hs
                    return _hook

                hooks.append(self.layers[l_idx].register_forward_hook(make_steer_hook(vec_dev, l_idx == last_layer_idx)))
        else:
            def _capture_hook(_mod, _inp, out):
                hs = out[0] if isinstance(out, tuple) else out
                if not captured_final:
                    captured_final.append(hs[0, -1, :].detach().float().cpu())

            hooks.append(self.layers[last_layer_idx].register_forward_hook(_capture_hook))

        try:
            with torch.no_grad():
                out_ids = self.model.generate(
                    **enc,
                    max_new_tokens=max(40, min(260, int(max_new_tokens))),
                    do_sample=False,
                    repetition_penalty=1.12,
                    pad_token_id=self.tokenizer.pad_token_id,
                    eos_token_id=self.tokenizer.eos_token_id,
                )
        finally:
            for h in hooks:
                h.remove()

        gen_ids = out_ids[0][input_len:]
        text = self._trim_complete_sentence(self.tokenizer.decode(gen_ids, skip_special_tokens=True))
        final_vec = captured_final[0] if captured_final else torch.zeros(self.hidden_size)
        return text, final_vec

    def run_reads(self, req: Dict[str, Any]) -> Dict[str, Any]:
        """Same facts, same audience, two internal states: generous vs skeptical (skepticism vector -/+)."""
        t0 = time.monotonic()
        facts = str(req.get("facts") or "").strip()
        if not facts:
            return {"ok": False, "error": "facts is required"}
        alpha = float(req.get("alpha", 0.6))
        dial = abs(float(req.get("dial", 1.0)))
        out: Dict[str, Any] = {}
        for raw in req.get("lenses") or ["career", "founder", "visa", "shadow"]:
            lk = "shadow" if str(raw) == "privacy" else str(raw)
            if lk not in _READ_AUDIENCE:
                continue
            prompt = read_prompt(self.tokenizer, facts, lk)
            pair = {}
            for mood, skep in (("generous", -dial), ("skeptical", dial)):
                deltas, _ = self._build_delta_vectors(lens=lk, alpha=alpha, skepticism=skep, top_k=int(req.get("topK", 96)),
                                                      manual_neurons=[])
                text, _ = self._generate_with_deltas(prompt, deltas=deltas, max_new_tokens=int(req.get("maxNewTokens", 72)))
                pair[mood] = text
            out[lk] = {"lens": lk, "audience": LENS_LABELS[lk], **pair}
        return {"ok": True, "engine": "qwen-steered-reads", "modelId": self.model_id, "device": self.device,
                "reads": out, "elapsedMs": int((time.monotonic() - t0) * 1000)}

    def info(self) -> Dict[str, Any]:
        return {
            "ok": True,
            "available": True,
            "modelId": self.model_id,
            "device": self.device,
            "arch": self.arch,
            "numLayers": self.num_layers,
            "hiddenSize": self.hidden_size,
            "targetLayers": self.target_layers,
            "lenses": ["career", "founder", "visa", "shadow"],
            "axes": list(self.vectors.keys()),
            "cacheFile": str(self._cache_file()),
        }

    def run_perspectives(self, req: Dict[str, Any]) -> Dict[str, Any]:
        torch = self.torch
        t0 = time.monotonic()
        footprint_text = str(req.get("footprintText") or "").strip()
        if not footprint_text:
            return {"ok": False, "error": "footprintText is required"}

        lenses = req.get("lenses") or ["career", "founder", "visa", "shadow"]
        alpha = float(req.get("alpha", 1.15))
        skepticism = float(req.get("skepticism", 0.1))
        top_k = int(req.get("topK", 96))
        mode = str(req.get("mode") or "hybrid")
        if mode not in ("pure_neuron", "hybrid"):
            mode = "hybrid"
        include_baseline = bool(req.get("includeBaseline", False))
        max_new_tokens = int(req.get("maxNewTokens", 145))
        manual_neurons = req.get("manualNeurons") or []

        # Baseline (alpha=0, neutral prompt): full decode only when requested, else fast 1-step forward pass
        base_prompt = self._format_prompt(footprint_text, lens="career", mode="pure_neuron")
        base_t0 = time.monotonic()
        if include_baseline:
            base_text, base_vec = self._generate_with_deltas(base_prompt, deltas=None, max_new_tokens=max_new_tokens)
        else:
            base_text = ""
            base_vec = self._last_token_hidden(base_prompt).get(self.target_layers[-1], torch.zeros(self.hidden_size))
        base_ms = int((time.monotonic() - base_t0) * 1000)

        perspectives: Dict[str, Dict[str, Any]] = {}
        for raw_lens in lenses:
            lk = "shadow" if str(raw_lens).lower() == "privacy" else str(raw_lens).lower()
            if lk not in ("career", "founder", "visa", "shadow"):
                continue
            lt0 = time.monotonic()
            deltas, top_neurons = self._build_delta_vectors(
                lens=lk,
                alpha=alpha,
                skepticism=skepticism,
                top_k=top_k,
                manual_neurons=manual_neurons,
            )
            prompt = self._format_prompt(footprint_text, lens=lk, mode=mode)
            steered_text, steered_vec = self._generate_with_deltas(prompt, deltas=deltas, max_new_tokens=max_new_tokens)

            cos_sim = float(
                torch.nn.functional.cosine_similarity(
                    base_vec.unsqueeze(0), steered_vec.unsqueeze(0)
                ).item()
            )
            cos_dist = max(0.0, round(1.0 - cos_sim, 5))
            l2_shift = round(float((steered_vec - base_vec).norm().item()), 4)

            perspectives[lk] = {
                "lens": lk,
                "audience": LENS_LABELS[lk],
                "text": steered_text,
                "alpha": round(alpha, 3),
                "skepticism": round(skepticism, 3),
                "topK": top_k,
                "mode": mode,
                "targetLayers": self.target_layers,
                "topNeurons": top_neurons,
                "cosineDistance": cos_dist,
                "l2Shift": l2_shift,
                "elapsedMs": int((time.monotonic() - lt0) * 1000),
            }

        return {
            "ok": True,
            "engine": "qwen-neuron-steered",
            "modelId": self.model_id,
            "device": self.device,
            "numLayers": self.num_layers,
            "hiddenSize": self.hidden_size,
            "targetLayers": self.target_layers,
            "mode": mode,
            "baseline": {"text": base_text, "alpha": 0.0, "elapsedMs": base_ms} if include_baseline else None,
            "perspectives": perspectives,
            "totalElapsedMs": int((time.monotonic() - t0) * 1000),
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="Optic Qwen Neuron Steering Worker")
    parser.add_argument("--model", default=DEFAULT_MODEL_ID)
    parser.add_argument("--cache-dir", default="")
    parser.add_argument("--serve-stdio", action="store_true", help="Run persistent JSON-lines stdio worker")
    parser.add_argument("--info", action="store_true", help="Print engine info and exit")
    parser.add_argument("--json-stdin", action="store_true", help="Read one JSON request from stdin and respond")
    args = parser.parse_args()

    cache_dir = Path(args.cache_dir) if args.cache_dir else None
    engine = QwenNeuronSteeringEngine(model_id=args.model, cache_dir=cache_dir)

    if args.info:
        print(json.dumps(engine.info(), ensure_ascii=False), flush=True)
        return

    if args.json_stdin:
        req = json.loads(sys.stdin.read() or "{}")
        resp = engine.info() if req.get("cmd") == "info" else engine.run_perspectives(req)
        print(json.dumps(resp, ensure_ascii=False), flush=True)
        return

    if args.serve_stdio:
        # Signal readiness immediately once model + vectors are loaded
        print(json.dumps({"ready": True, **engine.info()}, ensure_ascii=False), flush=True)
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                req = json.loads(line)
                cmd = req.get("cmd") or "perspectives"
                if cmd == "ping" or cmd == "info":
                    resp = engine.info()
                elif cmd == "reads":
                    resp = engine.run_reads(req)
                elif cmd == "shutdown":
                    print(json.dumps({"ok": True, "shutdown": True}), flush=True)
                    break
                else:
                    resp = engine.run_perspectives(req)
            except Exception as exc:  # noqa: BLE001
                resp = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
            print(json.dumps(resp, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
