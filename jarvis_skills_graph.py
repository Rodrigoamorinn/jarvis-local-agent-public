#!/usr/bin/env python3
"""
============================================================
  JARVIS SKILLS GRAPH - visualizador em grafo das skills.
  Jarvis local agent skill graph

  O QUE FAZ:
    Abre uma janela que desenha, em grafo hub-and-spoke, TODAS
    as skills do diretorio ~/Jarvis/skills/*.toml com suas
    dependencias explicitas (trigger, LLM model, browser profile,
    helper script, actions).

  LEITURA DO GRAFO:
    - Centro         = "Jarvis" (orquestrador).
    - Anel principal = as skills (circulos verde neon).
    - Satelites      = dependencias de cada skill:
        * hexagono = LLM model (skill.model no TOML)
        * quadrado = browser profile (skill.browser_profile)
        * losango  = trigger phrase (skill.triggers.phrases)
        * retangulo arredondado = helper script chamado via shell
        * circulo pequeno = outras actions (response.speak etc)

  INTERACAO:
    - Hover em qualquer no -> destaca conexoes
    - Click numa skill     -> painel lateral com detalhes (steps, path, etc)
    - ESC ou close button  -> fecha

  DEPENDE DE:
    - ~/Jarvis/skills_runtime (pra listar_skills)
    - ~/Jarvis/skills/*.toml   (fonte de verdade)
    - Python 3.11+ (tomllib) OU pacote tomli

  RODAR STANDALONE:
    ~/Jarvis/venv/bin/python ~/Jarvis/jarvis_skills_graph.py

  OU via funcao no terminal do Jarvis:
    jarvis-graph
============================================================
"""
from __future__ import annotations

import math
import sys
import tkinter as tk
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# ---- Import path (pra achar skills_runtime) ----
_JARVIS_HOME = Path.home() / "Jarvis"
if str(_JARVIS_HOME) not in sys.path:
    sys.path.insert(0, str(_JARVIS_HOME))

# ---- tomllib (3.11+) / tomli fallback ----
try:
    import tomllib  # type: ignore
except ImportError:
    try:
        import tomli as tomllib  # type: ignore
    except ImportError:
        print("[erro] Precisa Python 3.11+ ou pacote 'tomli'.")
        print("  ~/Jarvis/venv/bin/pip install tomli")
        sys.exit(1)


# ============================================================
#  Paleta (mesmo estilo do jarvis_gui.py)
# ============================================================
PALETTE = {
    "bg":           "#000807",
    "bg_panel":     "#020a08",
    "fg":           "#d8fff0",
    "fg_dim":       "#4fbfa8",
    "hub":          "#00e5ff",   # centro (Jarvis)
    "skill":        "#00ffb0",   # anel principal
    "trigger":      "#7be9ff",
    "model":        "#ffaa00",   # LLM = ambar (destaca)
    "browser":      "#26ffb0",
    "helper":       "#1de9b6",
    "action":       "#4fbfa8",
    "edge":         "#0a3a2e",   # aresta normal
    "edge_hl":      "#00ffb0",   # aresta destacada
    "highlight":    "#ff3366",   # vermelho pra nao-skill que o user hover
}

