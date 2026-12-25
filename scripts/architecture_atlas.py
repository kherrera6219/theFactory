"""Build the offline architecture atlas from local Mermaid, role and pack sources."""

import argparse
import html
import json
import re
import textwrap
import tomllib
from pathlib import Path

from defusedxml import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "docs/atlas"
APP = tomllib.loads((ROOT / "pyproject.toml").read_text("utf8"))["project"]["version"]
SECTIONS = [
    "Architecture",
    "Security & data",
    "Intelligence",
    "Software delivery",
    "Operations",
    "Mind maps",
]
SPECIAL = {"states", "roles", "duties", "packs"}
COLORS = ["#5ee2c0", "#72bbff", "#b6a4ff", "#ffc486", "#86d3fc", "#84e7c6", "#f8a7ad", "#f0d389"]
ESC = html.escape


def read(p):
    return p.read_text(encoding="utf8")


def catalog():
    text = read(ROOT / "docs/engineering-drafts/ROLES.md")
    people = {}
    for line in text.splitlines():
        if line.startswith("| [AGENT-"):
            aid, title, team, tier = [p.strip() for p in line.split("|")[1:5]]
            aid = aid.split("]")[0][1:]
            n = int(aid[6:8])
            detail = text.split("### " + aid + "\n", 1)[1].strip().split("\n")[0]
            people[n] = dict(
                id=aid,
                name=title,
                note=detail.split("**")[-1].strip(" —-") + " · " + team + " · " + tier,
                href="docs/engineering-drafts/ROLES.md#" + aid.lower(),
            )
    assert sorted(people) == list(range(1, 71))
    groups = {}
    for row in text.splitlines():
        if row.startswith("| [AGENT-"):
            n = int(row[9:11])
            team = row.split("|")[3].strip()
            groups.setdefault("Leadership" if n < 3 else team, []).append(people[n])
    tasks = {
        "Plan & design": [1, 2, 9, 42, 43, 44, 45, 51, 52, 53, 57, 58],
        "Build software": [
            12,
            14,
            15,
            16,
            17,
            18,
            20,
            21,
            22,
            23,
            24,
            26,
            27,
            28,
            29,
            30,
            32,
            33,
            34,
            35,
            36,
            37,
            38,
        ],
        "Verify quality": [10, 13, 19, 25, 31, 40, 41, 49, 50, 60],
        "Migrate systems": [39, 46, 47, 48, *range(61, 71)],
        "Security & policy": [5, 8, 56],
        "Operate & deliver": [3, 4, 6, 7, 11, 54, 55, 59],
    }
    assert sorted(v for ids in tasks.values() for v in ids) == sorted(people)
    packs = {}
    titles = dict(
        re.findall(r"^## Phase (\d+)\s+.\s+(.+)$", read(ROOT / "docs/knowledge/README.md"), re.M)
    )
    families = {
        "Planning & teams": [1, 3, 17, 31, 32, 33],
        "Engineering": [2, 5, 7, 12, 19, 20, 21, 22],
        "Modernization": [4, 9, 10, 11, 25],
        "Quality & trust": [8, 13, 15, 23, 24],
        "Design & games": [6, 27, 28, 29],
        "Operations": [14, 16, 18, 26, 30],
    }
    for family, phases in families.items():
        packs[family] = []
        for n in phases:
            path = ROOT / f"knowledge/packs/phase-{n:02}"
            data = json.loads(read(path / "manifest.json"))
            children = []
            for entry in data["entries"]:
                file = path / entry["file"]
                assert file.is_file() and file.resolve().is_relative_to(path.resolve())
                title = re.search(r"^# (.+)$", read(file), re.M)[1]
                title = re.sub(r"^P\d+-\d+\W+", "", title)
                children.append(
                    dict(
                        id=entry["id"],
                        name=title,
                        note=entry["summary"] + " · Agents " + ", ".join(map(str, entry["agents"])),
                        href=file.relative_to(ROOT).as_posix(),
                    )
                )
            packs[family].append(
                dict(
                    id=f"Phase {n}",
                    name=titles[str(n)],
                    note=data["status"].replace("_", " "),
                    children=children,
                )
            )
    leaves = [x for group in packs.values() for pack in group for x in pack["children"]]
    assert (
        len(titles) == sum(map(len, packs.values())) == 33
        and len(leaves) == len({x["id"] for x in leaves}) == 500
    )
    return {
        "roles": groups,
        "duties": {k: [people[n] for n in ids] for k, ids in tasks.items()},
        "packs": packs,
    }


