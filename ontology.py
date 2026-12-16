"""Optic's footprint ontology: what a "footprint" is made of, as a typed graph.

Why a graph? A footprint is not a list of posts. The risks and strengths that
matter (a claim nobody can corroborate, two accounts that are trivially
linkable, a private email behind a public commit) are *relationships* between
things. Modelling them explicitly lets the local engine reason offline, lets
every finding point to its evidence, and lets us hand an outside model a small,
redacted structure instead of raw text.

Node types
----------
Person        the user (exactly one; first-party only)
Identity      a handle or name the user goes by (``@jane`` on a platform)
Surface       a public place that shows an identity (profile page, website)
Artifact      a thing that was written or published (repo, post, document)
Claim         a statement about the user (role, degree, project) with dates
Organization  employer, school, project, community named in a claim
Topic         a skill, subject or theme (Rust, privacy, immigration)
ContactPoint  email, phone, domain or location that can reach or place the user
Credential    a secret or token that should never be public
Archive       a preserved copy of a surface (Internet Archive, breach dump)
Audience      who is reading (recruiter, investor, visa officer, stranger)
Signal        what the user *intends* to be read as, per lens
Finding       a grounded observation, always linked to its evidence

Relations
---------
owns            Person → Identity
appears_on      Identity → Surface
published       Surface/Identity → Artifact
claims          Artifact → Claim
at              Claim → Organization
mentions        Artifact/Claim → Topic | ContactPoint | Organization
demonstrates    Artifact → Topic          (shipped work, not just words)
links_to        Surface/Identity → Surface/Identity  (rel=me, Gravatar, blog)
same_handle     Identity ↔ Identity       (handle reuse: linkability)
corroborates    Claim ↔ Claim | Artifact  (independent sources agree)
contradicts     Claim ↔ Claim             (dates/titles disagree)
exposes         Artifact/Surface → ContactPoint | Credential
archived_in     Surface → Archive
reads_as        Audience → Signal         (what this audience infers)
supports        Claim/Artifact/Topic → Signal
undermines      Finding → Signal
evidences       Artifact/Surface → Finding

Every node and edge carries provenance: where it came from, in which phase
(``local`` = built with no network at all, ``external`` = added afterwards from
public sources), and a confidence.
"""

from __future__ import annotations

import hashlib
import ipaddress
import re
import urllib.parse
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from . import detectors as det
from .consistency import _jaccard, extract_timeline_entries
from .lenses import LENSES

NODE_TYPES = ("Person", "Identity", "Surface", "Artifact", "Claim", "Organization", "Topic",
              "ContactPoint", "Credential", "Archive", "Audience", "Signal", "Finding")
RELATIONS = ("owns", "appears_on", "published", "claims", "at", "mentions", "demonstrates", "links_to",
             "same_handle", "corroborates", "contradicts", "exposes", "archived_in", "reads_as",
             "supports", "undermines", "evidences")

PHASE_LOCAL = "local"
PHASE_EXTERNAL = "external"


def nid(kind: str, *parts: str) -> str:
    h = hashlib.sha1("|".join(p.lower() for p in parts).encode()).hexdigest()[:10]
    return f"{kind[:3].lower()}_{h}"


@dataclass
class Node:
    id: str
    type: str
    label: str
    props: Dict[str, Any] = field(default_factory=dict)
    source: str = ""
    phase: str = PHASE_LOCAL
    confidence: float = 0.8

    def to_dict(self) -> Dict[str, Any]:
        return {"id": self.id, "type": self.type, "label": self.label, "props": self.props,
                "source": self.source, "phase": self.phase, "confidence": round(self.confidence, 2)}


@dataclass
class Edge:
    src: str
    rel: str
    dst: str
    source: str = ""
    phase: str = PHASE_LOCAL
    confidence: float = 0.8

    def to_dict(self) -> Dict[str, Any]:
        return {"src": self.src, "rel": self.rel, "dst": self.dst, "source": self.source,
                "phase": self.phase, "confidence": round(self.confidence, 2)}


class FootprintGraph:
    def __init__(self) -> None:
        self.nodes: Dict[str, Node] = {}
        self.edges: Dict[Tuple[str, str, str], Edge] = {}

    # ── mutation (idempotent) ────────────────────────────────────────────
    def node(self, type_: str, label: str, *, key: Optional[str] = None, props: Optional[Dict[str, Any]] = None,
             source: str = "", phase: str = PHASE_LOCAL, confidence: float = 0.8) -> Node:
        assert type_ in NODE_TYPES, type_
        n = self.nodes.get(nid(type_, key or label))
        if n is None:
            n = Node(nid(type_, key or label), type_, label, dict(props or {}), source, phase, confidence)
            self.nodes[n.id] = n
        else:
            n.props.update(props or {})
            n.confidence = max(n.confidence, confidence)
        return n

    def edge(self, src: Node | str, rel: str, dst: Node | str, *, source: str = "", phase: str = PHASE_LOCAL,
             confidence: float = 0.8) -> Optional[Edge]:
        assert rel in RELATIONS, rel
        s = src.id if isinstance(src, Node) else src
        d = dst.id if isinstance(dst, Node) else dst
        if s == d or s not in self.nodes or d not in self.nodes:
            return None
        key = (s, rel, d)
        if key not in self.edges:
            self.edges[key] = Edge(s, rel, d, source, phase, confidence)
        return self.edges[key]

    # ── queries ──────────────────────────────────────────────────────────
    def of_type(self, t: str) -> List[Node]:
        return [n for n in self.nodes.values() if n.type == t]

    def out(self, node: Node | str, rel: Optional[str] = None) -> List[Node]:
        i = node.id if isinstance(node, Node) else node
        return [self.nodes[e.dst] for e in self.edges.values() if e.src == i and (rel is None or e.rel == rel)]

    def inc(self, node: Node | str, rel: Optional[str] = None) -> List[Node]:
        i = node.id if isinstance(node, Node) else node
        return [self.nodes[e.src] for e in self.edges.values() if e.dst == i and (rel is None or e.rel == rel)]

    def to_dict(self) -> Dict[str, Any]:
        return {"nodes": [n.to_dict() for n in self.nodes.values()],
                "edges": [e.to_dict() for e in self.edges.values()],
                "counts": self.counts()}

    def counts(self) -> Dict[str, int]:
        out: Dict[str, int] = {}
        for n in self.nodes.values():
            out[n.type] = out.get(n.type, 0) + 1
        return out