WIN_W, WIN_H = 1200, 780
CENTER = (WIN_W // 2 - 140, WIN_H // 2)   # desloca p/ esq pra deixar espaco pro painel
PANEL_W = 280


# ============================================================
#  Modelo de grafo (nodes + edges)
# ============================================================

class Node:
    __slots__ = ("id", "kind", "label", "x", "y", "parent", "meta", "canvas_ids")

    def __init__(self, nid: str, kind: str, label: str,
                 parent: Optional[str] = None, meta: Optional[Dict[str, Any]] = None):
        self.id = nid
        self.kind = kind         # 'hub' | 'skill' | 'trigger' | 'model' | 'browser' | 'helper' | 'action'
        self.label = label
        self.x = 0.0
        self.y = 0.0
        self.parent = parent     # id do no pai (p/ skills, o hub; p/ sats, a skill)
        self.meta = meta or {}
        self.canvas_ids: List[int] = []   # ids do canvas desse no (p/ highlight/remove)


class Edge:
    __slots__ = ("src", "dst", "canvas_id")

    def __init__(self, src: str, dst: str):
        self.src = src
        self.dst = dst
        self.canvas_id: Optional[int] = None


# ============================================================
#  Parser de skill TOML -> nodes + edges
# ============================================================

def _parse_skill_file(path: Path) -> Dict[str, Any]:
    """Le o TOML e extrai apenas os campos que vao pro grafo."""
    with open(path, "rb") as f:
        data = tomllib.load(f)
    meta = data.get("skill", {}) or {}
    steps = data.get("step", []) or []

    triggers_raw = meta.get("triggers", {}) or {}
    phrases = triggers_raw.get("phrases", []) if isinstance(triggers_raw, dict) else []

    actions: List[Dict[str, Any]] = []
    helpers: List[str] = []
    for i, st in enumerate(steps):
        action = str(st.get("action", "")).strip()
        if not action:
            continue
        actions.append({"i": i, "action": action, "step": st})
        if action == "shell":
            cmd = str(st.get("cmd", ""))
            # tenta extrair o "helper" = ultimo arquivo no cmd (python/bash script)
            tokens = cmd.split()
            for t in reversed(tokens):
                if t.endswith((".py", ".sh")):
                    helpers.append(Path(t).name)
                    break
            else:
                if tokens:
                    helpers.append(tokens[0].split("/")[-1][:30])

    return {
        "name": meta.get("name", path.stem),
        "description": meta.get("description", ""),
        "version": meta.get("version", ""),
        "path": str(path),
        "model": meta.get("model"),                    # pode ser None
        "browser_profile": meta.get("browser_profile"),
        "auto_confirm": bool(meta.get("auto_confirm", False)),
        "requires_confirm": list(meta.get("requires_confirm", []) or []),
        "trigger_phrases": list(phrases),
        "actions": actions,
        "helpers": helpers,
    }


def _listar_tomls(base: Path) -> List[Path]:
    """Lista *.toml ignorando pastas _archived/_exemplos/_helpers."""
    if not base.exists():
        return []
    out = []
    for p in sorted(base.rglob("*.toml")):
        if any(part.startswith("_") for part in p.relative_to(base).parts[:-1]):
            continue
        out.append(p)
    return out


def construir_grafo(skills_dir: Optional[Path] = None
                    ) -> Tuple[Dict[str, Node], List[Edge], List[Dict[str, Any]]]:
    base = Path(skills_dir or (_JARVIS_HOME / "skills"))
    tomls = _listar_tomls(base)
    parsed = [_parse_skill_file(p) for p in tomls]

    nodes: Dict[str, Node] = {}
    edges: List[Edge] = []

    # hub central
    nodes["_hub"] = Node("_hub", "hub", "Jarvis")

    for sk in parsed:
        sid = f"skill::{sk['name']}"
        nodes[sid] = Node(sid, "skill", sk["name"], parent="_hub", meta=sk)
        edges.append(Edge("_hub", sid))

        # LLM model
        if sk.get("model"):
            mid = f"model::{sk['name']}::{sk['model']}"
            nodes[mid] = Node(mid, "model", str(sk["model"]), parent=sid)
            edges.append(Edge(sid, mid))

        # browser profile
        if sk.get("browser_profile"):
            bid = f"browser::{sk['name']}::{sk['browser_profile']}"
            nodes[bid] = Node(bid, "browser", str(sk["browser_profile"]), parent=sid)
            edges.append(Edge(sid, bid))

        # triggers (so primeiros 2 pra nao poluir)
        for t in sk.get("trigger_phrases", [])[:2]:
            tid = f"trig::{sk['name']}::{t}"
            # label curto
            lbl = t if len(t) <= 22 else t[:20] + "..."
            nodes[tid] = Node(tid, "trigger", f'"{lbl}"', parent=sid)
            edges.append(Edge(sid, tid))

        # helpers (scripts shell)
        for h in sk.get("helpers", [])[:2]:
            hid = f"helper::{sk['name']}::{h}"
            nodes[hid] = Node(hid, "helper", h, parent=sid)
            edges.append(Edge(sid, hid))

    return nodes, edges, parsed


# ============================================================
#  Layout radial (hub-and-spoke)
# ============================================================

def _layout(nodes: Dict[str, Node], skills: List[Node],
            cx: float, cy: float,
            r_skill: float = 220, r_sat: float = 100) -> None:
    """Posiciona hub no centro, skills em circulo, satelites em mini-anel."""
    # hub
    hub = nodes["_hub"]
    hub.x, hub.y = cx, cy

    n = max(1, len(skills))
    # angulo inicial em -pi/2 pra primeira skill ficar no topo
    a0 = -math.pi / 2
    step = 2 * math.pi / n

    # agrupa satelites por skill
    sats_por_skill: Dict[str, List[Node]] = {s.id: [] for s in skills}
    for nd in nodes.values():
        if nd.parent and nd.parent in sats_por_skill:
            sats_por_skill[nd.parent].append(nd)

    for i, sk in enumerate(skills):
        a = a0 + i * step
        sk.x = cx + r_skill * math.cos(a)
        sk.y = cy + r_skill * math.sin(a)

        sats = sats_por_skill[sk.id]
        if not sats:
            continue
        # satelites em arco do lado "de fora" do hub
        # faixa angular: ~120 graus centrada no angulo radial da skill
        span = math.pi * 2 / 3
        m = len(sats)
        for j, sat in enumerate(sats):
            # distribui no arco
            if m == 1:
                ang = a
            else:
                ang = a - span / 2 + (j * span / (m - 1))
            sat.x = sk.x + r_sat * math.cos(ang)
            sat.y = sk.y + r_sat * math.sin(ang)


# ============================================================
#  Render em Canvas
# ============================================================

def _draw_hex(canvas: tk.Canvas, x: float, y: float, r: float, **kw) -> int:
    pts = []
    for i in range(6):
        ang = math.pi / 6 + i * math.pi / 3
        pts.extend([x + r * math.cos(ang), y + r * math.sin(ang)])
    return canvas.create_polygon(pts, **kw)


def _draw_diamond(canvas: tk.Canvas, x: float, y: float, r: float, **kw) -> int:
    pts = [x, y - r, x + r, y, x, y + r, x - r, y]
    return canvas.create_polygon(pts, **kw)


def _draw_rounded_rect(canvas: tk.Canvas, x: float, y: float,
                       w: float, h: float, r: float = 6, **kw) -> int:
    # truque: retangulo normal (canvas Tk nao tem cantos redondos nativo sem hack)
    # aqui e versao simplificada, retangulo chapado com bordas
    return canvas.create_rectangle(x - w / 2, y - h / 2, x + w / 2, y + h / 2, **kw)


class SkillsGraphApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        root.title("Jarvis - Skills Graph")
        root.configure(bg=PALETTE["bg"])
        root.geometry(f"{WIN_W}x{WIN_H}")
        root.minsize(900, 600)
        try:
            root.attributes("-alpha", 0.97)
        except Exception:
            pass

        # --- monta modelo ---
        self.nodes, self.edges, self.parsed = construir_grafo()
        self.skills = [n for n in self.nodes.values() if n.kind == "skill"]
        _layout(self.nodes, self.skills, *CENTER)

        # --- header ---
        header = tk.Frame(root, bg=PALETTE["bg"])
        header.pack(fill="x", side="top")
        tk.Label(header, text="SKILLS GRAPH", fg=PALETTE["skill"],
                 bg=PALETTE["bg"], font=("Roboto", 14, "bold")
                 ).pack(side="left", padx=14, pady=8)
        tk.Label(header,
                 text=f"{len(self.skills)} skills  |  "
                      f"{sum(1 for s in self.parsed if s['model'])} com LLM  |  "
                      f"{sum(1 for s in self.parsed if s['browser_profile'])} com browser",
                 fg=PALETTE["fg_dim"], bg=PALETTE["bg"],
                 font=("Roboto", 10)
                 ).pack(side="left", padx=4)
        tk.Label(header, text="ESC pra fechar   |   hover destaca   |   click = detalhes",
                 fg=PALETTE["fg_dim"], bg=PALETTE["bg"],
                 font=("Roboto", 9)).pack(side="right", padx=14)

        # --- container principal: canvas + painel lateral ---
        body = tk.Frame(root, bg=PALETTE["bg"])
        body.pack(fill="both", expand=True)

        self.canvas = tk.Canvas(body, bg=PALETTE["bg"],
                                highlightthickness=0, bd=0)
        self.canvas.pack(side="left", fill="both", expand=True)

        self.panel = tk.Frame(body, bg=PALETTE["bg_panel"], width=PANEL_W)
        self.panel.pack(side="right", fill="y")
        self.panel.pack_propagate(False)

        self._montar_panel_inicial()

        # --- render ---
        self._draw()

        # --- bindings ---
        root.bind("<Escape>", lambda _e: root.destroy())
        self.canvas.bind("<Motion>", self._on_hover)
        self.canvas.bind("<Button-1>", self._on_click)
        self.canvas.bind("<Configure>", self._on_resize)

        self._hover_node: Optional[Node] = None
        self._selected_skill: Optional[str] = None

    # -------- UI auxiliar --------
    def _montar_panel_inicial(self) -> None:
        for c in self.panel.winfo_children():
            c.destroy()
        tk.Label(self.panel, text="DETALHES", fg=PALETTE["skill"],
                 bg=PALETTE["bg_panel"], font=("Roboto", 11, "bold")
                 ).pack(anchor="w", padx=12, pady=(12, 4))
        tk.Label(self.panel,
                 text="Click numa skill (verde) pra ver steps, "
                      "triggers e dependencias aqui.",
                 fg=PALETTE["fg_dim"], bg=PALETTE["bg_panel"],
                 font=("Roboto", 9), wraplength=PANEL_W - 24,
                 justify="left"
                 ).pack(anchor="w", padx=12, pady=4)

        # legenda
        tk.Label(self.panel, text="LEGENDA", fg=PALETTE["fg_dim"],
                 bg=PALETTE["bg_panel"], font=("Roboto", 9, "bold")
                 ).pack(anchor="w", padx=12, pady=(16, 4))
        leg = [
            ("\u25CF Skill",           PALETTE["skill"]),
            ("\u2B22 LLM model",       PALETTE["model"]),
            ("\u25A0 Browser profile", PALETTE["browser"]),
            ("\u25C6 Trigger phrase",  PALETTE["trigger"]),
            ("\u25AD Helper script",   PALETTE["helper"]),
        ]
        for txt, cor in leg:
            tk.Label(self.panel, text=txt, fg=cor,
                     bg=PALETTE["bg_panel"], font=("Roboto", 10)
                     ).pack(anchor="w", padx=14, pady=1)

    def _popular_panel(self, skill: Node) -> None:
        for c in self.panel.winfo_children():
            c.destroy()
        sk = skill.meta

        tk.Label(self.panel, text=sk["name"], fg=PALETTE["skill"],
                 bg=PALETTE["bg_panel"], font=("Roboto", 13, "bold")
                 ).pack(anchor="w", padx=12, pady=(12, 2))
        tk.Label(self.panel, text=f"v{sk['version']}", fg=PALETTE["fg_dim"],
                 bg=PALETTE["bg_panel"], font=("Roboto", 9)
                 ).pack(anchor="w", padx=12)

        desc = sk["description"] or "(sem descricao)"
        tk.Label(self.panel, text=desc, fg=PALETTE["fg"],
                 bg=PALETTE["bg_panel"], font=("Roboto", 10),
                 wraplength=PANEL_W - 24, justify="left"
                 ).pack(anchor="w", padx=12, pady=(8, 6))

        def row(label: str, value: str, cor: str = PALETTE["fg"]) -> None:
            f = tk.Frame(self.panel, bg=PALETTE["bg_panel"])
            f.pack(anchor="w", fill="x", padx=12, pady=1)
            tk.Label(f, text=label, fg=PALETTE["fg_dim"],
                     bg=PALETTE["bg_panel"], font=("Roboto", 9)
                     ).pack(side="left")
            tk.Label(f, text=value, fg=cor, bg=PALETTE["bg_panel"],
                     font=("Roboto", 9), wraplength=PANEL_W - 90,
                     justify="left"
                     ).pack(side="left", padx=6)

        row("model:", sk["model"] or "(nao declarado)",
            PALETTE["model"] if sk["model"] else PALETTE["fg_dim"])
        row("browser:", sk["browser_profile"] or "-",
            PALETTE["browser"] if sk["browser_profile"] else PALETTE["fg_dim"])
        row("auto_confirm:", "sim" if sk["auto_confirm"] else "nao")
        if sk["requires_confirm"]:
            row("confirma:", ", ".join(sk["requires_confirm"][:4]))

        # triggers
        trigs = sk["trigger_phrases"]
        tk.Label(self.panel, text=f"TRIGGERS ({len(trigs)})",
                 fg=PALETTE["fg_dim"], bg=PALETTE["bg_panel"],
                 font=("Roboto", 9, "bold")
                 ).pack(anchor="w", padx=12, pady=(10, 2))
        if not trigs:
            tk.Label(self.panel, text="(nenhum)", fg=PALETTE["fg_dim"],
                     bg=PALETTE["bg_panel"], font=("Roboto", 9)
                     ).pack(anchor="w", padx=18)
        for t in trigs[:6]:
            tk.Label(self.panel, text=f'  "{t}"', fg=PALETTE["trigger"],
                     bg=PALETTE["bg_panel"], font=("Roboto", 9),
                     wraplength=PANEL_W - 30, justify="left"
                     ).pack(anchor="w", padx=12)
        if len(trigs) > 6:
            tk.Label(self.panel, text=f"  +{len(trigs)-6} outros",
                     fg=PALETTE["fg_dim"], bg=PALETTE["bg_panel"],
                     font=("Roboto", 9)).pack(anchor="w", padx=12)

        # steps
        acts = sk["actions"]
        tk.Label(self.panel, text=f"STEPS ({len(acts)})",
                 fg=PALETTE["fg_dim"], bg=PALETTE["bg_panel"],
                 font=("Roboto", 9, "bold")
                 ).pack(anchor="w", padx=12, pady=(10, 2))
        for a in acts:
            tk.Label(self.panel,
                     text=f"  {a['i']+1}. {a['action']}",
                     fg=PALETTE["fg"], bg=PALETTE["bg_panel"],
                     font=("Roboto", 9)
                     ).pack(anchor="w", padx=12)

        # path no final
        tk.Label(self.panel, text="path:", fg=PALETTE["fg_dim"],
                 bg=PALETTE["bg_panel"], font=("Roboto", 9, "bold")
                 ).pack(anchor="w", padx=12, pady=(10, 1))
        tk.Label(self.panel, text=sk["path"].replace(str(Path.home()), "~"),
                 fg=PALETTE["fg_dim"], bg=PALETTE["bg_panel"],
                 font=("Roboto", 8), wraplength=PANEL_W - 24,
                 justify="left"
                 ).pack(anchor="w", padx=12)

    # -------- render --------
    def _draw(self) -> None:
        c = self.canvas
        c.delete("all")
        for nd in self.nodes.values():
            nd.canvas_ids.clear()

        # primeiro as arestas (ficam atras)
        for e in self.edges:
            a, b = self.nodes[e.src], self.nodes[e.dst]
            e.canvas_id = c.create_line(a.x, a.y, b.x, b.y,
                                        fill=PALETTE["edge"], width=1)

        # depois os nos (sobrepoem as arestas)
        for nd in self.nodes.values():
            self._draw_node(nd)

    def _draw_node(self, nd: Node) -> None:
        c = self.canvas
        ids: List[int] = []

        if nd.kind == "hub":
            ids.append(c.create_oval(nd.x - 26, nd.y - 26,
                                     nd.x + 26, nd.y + 26,
                                     fill=PALETTE["hub"], outline=""))
            ids.append(c.create_text(nd.x, nd.y, text="Jarvis",
                                     fill=PALETTE["bg"],
                                     font=("Roboto", 10, "bold")))
        elif nd.kind == "skill":
            ids.append(c.create_oval(nd.x - 32, nd.y - 32,
                                     nd.x + 32, nd.y + 32,
                                     fill=PALETTE["skill"],
                                     outline=PALETTE["fg"], width=1))
            ids.append(c.create_text(nd.x, nd.y, text=nd.label,
                                     fill=PALETTE["bg"],
                                     font=("Roboto", 8, "bold")))
        elif nd.kind == "model":
            ids.append(_draw_hex(c, nd.x, nd.y, 18,
                                 fill=PALETTE["model"], outline=""))
            lbl = nd.label.split("/")[-1][:10]
            ids.append(c.create_text(nd.x, nd.y + 28, text=lbl,
                                     fill=PALETTE["model"],
                                     font=("Roboto", 8)))
        elif nd.kind == "browser":
            ids.append(c.create_rectangle(nd.x - 14, nd.y - 14,
                                          nd.x + 14, nd.y + 14,
                                          fill=PALETTE["browser"], outline=""))
            ids.append(c.create_text(nd.x, nd.y + 24, text=nd.label,
                                     fill=PALETTE["browser"],
                                     font=("Roboto", 8)))
        elif nd.kind == "trigger":
            ids.append(_draw_diamond(c, nd.x, nd.y, 14,
                                     fill=PALETTE["trigger"], outline=""))
            ids.append(c.create_text(nd.x, nd.y + 24, text=nd.label,
                                     fill=PALETTE["trigger"],
                                     font=("Roboto", 8)))
        elif nd.kind == "helper":
            # retangulo compacto + label abaixo (consistente com os outros sats)
            ids.append(c.create_rectangle(nd.x - 16, nd.y - 8,
                                          nd.x + 16, nd.y + 8,
                                          fill=PALETTE["helper"], outline=""))
            ids.append(c.create_text(nd.x, nd.y + 22, text=nd.label,
                                     fill=PALETTE["helper"],
                                     font=("Roboto", 8)))
        else:  # action ou desconhecido
            ids.append(c.create_oval(nd.x - 6, nd.y - 6,
                                     nd.x + 6, nd.y + 6,
                                     fill=PALETTE["action"], outline=""))

        nd.canvas_ids = ids

    # -------- interacao --------
    def _hit_test(self, x: float, y: float) -> Optional[Node]:
        # heuristica: testa distancia pro centro de cada no
        for nd in self.nodes.values():
            if nd.kind == "hub":
                r = 26
            elif nd.kind == "skill":
                r = 32
            elif nd.kind in ("model", "trigger"):
                r = 18
            elif nd.kind in ("browser",):
                r = 16
            elif nd.kind in ("helper",):
                r = 16
            else:
                r = 10
            if (x - nd.x) ** 2 + (y - nd.y) ** 2 <= r * r:
                return nd
        return None

    def _on_hover(self, event) -> None:
        nd = self._hit_test(event.x, event.y)
        if nd is self._hover_node:
            return
        self._hover_node = nd
        # repinta arestas: highlight na do no sob o mouse + parentes
        c = self.canvas
        hl_ids: set = set()
        if nd is not None:
            # ids das arestas que tocam nd
            for e in self.edges:
                if e.src == nd.id or e.dst == nd.id:
                    if e.canvas_id:
                        hl_ids.add(e.canvas_id)
        for e in self.edges:
            if e.canvas_id:
                c.itemconfigure(e.canvas_id,
                                fill=PALETTE["edge_hl"] if e.canvas_id in hl_ids else PALETTE["edge"],
                                width=2 if e.canvas_id in hl_ids else 1)

        self.canvas.configure(
            cursor="hand2" if (nd and nd.kind == "skill") else "arrow"
        )

    def _on_click(self, event) -> None:
        nd = self._hit_test(event.x, event.y)
        if nd and nd.kind == "skill":
            self._selected_skill = nd.id
            self._popular_panel(nd)
        elif nd and nd.kind == "hub":
            self._montar_panel_inicial()

    def _on_resize(self, event) -> None:
        # reposiciona centro baseado no tamanho novo
        new_cx = max(200, event.width // 2 - 20)
        new_cy = max(200, event.height // 2)
        _layout(self.nodes, self.skills, new_cx, new_cy)
        self._draw()


# ============================================================
#  Entry point
# ============================================================

def main() -> int:
    root = tk.Tk()
    try:
        app = SkillsGraphApp(root)
    except Exception as e:
        import traceback
        traceback.print_exc()
        print(f"[erro] falhou ao montar grafo: {e}")
        return 1
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