def parse(path):
    text = read(path)
    g = json.loads(text.splitlines()[0][3:])
    assert path.stem == g["id"] and re.fullmatch(r"\d+\.\d+\.\d+", g["version"])
    for k in ("ref", "src"):
        assert (ROOT / g[k]).exists(), g[k]
    labels = re.findall(r'^    n(\d+)\["([^"]+)"\]\n    %% (.+)$', text, re.M)
    assert [int(t[0]) for t in labels] == list(range(len(labels))), path
    g["nodes"] = [dict(name=t, note=d) for _, t, d in labels]
    g["edges"] = [(int(a), int(b)) for a, b in re.findall(r"^    n(\d+) --> n(\d+)$", text, re.M)]
    return g


def expand(g, catalogs, graphs):
    layout = g["layout"]
    if layout == "states":
        rows = re.findall(
            r"^\| (\d+) \| .([A-Z_]+). \| .([A-Z_]+). \| (.+) \|$", read(ROOT / g["ref"]), re.M
        )
        assert len(rows) == 11
        g["nodes"] = [dict(name=b, note=d.replace(chr(96), ""), event=c) for a, b, c, d in rows]
        g["edges"] = [(i, i + 1) for i in range(10)]
    elif layout in catalogs:
        g["nodes"] = g["nodes"][:1]
        g["nodes"][0]["note"] = {
            "roles": "70 roles in 7 groups",
            "duties": "70 roles by responsibility",
            "packs": "33 draft packs / 500 titles",
        }[layout]
        for name, children in catalogs[layout].items():
            count = sum(len(x.get("children", [x])) for x in children)
            note = (
                f"{len(children)} packs · {count} playbooks"
                if layout == "packs"
                else f"{count} registered roles"
            )
            g["nodes"].append(dict(name=name, note=note, children=children))
        g["edges"] = [(0, i) for i in range(1, len(g["nodes"]))]
    elif layout == "map":
        for node in g["nodes"][1:]:
            node["children"] = [
                dict(
                    id="TF-" + key, name=graphs[key]["title"], note=graphs[key]["desc"], target=key
                )
                for key in node["note"].split()
            ]
    n = len(g["nodes"])
    assert {v for edge in g["edges"] for v in edge} == set(range(n)), g["id"]
    g["group"] = 5 if g["id"][0] == "M" else (int(g["id"][1:]) - 1) // 8


def mermaid(g):
    meta = {k: v for k, v in g.items() if k not in ("group", "nodes", "edges", "svg")}
    rows = [
        "%% " + json.dumps(meta, ensure_ascii=False),
        "flowchart " + ("TD" if g["layout"] == "states" else "LR"),
    ]
    for i, node in enumerate(g["nodes"]):
        rows.extend([f'    n{i}["{node["name"]}"]', "    %% " + node["note"]])
    for a, b in g["edges"]:
        rows.append(f"    n{a} --> n{b}")

    def add(parent, items):
        for i, x in enumerate(items):
            child = parent + "_" + str(i)
            label = (x["id"] + " · " + x["name"]).replace('"', "'").replace("\n", " ")
            rows.append(f'    {parent} --> {child}["{label}"]')
            add(child, x.get("children", []))

    for i, node in enumerate(g["nodes"]):
        add("n" + str(i), node.get("children", []))
    return "\n".join(rows) + "\n"