# ── deep local reading ───────────────────────────────────────────────────
# Skills/topics Optic can recognise offline. Open vocabulary, easily extended.
TOPIC_LEXICON: Dict[str, Tuple[str, ...]] = {
    "Python": ("python", "django", "flask", "fastapi", "pandas"),
    "TypeScript / JavaScript": ("typescript", "javascript", "node.js", "react", "next.js"),
    "Rust": ("rust", "cargo"),
    "Go": ("golang", " go ", "goroutine"),
    "Machine learning": ("machine learning", "deep learning", "pytorch", "tensorflow", "llm", "transformer"),
    "AI agents": ("agent", "agentic", "hermes", "tool use", "mcp"),
    "Distributed systems": ("distributed", "kubernetes", "kafka", "consensus", "microservice"),
    "Data engineering": ("etl", "airflow", "spark", "warehouse", "dbt", "sql"),
    "Security & privacy": ("security", "privacy", "encryption", "zero-knowledge", "compliance", "gdpr"),
    "Quant / trading": ("trading", "backtest", "quant", "alpha", "portfolio"),
    "Product & founding": ("founder", "startup", "co-founder", "product", "launch", "mvp", "customers"),
    "Research": ("research", "paper", "publication", "arxiv", "thesis"),
    "Design": ("design system", "figma", "ux", "ui design"),
}
_ORG_SPLIT = re.compile(r"\s+(?:at|@)\s+|\s*[|,–—]\s*|\s+-\s+")
_ROLE_WORDS = re.compile(
    r"\b(engineer|developer|architect|manager|director|founder|co-?founder|ceo|cto|vp|lead|principal|staff|senior|"
    r"analyst|scientist|designer|consultant|intern|student|researcher|fellow|associate|advisor|head of|product)\b", re.I)
_SCHOOL_RX = re.compile(r"\b(university|college|institute|school|b\.?s\.?|m\.?s\.?|b\.?tech|ph\.?d|degree)\b", re.I)

_PUBLIC_URL_RX = re.compile(r"https?://[A-Za-z0-9.\[\]:-]+\.[A-Za-z0-9]{2,}(?:/[^\s<>'\"()\[\],;`]*)?", re.I)
_SKIP_LINK_HOSTS = {
    "localhost", "127.0.0.1", "0.0.0.0", "w3.org", "www.w3.org", "schema.org",
    "xmlns.com", "example.com", "example.org", "example.net", "fonts.googleapis.com",
    "hooks.slack.com", "hooks.zapier.com",
}
_SKIP_LINK_HOST_SUFFIXES = (
    ".local", ".internal", ".localhost", ".lan", ".home", ".corp",
)
_SECRET_URL_PATH_RX = re.compile(r"/(?:api/)?webhooks?/|/services/t[a-z0-9]+/b[a-z0-9]+/", re.I)
_SECRET_WEBHOOK_URL_RX = re.compile(
    r"https?://(?:hooks\.(?:slack|zapier)\.com/[^\s<>'\"()\[\]]+|[^\s<>'\"()\[\]]+/(?:api/)?webhooks?/[^\s<>'\"()\[\]]+)",
    re.I,
)
_URL_QUERY_SECRET_RX = re.compile(r"(https?://[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?:/[^\s<>'\"()\[\]?#]*)?)\?[^\s<>'\"()\[\]]+", re.I)
_EMAIL_SCRUB_RX = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_SCRUB_RX = re.compile(r"(?<!\d)(?:\+\d{1,3}[\s.-]?)?(?:\(\d{3}\)|\d{3})[\s.-]\d{3}[\s.-]\d{4}(?!\d)")


def scrub_sensitive_text(text: str) -> str:
    """Strip emails, phone numbers, webhook secrets, URL query strings, and credentials while keeping public handles/links."""
    s = _SECRET_WEBHOOK_URL_RX.sub("[SECRET_URL]", text or "")
    s = _URL_QUERY_SECRET_RX.sub(r"\1", s)
    s = _EMAIL_SCRUB_RX.sub("[EMAIL]", s)
    s = _PHONE_SCRUB_RX.sub("[PHONE]", s)
    for _lbl, rx in det._SECRET_PATTERNS:
        s = rx.sub("[SECRET]", s)
    return s
_PROFILE_URL_TEMPLATES: Dict[str, str] = {
    "github": "https://github.com/{h}",
    "x": "https://x.com/{h}",
    "twitter": "https://x.com/{h}",
    "reddit": "https://www.reddit.com/user/{h}",
    "hackernews": "https://news.ycombinator.com/user?id={h}",
    "bluesky": "https://bsky.app/profile/{h}",
    "linkedin": "https://www.linkedin.com/in/{h}",
    "instagram": "https://www.instagram.com/{h}",
    "youtube": "https://www.youtube.com/@{h}",
    "medium": "https://medium.com/@{h}",
    "substack": "https://{h}.substack.com",
}


def profile_url_for(platform: str, handle: str) -> str:
    plat = (platform or "").strip().lower()
    h = (handle or "").strip().lstrip("@")
    if not h:
        return ""
    if plat == "bluesky" and "." not in h:
        h = f"{h}.bsky.social"
    if plat == "mastodon" and "@" in h:
        user, inst = h.split("@", 1)
        return f"https://{inst}/@{user}"
    tmpl = _PROFILE_URL_TEMPLATES.get(plat)
    return tmpl.format(h=h) if tmpl else ""


def extract_public_urls(text: str, *, limit: int = 12) -> List[str]:
    """Extract safe, non-sensitive public URLs (strips query strings/fragments, skips private hosts & secret webhooks)."""
    out: List[str] = []
    seen: Set[str] = set()
    for raw in _PUBLIC_URL_RX.findall(text or ""):
        cleaned = raw.rstrip(".,;:!?)'\"]")
        try:
            p = urllib.parse.urlparse(cleaned)
        except ValueError:
            continue
        host = (p.hostname or "").lower()
        if not host or host in _SKIP_LINK_HOSTS or host.endswith(_SKIP_LINK_HOST_SUFFIXES):
            continue
        try:
            ip = ipaddress.ip_address(host)
            if (
                ip.is_private
                or ip.is_loopback
                or ip.is_link_local
                or ip.is_multicast
                or ip.is_reserved
                or ip.is_unspecified
            ):
                continue
        except ValueError:
            if "." not in host:
                continue
        # Strip query params & fragments so signed URLs / invite tokens / session keys are never kept.
        path = p.path.rstrip("/")
        if _SECRET_URL_PATH_RX.search(path + "/"):
            continue
        safe = f"{p.scheme.lower()}://{host}{path}"
        if any(rx.search(safe) for _lbl, rx in det._SECRET_PATTERNS):
            continue
        if safe not in seen:
            seen.add(safe)
            out.append(safe)
            if len(out) >= limit:
                break
    return out


def topics_in(text: str) -> List[str]:
    low = " " + (text or "").lower() + " "
    return [t for t, kws in TOPIC_LEXICON.items() if any(k in low for k in kws)]


def _split_role_org(label: str) -> Tuple[str, Optional[str]]:
    parts = [p.strip() for p in _ORG_SPLIT.split(label) if p.strip()]
    role = next((p for p in parts if _ROLE_WORDS.search(p)), parts[0] if parts else label)
    org = next((p for p in parts if p != role and not _ROLE_WORDS.search(p)), None)
    return role[:80], (org[:80] if org else None)