def positions(layout, n):
    if layout in {"hub", "map", "roles", "duties", "packs"}:
        side = (n - 1) // 2
        return [(500, 260)] + [
            (x, 260 + (i - (count - 1) / 2) * (122 if count == 4 else 164))
            for x, count in ((160, side), (840, n - 1 - side))
            for i in range(count)
        ]
    if layout == "parallel":
        return [(143, 103), (143, 365), (500, 132), (500, 388), (857, 365), (857, 103)]
    if layout == "states":
        return [
            (152 + (i % 3 if i // 3 % 2 == 0 else 2 - i % 3) * 348, 67 + i // 3 * 128)
            for i in range(n)
        ]
    return [(158, 132), (500, 132), (842, 132), (842, 388), (500, 388), (158, 388)]


ICONS = [
    "M12 2 22 7 12 12 2 7Z M2 12 12 17 22 12 M2 17 12 22 22 17",
    "M3 5H21V17H3Z M8 21H16 M12 17V21 M7 10 10 12 7 14 M13 14H17",
    "M4 4H10V10H4Z M14 14H20V20H14Z M7 10V17H14 M14 7H20V10",
    "M2 12H6L9 4 14 20 17 12H22",
    "M8 8 3 12 8 16 M16 8 21 12 16 16 M14 4 10 20",
    "M12 2 21 6V12Q20 18 12 22Q4 18 3 12V6Z M8 12 11 15 16 9",
    "M4 6C4 1 20 1 20 6S4 11 4 6V18C4 23 20 23 20 18V6M4 12C4 17 20 17 20 12",
    "M12 2 21 7V17L12 22 3 17V7Z M3 7 12 12 21 7 M12 12V22",
]


def svg(g):
    layout = g["layout"]
    pts = positions(layout, len(g["nodes"]))
    condensed = layout == "states" or len(pts) == 8
    w, h = (256, 96) if condensed else (256, 122)
    ident = g["id"]
    start = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 520" width="1000" height="520" aria-label="{ESC(g["title"])}">'
    parts = [
        start,
        "<title>TF-" + ident + " · " + ESC(g["title"]) + "</title>",
        """<defs>
<pattern id="dot" width="20" height="20" patternUnits="userSpaceOnUse"><circle cx="10" cy="10" r="1" fill="#2a4258"/></pattern>
<marker id="arr" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto"><path d="M0 0L8 4 0 8 2 4Z" fill="#73b9c6"/></marker>
<radialGradient id="bg"><stop stop-color="#132d41"/><stop offset="1" stop-color="#0b192a"/></radialGradient>
</defs><rect width="1000" height="520" fill="url(#bg)"/><rect width="1000" height="520" fill="url(#dot)"/>
<style>text{font-family:Arial,sans-serif;fill:#eff6ff}.small{font-size:14px;fill:#c1d2df}.tag{font:600 11px monospace;letter-spacing:1px}g[data-i]{cursor:pointer;outline:none}g[data-i]:is(:hover,:focus,.on) .card{stroke:#79f7d0;stroke-width:2.5;fill:#193e49}</style>""",
    ]
    for a, b in g["edges"]:
        x, y = pts[a]
        u, v = pts[b]
        if x == u:
            s = 1 if v > y else -1
            d = f"M{x} {y + s * h / 2}V{v - s * (h / 2 + 4)}"
        else:
            s = 1 if u > x else -1
            x += s * w / 2
            u -= s * (w / 2 + 4)
            mid = (x + u) / 2
            d = f"M{x} {y}C{mid} {y} {mid} {v} {u} {v}"
        parts.append(
            f'<path d="{d}" fill="none" stroke="#60a6b8" stroke-width="2" marker-end="url(#arr)"/>'
        )
    for i, (x, y) in enumerate(pts):
        node = g["nodes"][i]
        color = COLORS[i % 8]
        is_root = i == 0 and layout in {"map", "hub", "roles", "duties", "packs"}
        label = (
            "EXPLORE"
            if node.get("children")
            else "CORE"
            if is_root
            else "STEP"
            if layout not in {"hub", "map", "roles", "duties", "packs"}
            else "NODE"
        )
        name = node["name"]
        size = min(19, round(382 / len(name), 1))
        parts.append(f'''<g data-i="{i}" tabindex="0" role="button" aria-label="{ESC(name)}" transform="translate({x - w / 2} {y - h / 2})">
<title>{ESC(node["note"])}</title>
<rect class="card" width="{w}" height="{h}" rx="14" fill="{"#124047" if is_root else "#132a40"}" stroke="{color if is_root else "#35516a"}" stroke-width="1.5"/>
<rect x="15" y="12" width="28" height="28" rx="8" fill="{color}" fill-opacity=".13"/>
<path transform="translate(20 17) scale(.75)" d="{ICONS[i % 8]}" stroke="{color}" fill="none" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
<text x="53" y="31" class="tag" style="fill:{color}">{label}  /  {i + 1:02}</text>
<text x="16" y="61" style="font-size:{size}px;font-weight:600">{ESC(name)}</text>''')
        note = node.get("event", node["note"])
        if layout == "map" and i:
            note = f"{len(node['children'])} linked diagrams"
        for line, t in enumerate(textwrap.wrap(note, width=31)):
            parts.append(
                f'<text x="16" y="{83 + line * 16}" class="small" style="font-size:{12 if condensed else 14}px">{ESC(t)}</text>'
            )
        parts.append("</g>")
    if layout == "states":
        parts.append(
            '<text class="small" x="30" y="446">Optional detour from QUEUED</text><text x="30" y="470">CLARIFYING</text>'
        )
    parts.append("</svg>")
    value = "".join(parts)
    ET.fromstring(value)
    return value


def guide(g):
    code = g["id"]
    rows = [
        f"# TF-{code} · {g['title']}",
        "",
        "Document version: " + g["version"],
        "Last updated: 2026-12-21",
        "Status: " + g["status"],
        "Audience: Operators, evaluators and engineers",
        "",
        f"[Interactive diagram](index.html#{code}) · [Vector image](svg/{code}.svg) · [Mermaid source](source/{code}.mermaid) · [Atlas index](README.md)",
        "",
        g["desc"],
        "",
        f"![{g['title']}](svg/{code}.svg)",
        "",
        "## Reading the diagram",
        "",
    ]
    for node in g["nodes"]:
        rows.append(f"- **{node['name']}** — {node['note']}")
        for item in node.get("children", []):
            if "target" in item:
                rows.append(f"  - [{item['name']}]({item['target']}.md)")
            elif "href" in item:
                rows.append(f"  - [{item['id']}](../../{item['href']}) · {item['name']}")
            else:
                rows.append(
                    f"  - {item['id']} · {item['name']} ({len(item['children'])} playbooks)"
                )
    rows.extend(
        [
            "",
            "## Source references",
            "",
            f"[Engineering guide](../../{g['ref']}) · [Repository source](<../../{g['src']}>)",
            "",
        ]
    )
    return "\n".join(rows)


def build(check):
    catalogs = catalog()
    graphs = {p.stem: parse(p) for p in sorted((BASE / "source").glob("*.mermaid"))}
    assert list(graphs) == [f"D{i:02}" for i in range(1, 41)] + [f"M{i:02}" for i in range(1, 7)]
    results = {}
    toc = [
        "# Architecture atlas",
        "",
        "Document version: 1.0.0",
        "Last updated: 2026-12-21",
        "Status: Reference",
        "Audience: Evaluators, operators and developers",
        "",
        "**[Open the offline explorer](index.html)** · [Master index](../MASTER_INDEX.md) · [Glossary](../GLOSSARY.md)",
        "",
        "Open index.html in a browser. Search by subject, agent ID or playbook. Select a diagram node to inspect it. The explorer works as a single file. Keep the directory structure for relative links to repository documents and code. The ZIP includes offline guidance. Repository links require the source checkout.",
        "",
        "Source review means a reading of this version of the code. Guides show recommended sequences or examples. Proposals do not claim an implemented deployment. Reference maps organize lookup material. No live status is inferred.",
        "",
    ]
    for k, g in graphs.items():
        expand(g, catalogs, graphs)
        g["svg"] = svg(g)
        exported = g["svg"].replace(
            'viewBox="0 0 1000 520" width="1000" height="520"',
            'viewBox="0 -68 1000 588" width="1000" height="588"',
        )
        exported = exported.replace(
            "</svg>",
            f'<rect y="-68" width="1000" height="68" fill="#102439"/><text x="30" y="-26" style="font-size:22px;font-weight:600">TF-{k} / {ESC(g["title"])}</text><text x="970" y="-27" text-anchor="end" class="small">theFactory {APP} / {g["status"]} / v{g["version"]}</text></svg>',
        )
        ET.fromstring(exported)
        results["svg/" + k + ".svg"] = exported + "\n"
        if g["layout"] in SPECIAL:
            results["source/" + k + ".mermaid"] = mermaid(g)
        results[k + ".md"] = guide(g)
        if k in ("D01", "D09", "D17", "D25", "D33", "M01"):
            toc.extend(["## " + SECTIONS[g["group"]], "", "| ID | View | Scope |", "|---|---|---|"])
        toc.append(f"| TF-{k} | [{g['title']}]({k}.md) | {g['status']} |")
        if k in ("D08", "D16", "D24", "D32", "D40", "M06"):
            toc.append("")
    toc.extend(
        [
            "## Maintaining the atlas",
            "",
            "Edit the Mermaid sources in source/. The first comment holds metadata, each node has a following description comment, and edges use numeric node IDs. Preserve node count and order for the layout. For the four data-driven views D03, D05, M02 and M03, edit the underlying roster, lifecycle or pack catalog. Their source files are regenerated. Edit M01, M04, M05 and M06 branch comments to change linked diagram IDs.",
            "",
            "Run `python scripts/architecture_atlas.py` to rebuild and `python scripts/architecture_atlas.py --check` to compare. Record the revision in the source metadata, then update the [document register](../DOCUMENTATION_STANDARDS.md). A TF-D or TF-M number identifies a view. Its accompanying guide also has a permanent publication number in the master index.",
            "",
        ]
    )
    results["README.md"] = "\n".join(toc)
    payload = json.dumps(
        dict(version=APP, groups=SECTIONS, graphs=graphs), ensure_ascii=False, separators=(",", ":")
    )
    results["index.html"] = read(ROOT / "scripts/atlas.html").replace(
        "%%ATLAS%%", payload.replace("<", "\\u003c")
    )
    stale = []
    for name, content in results.items():
        target = BASE / name
        if check:
            if not target.exists() or read(target) != content:
                stale.append(name)
        else:
            target.parent.mkdir(exist_ok=True, parents=True)
            target.write_bytes(content.encode())
    if stale:
        raise SystemExit("Stale atlas files: " + ", ".join(stale))
    print(f"{len(results)} outputs, {len(graphs)} views, 70 roles, 500 playbooks")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--check", action="store_true")
    build(cli.parse_args().check)