def build_local_graph(
    *,
    lens: str,
    intended_signal: str,
    self_name: Optional[str],
    identity: Dict[str, Any],
    documents: Dict[str, str],            # {"Resume": text, "LinkedIn export": text, "Hermes memory": text}
    repos: List[Dict[str, Any]],
    snippets: List[Dict[str, Any]],       # already-redacted archive/local snippets
) -> FootprintGraph:
    """Build the whole graph from local material only. Makes **no network calls**."""
    g = FootprintGraph()
    me = g.node("Person", "You", key="self", props={"name": self_name or None}, source="local", confidence=1.0)

    # Identities and surfaces the user already told their own machine about
    ident_nodes: Dict[str, List[Node]] = {}
    for h in identity.get("handles") or []:
        purl = h.get("url") or profile_url_for(h["platform"], h["handle"])
        props: Dict[str, Any] = {"platform": h["platform"], "handle": h["handle"]}
        if purl:
            props["url"] = purl
        idn = g.node("Identity", f"@{h['handle']} ({h['platform']})", key=f"{h['platform']}:{h['handle']}",
                     props=props, source="local-config")
        g.edge(me, "owns", idn, source="local-config")
        ident_nodes.setdefault(h["handle"].lower(), []).append(idn)
    for handle, group in ident_nodes.items():  # handle reuse = linkability
        for a in group:
            for b in group:
                if a.id < b.id:
                    g.edge(a, "same_handle", b, source="handle-match", confidence=0.9)
    for url in identity.get("websites") or []:
        s = g.node("Surface", url, key=url, props={"kind": "website", "url": url}, source="local-config")
        g.edge(me, "owns", s, source="local-config")
    if identity.get("emailDomain"):
        cp = g.node("ContactPoint", f"email @{identity['emailDomain']}", key="emaildomain",
                    props={"kind": "email-domain", "domain": identity["emailDomain"]}, source="git-config")
        g.edge(me, "owns", cp, source="git-config")

    # Documents → Artifacts → Claims → Organizations / Topics
    claims_by_doc: Dict[str, List[Tuple[Node, Any]]] = {}
    for doc_name, text in documents.items():
        if not (text or "").strip():
            continue
        art = g.node("Artifact", doc_name, key=f"doc:{doc_name}", props={"kind": "document", "chars": len(text)}, source="local-file")
        g.edge(me, "published" if doc_name != "Hermes memory" else "owns", art, source="local-file")
        for t in topics_in(text):
            topic = g.node("Topic", t, key=t, source="lexicon")
            g.edge(art, "mentions", topic, source="lexicon", confidence=0.7)
        for f in (det.detect_secrets(text, platform=doc_name, source_url=doc_name, prefix=f"doc-{doc_name[:3]}")
                  + det.detect_location_overshare(text, platform=doc_name, source_url=doc_name, prefix=f"doc-{doc_name[:3]}")):
            _attach_finding(g, art, f, phase=PHASE_LOCAL)
        for em in sorted(set(re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text)))[:3]:
            cp = g.node("ContactPoint", det.email_mask(em), key=f"email:{em.lower()}", props={"kind": "email"}, source="local-file")
            g.edge(art, "exposes", cp, source="local-file")
        for link_url in extract_public_urls(text, limit=8):
            surf = g.node("Surface", link_url, key=link_url, props={"kind": "link", "url": link_url}, source=f"local:{doc_name}")
            g.edge(art, "links_to", surf, source=f"local:{doc_name}")
        if doc_name == "Hermes memory":
            continue  # memory describes context, not dated claims
        entries = extract_timeline_entries(text, doc_name)
        claims_by_doc[doc_name] = []
        for e in entries:
            role, org = _split_role_org(e.label)
            kind = "education" if _SCHOOL_RX.search(e.label) else "role"
            c = g.node("Claim", f"{role}" + (f" · {org}" if org else "") + f" ({e.start_str}–{e.end_str})",
                       key=f"{doc_name}:{e.label}:{e.start_str}:{e.end_str}",
                       props={"kind": kind, "role": role, "org": org, "start": e.start_str, "end": e.end_str,
                              "doc": doc_name, "_orgTokens": e.org_tokens, "_start": list(e.start_ym),
                              "_end": list(e.end_ym) if e.end_ym else None},
                       source="local-file", confidence=0.75)
            g.edge(art, "claims", c, source="local-file")
            if org:
                o = g.node("Organization", org, key=org, props={"kind": "school" if kind == "education" else "employer"}, source="local-file")
                g.edge(c, "at", o, source="local-file")
            for t in topics_in(e.label):
                g.edge(c, "mentions", g.node("Topic", t, key=t, source="lexicon"), source="lexicon", confidence=0.7)
            claims_by_doc[doc_name].append((c, e))

    # Cross-document: do independent documents agree?
    names = list(claims_by_doc)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            for ca, ea in claims_by_doc[a]:
                best: Optional[Tuple[float, Node, Any]] = None
                for cb, eb in claims_by_doc[b]:
                    j = _jaccard(ea.org_tokens, eb.org_tokens)
                    if j >= 0.5 and (best is None or j > best[0]):
                        best = (j, cb, eb)
                if not best:
                    continue
                _, cb, eb = best
                same_start = abs((ea.start_ym[0] * 12 + ea.start_ym[1]) - (eb.start_ym[0] * 12 + eb.start_ym[1])) <= 1
                if ea.end_ym is None or eb.end_ym is None:
                    same_end = ea.end_ym is None and eb.end_ym is None
                else:
                    same_end = abs((ea.end_ym[0] * 12 + ea.end_ym[1]) - (eb.end_ym[0] * 12 + eb.end_ym[1])) <= 1
                if same_start and same_end:
                    g.edge(ca, "corroborates", cb, source="cross-doc", confidence=0.85)
                else:
                    g.edge(ca, "contradicts", cb, source="cross-doc", confidence=0.8)
                    _attach_finding(g, ca, _mismatch_finding(ca, cb, a, b), phase=PHASE_LOCAL)

    # Local repos = shipped work (demonstrates, which is stronger than "mentions")
    for r in repos[:12]:
        art = g.node("Artifact", f"repo: {r.get('name')}", key=f"repo:{r.get('name')}", props={"kind": "repo"}, source="local-git")
        g.edge(me, "published", art, source="local-git")
        for t in topics_in(f"{r.get('name', '')} {r.get('summary', '')}"):
            g.edge(art, "demonstrates", g.node("Topic", t, key=t, source="lexicon"), source="lexicon", confidence=0.75)

    # Archive/local snippets (already redacted upstream)
    for s in snippets[:60]:
        plat = str(s.get("platform") or "Archive")
        art = g.node("Artifact", f"{plat} item {s.get('id')}", key=f"snip:{s.get('id')}",
                     props={"kind": "post", "platform": plat, "date": s.get("date"), "excerpt": str(s.get("text") or "")[:240]},
                     source="local-archive", confidence=0.7)
        g.edge(me, "published", art, source="local-archive")
        txt = str(s.get("text") or "")
        for t in topics_in(txt):
            g.edge(art, "mentions", g.node("Topic", t, key=t, source="lexicon"), source="lexicon", confidence=0.6)
        for f in (det.detect_secrets(txt, platform=plat, source_url=str(s.get("sourceFile") or ""), prefix=f"s{s.get('id')}")
                  + det.detect_sensitive_topics(txt, platform=plat, source_url=str(s.get("sourceFile") or ""), prefix=f"s{s.get('id')}")
                  + det.detect_location_overshare(txt, platform=plat, source_url=str(s.get("sourceFile") or ""), prefix=f"s{s.get('id')}")):
            _attach_finding(g, art, f, phase=PHASE_LOCAL)

    _wire_signal(g, me, lens, intended_signal)
    return g


def _mismatch_finding(ca: Node, cb: Node, doc_a: str, doc_b: str) -> det.Finding:
    """A concrete, fixable date mismatch. Role, employer and dates only: the same facts a public profile shows."""
    org = ca.props.get("org") or cb.props.get("org") or ca.props.get("role") or "one role"
    span_a = f"{ca.props.get('start')}–{ca.props.get('end')}"
    span_b = f"{cb.props.get('start')}–{cb.props.get('end')}"
    which = "start" if ca.props.get("start") != cb.props.get("start") else "end"
    return det.Finding(
        id=f"mismatch-{nid('x', ca.id, cb.id)}", kind="mismatch", severity="medium", platform=f"{doc_a} vs {doc_b}",
        title=f"Your {doc_a.lower()} and {doc_b} disagree on when you {'started' if which == 'start' else 'left'} at {org}",
        why=f"{doc_a}: {span_a}. {doc_b}: {span_b}. Recruiters and background checks compare the two, "
            "and a mismatch reads as careless or invites questions.",
        fix="Check an offer letter or first payslip for the real month, then make both say the same thing.",
        excerpt=f"{span_a} vs {span_b}", verdict="Fix Fact / Date Mismatch")


_POINT_DONT_COPY = {"location", "sensitive_topic"}


def _attach_finding(g: FootprintGraph, evidence: Node, f: det.Finding, *, phase: str) -> Node:
    # Health, beliefs, home address, travel plans: say where it is, never store the words.
    if f.kind in _POINT_DONT_COPY:
        f.excerpt = f"(in {f.platform}; text not stored)"
    safe_excerpt = f.excerpt if f.kind == "secret" else scrub_sensitive_text(f.excerpt)
    props = {**f.to_dict(), "excerpt": safe_excerpt}
    fn = g.node("Finding", f.title, key=f"{f.id}:{f.title}", phase=phase, source=f.kind,
                props=props, confidence=0.85)
    g.edge(evidence, "evidences", fn, source=f.kind, phase=phase)
    if f.kind == "secret":
        cr = g.node("Credential", safe_excerpt or "credential", key=f"cred:{f.id}:{safe_excerpt}", source="detector", phase=phase)
        g.edge(evidence, "exposes", cr, source="detector", phase=phase)
    return fn


def _wire_signal(g: FootprintGraph, me: Node, lens: str, intended_signal: str) -> None:
    meta = LENSES[lens]
    aud = g.node("Audience", meta["reviewer"], key=f"aud:{lens}", props={"lens": lens}, source="lens")
    sig = g.node("Signal", intended_signal, key=f"sig:{lens}", props={"lens": lens}, source="user")
    g.edge(me, "owns", sig, source="user")
    g.edge(aud, "reads_as", sig, source="lens")
    tokens = {t for t in re.findall(r"[a-z0-9]{4,}", intended_signal.lower())}
    stop = {"with", "that", "this", "from", "clear", "strong", "focused", "person", "profile", "real", "work"}
    tokens -= stop
    for n in list(g.nodes.values()):
        if n.type in ("Topic",):
            label_tokens = set(re.findall(r"[a-z0-9]{4,}", n.label.lower()))
            if label_tokens & tokens:
                g.edge(n, "supports", sig, source="token-match", confidence=0.6)
    for n in g.of_type("Claim"):
        if n.props.get("kind") == "role" and tokens & set(re.findall(r"[a-z0-9]{4,}", n.label.lower())):
            g.edge(n, "supports", sig, source="token-match", confidence=0.6)
    # Shipped work that demonstrates a matching topic is stronger evidence than a mention
    for r in g.of_type("Artifact"):
        if r.props.get("kind") == "repo":
            for t in g.out(r, "demonstrates"):
                if set(re.findall(r"[a-z0-9]{4,}", t.label.lower())) & tokens:
                    g.edges.pop((t.id, "supports", sig.id), None)
                    g.edge(t, "supports", sig, source="demonstrated", confidence=0.85)
    for f in g.of_type("Finding"):
        if f.props.get("severity") in ("high", "medium"):
            g.edge(f, "undermines", sig, source="severity", confidence=0.7)


# ── reading the graph ────────────────────────────────────────────────────
def analyze(g: FootprintGraph) -> Dict[str, Any]:
    """Derive the facts a report is built from. Pure function of the graph."""
    sigs = g.of_type("Signal")
    sig = sigs[0] if sigs else None
    claims = g.of_type("Claim")
    corro = {e.src for e in g.edges.values() if e.rel == "corroborates"} | {e.dst for e in g.edges.values() if e.rel == "corroborates"}
    contra_pairs = [(g.nodes[e.src], g.nodes[e.dst]) for e in g.edges.values() if e.rel == "contradicts"]
    contra_ids = {e.src for e in g.edges.values() if e.rel == "contradicts"} | {e.dst for e in g.edges.values() if e.rel == "contradicts"}
    docs_with_claims = {c.props.get("doc") for c in claims}
    # "Only one document says so" only means something when there is a second document to compare with.
    uncorroborated = [c for c in claims if c.id not in corro and c.id not in contra_ids and c.props.get("kind") == "role"] \
        if len(docs_with_claims) >= 2 else []
    clusters: List[List[Node]] = []
    seen: Set[str] = set()
    for e in g.edges.values():
        if e.rel == "same_handle" and e.src not in seen:
            grp = {e.src, e.dst}
            for e2 in g.edges.values():
                if e2.rel == "same_handle" and (e2.src in grp or e2.dst in grp):
                    grp |= {e2.src, e2.dst}
            seen |= grp
            clusters.append([g.nodes[i] for i in grp])
    findings = g.of_type("Finding")
    by_sev = {s: [f for f in findings if f.props.get("severity") == s] for s in det.SEVERITIES}
    supports = g.inc(sig, "supports") if sig else []
    sources_supporting: Set[str] = set()
    for s in supports:
        sources_supporting.add(str(s.props.get("doc") or s.props.get("platform") or s.source))
    demonstrated = [t for r in g.of_type("Artifact") if r.props.get("kind") == "repo" for t in g.out(r, "demonstrates")]
    return {
        "claims": len(claims),
        "corroboratedClaims": len([c for c in claims if c.id in corro]),
        "uncorroboratedRoles": [c.label for c in uncorroborated][:8],
        "contradictions": [{"a": a.label, "b": b.label, "docA": a.props.get("doc"), "docB": b.props.get("doc")} for a, b in contra_pairs],
        "linkableIdentityClusters": [[n.label for n in grp] for grp in clusters],
        "findingsBySeverity": {k: len(v) for k, v in by_sev.items()},
        "signalSupport": {"supportingNodes": len(supports), "independentSources": len(sources_supporting),
                          "demonstratedTopics": sorted({t.label for t in demonstrated})[:8]},
        "exposedContactPoints": [n.label for n in g.of_type("ContactPoint") if n.props.get("kind") in ("email", "phone")][:6],
        "credentials": len(g.of_type("Credential")),
        "exposureChains": exposure_chains(g),
        "graphMetrics": graph_metrics(g),
        "strengths": strengths(g),
    }


# ── what a stranger can connect, and what already works ──────────────────
_CHAIN_KINDS = {"email_exposure", "location", "secret", "breach", "identity_link", "domain", "pattern_of_life"}


def _surface_name(n: Node) -> str:
    if n.type == "Identity":
        return f"{n.props.get('platform', '').capitalize() or 'an account'} @{n.props.get('handle', '')}".strip()
    return re.sub(r"\s+@", " @", n.label)


def _build_nx_identity_graph(g: FootprintGraph):
    """Build an undirected NetworkX graph over public link/handle edges (BSD-3), or None if unavailable."""
    try:
        import networkx as nx  # type: ignore
    except Exception:
        return None
    nxg = nx.Graph()
    for n in g.nodes.values():
        if n.type in ("Identity", "Surface"):
            nxg.add_node(n.id, label=_surface_name(n), ntype=n.type)
    for e in g.edges.values():
        if e.rel in ("same_handle", "links_to") and e.src in g.nodes and e.dst in g.nodes:
            nxg.add_edge(e.src, e.dst, rel=e.rel)
    return nxg


def graph_metrics(g: FootprintGraph) -> Dict[str, Any]:
    """Compute linkability summary via NetworkX when installed (graceful empty fallback)."""
    nxg = _build_nx_identity_graph(g)
    if nxg is None or nxg.number_of_nodes() == 0:
        return {"engine": "builtin", "components": 0, "hubSurface": None}
    try:
        import networkx as nx  # type: ignore

        comps = [c for c in nx.connected_components(nxg) if len(c) > 1]
        deg = sorted(nxg.degree(), key=lambda kv: kv[1], reverse=True)
        hub = _surface_name(g.nodes[deg[0][0]]) if deg and deg[0][1] >= 2 else None
        return {
            "engine": "networkx",
            "nodes": nxg.number_of_nodes(),
            "edges": nxg.number_of_edges(),
            "linkedClusters": len(comps),
            "largestCluster": max((len(c) for c in comps), default=0),
            "hubSurface": hub,
        }
    except Exception:
        return {"engine": "builtin", "components": 0, "hubSurface": None}


def exposure_chains(g: FootprintGraph, limit: int = 3) -> List[Dict[str, Any]]:
    """Short paths a stranger could follow from one public account to something private.

    Example: "@mona on Bluesky → same username on GitHub → your public commits show m***@gmail.com".
    Uses NetworkX shortest_path (BSD-3) when available, with pure-Python BFS fallback.
    Built only from edges Optic actually observed; no guessing.
    """
    risky: Dict[str, List[Node]] = {}
    for f in g.of_type("Finding"):
        if f.props.get("kind") in _CHAIN_KINDS and f.props.get("severity") in ("high", "medium"):
            for src in g.inc(f, "evidences"):
                if src.type in ("Surface", "Identity"):
                    risky.setdefault(src.id, []).append(f)

    chains: List[Dict[str, Any]] = []
    seen: Set[Tuple[str, str]] = set()
    nxg = _build_nx_identity_graph(g)

    if nxg is not None and risky:
        import networkx as nx  # type: ignore

        starts = [nid_ for nid_ in nxg.nodes() if nxg.degree(nid_) > 0]
        for start_id in starts:
            for target_id, f_list in risky.items():
                if start_id == target_id or target_id not in nxg:
                    continue
                try:
                    path = nx.shortest_path(nxg, source=start_id, target=target_id)
                except nx.NetworkXNoPath:
                    continue
                if len(path) < 2 or len(path) > 4:
                    continue
                for f in f_list:
                    key = (start_id, f.id)
                    if key in seen:
                        continue
                    seen.add(key)
                    steps = [_surface_name(g.nodes[path[0]])]
                    for i in range(len(path) - 1):
                        rel = (nxg.get_edge_data(path[i], path[i + 1]) or {}).get("rel", "links_to")
                        nxt = _surface_name(g.nodes[path[i + 1]])
                        steps.append(f"same username on {nxt}" if rel == "same_handle" else f"which links to {nxt}")
                    steps.append(str(f.props.get("title", "")).rstrip("."))
                    chains.append({"steps": steps, "severity": f.props.get("severity"), "endsAt": f.props.get("kind")})
        chains.sort(key=lambda c: (0 if c["severity"] == "high" else 1, len(c["steps"])))
        return chains[:limit]

    adj: Dict[str, List[Tuple[str, str]]] = {}
    for e in g.edges.values():
        if e.rel in ("same_handle", "links_to"):
            adj.setdefault(e.src, []).append((e.dst, e.rel))
            adj.setdefault(e.dst, []).append((e.src, e.rel))
    starts = [n for n in g.nodes.values() if n.type in ("Identity", "Surface") and n.id in adj]
    for start in starts:
        frontier = [(start.id, [start.id], [])]
        visited = {start.id}
        while frontier:
            nid_, path, rels = frontier.pop(0)
            if nid_ in risky and len(path) > 1:
                for f in risky[nid_]:
                    key = (start.id, f.id)
                    if key in seen:
                        continue
                    seen.add(key)
                    steps = [_surface_name(g.nodes[path[0]])]
                    for i, rel in enumerate(rels):
                        nxt = _surface_name(g.nodes[path[i + 1]])
                        steps.append(f"same username on {nxt}" if rel == "same_handle" else f"which links to {nxt}")
                    steps.append(str(f.props.get("title", "")).rstrip("."))
                    chains.append({"steps": steps, "severity": f.props.get("severity"), "endsAt": f.props.get("kind")})
            if len(path) >= 4:
                continue
            for nb, rel in adj.get(nid_, []):
                if nb not in visited:
                    visited.add(nb)
                    frontier.append((nb, path + [nb], rels + [rel]))
    chains.sort(key=lambda c: (0 if c["severity"] == "high" else 1, len(c["steps"])))
    return chains[:limit]


def strengths(g: FootprintGraph, limit: int = 4) -> List[str]:
    """Plain statements of what already helps, each backed by a node Optic saw."""
    out: List[str] = []
    by_repo: List[Tuple[str, List[str]]] = []
    for r in g.of_type("Artifact"):
        if r.props.get("kind") == "repo":
            topics = sorted({t.label for t in g.out(r, "demonstrates")})
            if topics:
                by_repo.append((r.label.replace("repo: ", ""), topics))
    by_repo.sort(key=lambda kv: -len(kv[1]))
    for name, topics in by_repo[:2]:
        def _lower_topic(x: str) -> str:
            if " " not in x or len(x) < 2 or not x[0].isupper() or not x[1].islower():
                return x
            first_word = x.split()[0]
            if any(c.isupper() for c in first_word[1:]):  # preserve CamelCase like TypeScript
                return x
            return x[0].lower() + x[1:]

        t = [_lower_topic(x) for x in topics[:3]]
        out.append(f"{name} is real, shipped proof of {' and '.join(t) if len(t) < 3 else ', '.join(t[:-1]) + ' and ' + t[-1]}.")
    corro = [e for e in g.edges.values() if e.rel == "corroborates"]
    if corro:
        orgs = sorted({str(g.nodes[e.src].props.get("org") or "") for e in corro if g.nodes[e.src].props.get("org")})
        n = len(corro)
        out.append(f"Your resume and LinkedIn agree on {'a role' if n == 1 else f'{n} roles'}" + (f" ({', '.join(orgs[:3])})." if orgs else "."))
    public = [n for n in g.of_type("Surface") if n.phase == PHASE_EXTERNAL and n.props.get("kind") == "public-profile"]
    clean = [n for n in public if not any(f.props.get("severity") in ("high", "medium") for f in g.out(n, "evidences"))]
    if clean:
        out.append(f"No problems found on {', '.join(_surface_name(n) for n in clean[:3])}.")
    return out[:limit]


def graph_to_findings(g: FootprintGraph) -> List[det.Finding]:
    out: List[det.Finding] = []
    for n in g.of_type("Finding"):
        p = n.props
        out.append(det.Finding(id=p["id"], kind=p["kind"], severity=p["severity"], platform=p["platform"], title=p["title"],
                               why=p["why"], fix=p["fix"], excerpt=p.get("excerpt", ""), source_url=p.get("sourceUrl", ""),
                               date=p.get("date"), verdict=p.get("verdict", "Gradual Review / Archive")))
    return out


def extract_public_inventory(g: FootprintGraph) -> Dict[str, Any]:
    """Return the saved non-sensitive public footprint: handles, websites, and links.

    Explicitly excludes sensitive data (emails, phone numbers, secrets/credentials,
    raw local document text, private excerpts).
    """
    handles: List[Dict[str, Any]] = []
    seen_h: Set[Tuple[str, str]] = set()
    for n in g.of_type("Identity"):
        plat = str(n.props.get("platform") or "").strip()
        handle = str(n.props.get("handle") or "").strip().lstrip("@")
        if not handle:
            continue
        k = (plat.lower(), handle.lower())
        if k in seen_h:
            continue
        seen_h.add(k)
        url = str(n.props.get("url") or profile_url_for(plat, handle))
        handles.append({
            "platform": plat,
            "handle": handle,
            "url": url,
            "source": n.source,
            "phase": n.phase,
        })

    websites: List[str] = []
    links: List[Dict[str, Any]] = []
    seen_w: Set[str] = set()
    seen_l: Set[str] = set()
    for n in g.of_type("Surface"):
        kind = str(n.props.get("kind") or "")
        url = str(n.props.get("url") or "").strip()
        if not url and n.label.startswith(("http://", "https://")):
            url = n.label.strip()
        if not url:
            continue
        if kind == "website":
            if url not in seen_w:
                seen_w.add(url)
                websites.append(url)
        else:
            if url not in seen_l:
                seen_l.add(url)
                links.append({
                    "url": url,
                    "label": n.label,
                    "kind": kind or "link",
                    "source": n.source,
                    "phase": n.phase,
                })

    return {
        "handles": handles[:30],
        "websites": websites[:10],
        "links": links[:30],
    }


def for_external_model(
    g: FootprintGraph,
    *,
    self_name: Optional[str],
    cap_chars: int = 6000,
    include_public_identity: bool = False,
) -> List[Dict[str, Any]]:
    """Reduce the graph to a clean structural view with zero sensitive data.

    Always strips emails, phone numbers, credentials/secrets, and raw local
    excerpts. When ``include_public_identity=True``, preserves non-sensitive
    public identifiers (handles, websites, and public links) alongside claims,
    topics, and findings.
    """
    _phone_rx = re.compile(r"(?<!\d)(?:\+\d{1,3}[\s.-]?)?(?:\(\d{3}\)|\d{3})[\s.-]\d{3}[\s.-]\d{4}(?!\d)")

    def scrub(s: str, *, keep_handles: bool = False) -> str:
        s = re.sub(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "[EMAIL]", s or "")
        s = _phone_rx.sub("[PHONE]", s)
        for _lbl, rx in det._SECRET_PATTERNS:
            s = rx.sub("[SECRET]", s)
        if not keep_handles and self_name:
            for part in [self_name] + [p for p in self_name.split() if len(p) > 2]:
                s = re.sub(re.escape(part), "[SELF]", s, flags=re.I)
        if not keep_handles:
            s = re.sub(r"@\w{2,}", "[HANDLE]", s)
        return s

    items: List[Dict[str, Any]] = []
    if include_public_identity:
        inv = extract_public_inventory(g)
        if inv["handles"]:
            h_desc = ", ".join(
                f"{h['platform']}:@{h['handle']}" + (f" ({h['url']})" if h.get("url") else "")
                for h in inv["handles"][:15]
            )
            items.append({"id": "pub-handles", "platform": "Public Handles", "text": scrub(f"Public handles: {h_desc}", keep_handles=True)})
        if inv["websites"]:
            items.append({"id": "pub-websites", "platform": "Public Websites", "text": scrub("Websites: " + ", ".join(inv["websites"][:6]), keep_handles=True)})
        if inv["links"]:
            l_desc = ", ".join(l["url"] for l in inv["links"][:10])
            items.append({"id": "pub-links", "platform": "Public Links", "text": scrub(f"Linked public pages: {l_desc}", keep_handles=True)})

    for n in g.of_type("Claim"):
        items.append({"id": n.id, "platform": f"Claim ({n.props.get('doc')})", "date": n.props.get("start"),
                      "text": scrub(n.label, keep_handles=include_public_identity)})
    for n in g.of_type("Topic"):
        d = [r.label for r in g.inc(n, "demonstrates")]
        items.append({"id": n.id, "platform": "Topic", "text": f"Topic '{n.label}' — "
                      + (f"demonstrated by {len(d)} shipped artifact(s)" if d else "mentioned only")})
    for n in g.of_type("Finding"):
        items.append({"id": n.id, "platform": n.props.get("platform", "Finding"),
                      "text": scrub(f"{n.props.get('title')}. Severity: {n.props.get('severity')}.", keep_handles=include_public_identity)})
    total, out = 0, []
    for it in items:
        total += len(it["text"])
        if total > cap_chars:
            break
        out.append({**it, "triageScore": 70, "culturalHint": False, "piiPresentOriginally": False, "sourceFile": ""})
    return out


def strip_private_props(g: FootprintGraph) -> None:
    """Drop sensitive/working local data (token lists, raw excerpts, private name), keeping public handles/websites/links."""
    for n in g.nodes.values():
        for k in [k for k in n.props if k.startswith("_")]:
            n.props.pop(k, None)
        if n.type == "Artifact":
            n.props.pop("excerpt", None)
        if n.type == "Finding" and n.props.get("excerpt") and n.props.get("kind") != "secret":
            n.props["excerpt"] = scrub_sensitive_text(str(n.props["excerpt"]))
        if n.type == "Person":
            n.props.pop("name", None)
