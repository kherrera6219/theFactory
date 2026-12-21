"""Control theFactory publications, generate navigation and build Git-bound snapshots."""

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTER = "docs/document-register.json"
INDEX = "docs/MASTER_INDEX.md"
CHANGES = "docs/DOCUMENTATION_CHANGELOG.md"
DERIVED = {INDEX, CHANGES}
STATES = {"Draft", "In Review", "Approved", "Published", "Superseded", "Deprecated", "Archived"}
SEMVER = r"(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)"
REFERENCE = re.compile(r"\bTF-\d{2}-\d{3}\b")


def git(*args):
    return subprocess.check_output(["git", "-c", "core.fsmonitor=false", *args], cwd=ROOT)


def inventory():
    names = git("ls-files", "-z", "--", "*.md").decode().split("\0")
    return {
        p
        for p in names
        if p
        and p not in DERIVED
        and (p.startswith("docs/") or "/" not in p or p == "knowledge/INGESTION_DESIGN.md")
    }


def source(path):
    # This historical audit predates the repository's UTF-8 convention.
    encoding = "latin-1" if path == "docs/archive/2026-07-03/AUDIT_PLAN.md" else "utf-8-sig"
    return (ROOT / path).read_text(encoding=encoding)


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def heading(text, path):
    match = re.search(r"^#\s+(.+)$", text, re.M)
    return match[1].strip() if match else Path(path).stem


def app_version():
    return tomllib.loads(source("pyproject.toml"))["project"]["version"]


def version(number):
    if not re.fullmatch(SEMVER, number):
        raise ValueError(f"Invalid document revision {number}")
    return tuple(map(int, number.split(".")))


def release(number):
    day, serial = number.rsplit(".", 1)
    date = dt.date.fromisoformat(day.replace(".", "-"))
    if day != date.strftime("%Y.%m.%d") or not re.fullmatch("[1-9][0-9]*", serial):
        raise ValueError(f"Invalid release {number}")
    return date, int(serial)


def increment(previous, level):
    digits = list(version(previous))
    i = ["major", "minor", "patch"].index(level)
    digits[i] += 1
    digits[i + 1 :] = [0] * (2 - i)
    return ".".join(map(str, digits))


def revisions(data):
    seen = set()
    result = {}
    previous = None
    for entry in data["history"]:
        stamp = release(entry["release"])
        if previous and stamp <= previous:
            raise ValueError("Documentation releases must increase")
        previous = stamp
        if not entry["summary"].strip() or not entry["changes"]:
            raise ValueError("Missing release notes or changes")
        version(entry["application"])
        for key, revision in entry["changes"].items():
            if (key, revision) in seen or (
                key in result and version(revision) <= version(result[key])
            ):
                raise ValueError(f"Non-increasing revision for {key}")
            version(revision)
            seen.add((key, revision))
            result[key] = revision
    return result


def validate(data, files, old=None):
    """Reject ID reuse, missing reviews, stale content and rewritten history."""
    latest = revisions(data)
    docs = data["documents"]
    sections = data["sections"]
    if set(sections) != {f"{n:02}" for n in range(29)} | {"99"}:
        raise ValueError("Invalid section inventory")
    if data["history"][-1]["application"] != app_version():
        raise ValueError("Documentation release does not match pyproject.toml")
    if old:
        if data["history"][: len(old["history"])] != old["history"]:
            raise ValueError("Released document history was rewritten")
        if old["documents"].keys() - docs.keys():
            raise ValueError("Archive retired IDs instead of removing them")
    if latest.keys() != docs.keys():
        raise ValueError("Document IDs and revision history disagree")
    if len(set(d["path"] for d in docs.values())) != len(docs):
        raise ValueError("Duplicate document path")
    diff = files ^ {d["path"] for d in docs.values()}
    if diff:
        raise ValueError(f"Missing or unregistered documents: {sorted(diff)}")
    paths = {d["path"]: key for key, d in docs.items()}
    authorities = set()
    errors = []
    for key, doc in docs.items():
        path = doc["path"]
        section = key[3:5]
        if not REFERENCE.fullmatch(key) or key.endswith("-000") or section not in sections:
            raise ValueError(f"Invalid ID {key}")
        if latest[key] != doc["version"] or doc["status"] not in STATES:
            errors.append(f"{key} invalid revision or status")
        if not all(doc[k].strip() for k in ("title", "owner", "classification", "review")):
            errors.append(f"{key} missing metadata")
        if (section == "99" or path.startswith("docs/archive/")) and doc["status"] != "Archived":
            errors.append(f"{key} expected Archived")
        text = source(path)
        if digest(text) != doc["sha256"] or heading(text, path) != doc["title"]:
            errors.append(f"{key} {path} changed. Record a revision with update")
        if doc["status"] != "Archived":
            inline = re.findall(r"^\[Document ID (TF-\d{2}-\d{3})\]", text, re.M)
            if inline and inline != [key]:
                errors.append(f"{key} incorrect inline document ID")
            unknown = set(REFERENCE.findall(text)) - docs.keys() - {"TF-00-000"}
            if unknown:
                errors.append(f"{key} unknown references {sorted(unknown)}")
        topic = doc.get("authority")
        if topic:
            if topic.casefold() in authorities or doc["status"] in {
                "Archived",
                "Superseded",
                "Deprecated",
                "Draft",
            }:
                errors.append(f"{key} invalid or conflicting authority {topic}")
            authorities.add(topic.casefold())
        if doc["status"] in {"Approved", "Published"}:
            proof = doc.get("verification", {})
            if (
                not proof.get("reviewer")
                or proof.get("sha256") != doc["sha256"]
                or not proof.get("evidence")
                or not proof.get("date")
            ):
                errors.append(f"{key} requires review evidence for this revision")
            elif (
                proof["evidence"] == path
                or proof["evidence"] not in paths
                or dt.date.fromisoformat(proof["date"]) > release(data["history"][-1]["release"])[0]
            ):
                errors.append(f"{key} invalid evidence path or review date")
        if old:
            prior = old["documents"].get(key)
            if prior and doc != prior and version(doc["version"]) <= version(prior["version"]):
                errors.append(f"{key} changed without a version increment")
            if prior and doc["path"] != prior["path"] and doc.get("renamed_from") != prior["path"]:
                errors.append(f"{key} unrecorded move")
            if prior and prior["path"] in paths and paths[prior["path"]] != key:
                errors.append(f"{key} path reassigned")
    if errors:
        raise ValueError("\n".join(errors))


def table_text(title):
    return re.sub(r"[\[\]<>|\x00-\x1f]", " ", title).strip().replace("](", " ")


def header(title, data):
    latest = data["history"][-1]
    date = release(latest["release"])[0]
    return [
        f"# {title}",
        "",
        f"Document version: {latest['release']}",
        f"Last updated: {date}",
        "Status: Generated",
        "Audience: Readers and maintainers",
        "",
        f"Application **{latest['application']}** · Documentation **{latest['release']}** · "
        "[Handbook](HANDBOOK.md) · [Glossary](GLOSSARY.md) · [Version policy](DOCUMENTATION_STANDARDS.md)",
        "",
    ]


def render(data):
    docs = data["documents"]
    counts = {state: sum(d["status"] == state for d in docs.values()) for state in sorted(STATES)}
    rows = header("TF-00-000 · Master documentation index", data)
    rows.extend(
        [
            "[Revision history](DOCUMENTATION_CHANGELOG.md) · [Machine-readable register](document-register.json)",
            "",
            "Start with the handbook for a task. Search this page by title or permanent ID. "
            "A review status describes the document, not whether a software feature passed testing. "
            "Dated reports apply only to the run they describe.",
            "",
            f"**{len(docs)} registered documents**. "
            + " / ".join(f"{state} ({n})" for state, n in counts.items() if n),
            "",
            "## Sections",
            "",
            "| Section | Subject | Documents |",
            "|---|---|---:|",
        ]
    )
    body = []
    for section, name in data["sections"].items():
        group = sorted((key, d) for key, d in docs.items() if key[3:5] == section)
        rows.append(f"| {section} | [{name}](#section-{section}) | {len(group)} |")
        body.extend(
            [
                f"## Section {section}",
                "",
                f"**{name}** · [Back to contents](#sections)",
                "",
                "| ID | Document | Revision | Review status | Owner |",
                "|---|---|---|---|---|",
            ]
        )
        for key, doc in group:
            path = os.path.relpath(doc["path"], "docs").replace("\\", "/")
            label = table_text(doc["title"])
            body.append(
                f"| {key} | [{label}]({path}) | {doc['version']} | {doc['status']} | {doc['owner']} |"
            )
        body.append("")
    rows.extend(
        [
            "",
            "## Primary references by topic",
            "",
            "These guides own the indicated topics. Check review status before relying on a claim.",
            "",
        ]
    )
    for key, doc in sorted(docs.items()):
        if doc.get("authority"):
            path = os.path.relpath(doc["path"], "docs").replace("\\", "/")
            rows.append(f"- [{key} · {doc['authority']}]({path})")
    changes = header("Documentation revision history", data)
    changes.extend(["[Master index](MASTER_INDEX.md)", ""])
    for entry in reversed(data["history"]):
        changes.extend(
            [
                f"## {entry['release']} · Application {entry['application']}",
                "",
                entry["summary"],
                "",
            ]
        )
        for key, revision in sorted(entry["changes"].items()):
            changes.append(f"- {key} · {revision} · {table_text(docs[key]['title'])}")
        changes.append("")
    return {INDEX: "\n".join(rows + [""] + body), CHANGES: "\n".join(changes)}


def update(data, files, args):
    day, _ = release(args.release)
    docs = data["documents"]
    known = {d["path"] for d in docs.values()}
    changed = {}
    for item in args.add:
        section, path = item.split(":", 1)
        if section not in data["sections"] or path not in files or path in known:
            raise ValueError(f"Invalid new document {item}")
        serial = 1 + max((int(k[-3:]) for k in docs if k[3:5] == section), default=0)
        key = f"TF-{section}-{serial:03}"
        docs[key] = {
            "path": path,
            "owner": args.owner,
            "status": "Archived" if section == "99" else "Draft",
            "review": "Historical" if section == "99" else "Each application release",
            "classification": "Repository",
        }
        known.add(path)
    for key, doc in docs.items():
        text = source(doc["path"])
        if digest(text) == doc.get("sha256") and key not in args.include:
            continue
        if "version" in doc:
            doc["version"] = increment(doc["version"], args.bump)
            if doc["status"] in {"Published", "Approved"} and doc.get("verification", {}).get(
                "sha256"
            ) != digest(text):
                doc.update(status="In Review")
                doc.pop("verification", None)
        else:
            doc["version"] = "1.0.0"
        doc.update(title=heading(text, doc["path"]), sha256=digest(text), modified=str(day))
        changed[key] = doc["version"]
    if set(args.include) - docs.keys():
        raise ValueError("Unknown document ID")
    data["history"].append(
        {
            "release": args.release,
            "application": app_version(),
            "summary": args.note,
            "changes": changed,
        }
    )
    validate(data, files)
    for path, text in {
        REGISTER: json.dumps(data, indent=2, ensure_ascii=False) + "\n",
        **render(data),
    }.items():
        (ROOT / path).write_bytes(text.encode())


def package(data, output):
    """Bundle committed files only. Keep history and integrity data with the snapshot."""
    if git(
        "status",
        "--porcelain",
        "--untracked-files=no",
        "--",
        "docs",
        "knowledge",
        "*.md",
        "pyproject.toml",
    ):
        raise ValueError("Commit documentation and version changes before packaging")
    commit = git("rev-parse", "HEAD").decode().strip()
    paths = {d["path"] for d in data["documents"].values()} | DERIVED | {REGISTER}
    tracked = (
        git("ls-tree", "-r", "--name-only", "-z", commit, "docs", "knowledge").decode().split("\0")
    )
    paths.update(p for p in tracked if p and p.startswith(("docs/", "knowledge/")))
    info = {"commit": commit, **data["history"][-1], "files": {}}
    # Use one Git archive to avoid per-file subprocesses and working-tree line endings.
    import io
    import tarfile

    raw = git(
        "archive",
        "--format=tar",
        commit,
        "--",
        "docs",
        "knowledge",
        *sorted(p for p in paths if "/" not in p),
    )
    payload = {}
    with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
        for member in archive:
            if member.name in paths and member.isfile():
                payload[member.name] = archive.extractfile(member).read()
    if payload.keys() != paths:
        raise ValueError(f"Missing tracked inputs {sorted(paths - payload.keys())}")
    for path, content in sorted(payload.items()):
        info["files"][path] = hashlib.sha256(content).hexdigest()
    payload["MANIFEST.json"] = json.dumps(info, indent=2).encode()
    payload["SHA256SUMS"] = "".join(
        f"{hashlib.sha256(content).hexdigest()}  {path}\n"
        for path, content in sorted(payload.items())
    ).encode()
    output.mkdir(parents=True, exist_ok=True)
    target = output / f"theFactory-docs-{info['release']}.zip"
    with zipfile.ZipFile(target, "x", compression=zipfile.ZIP_DEFLATED) as bundle:
        for name, content in sorted(payload.items()):
            bundle.writestr(name, content)
    print(target)


def read_json(raw):
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("Duplicate register key")
        return obj

    return json.loads(raw, object_pairs_hook=unique)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("check").add_argument("--base")
    revise = commands.add_parser("update")
    revise.add_argument("--release", required=True)
    revise.add_argument("--note", required=True)
    revise.add_argument("--bump", choices=["major", "minor", "patch"], default="patch")
    revise.add_argument("--add", action="append", default=[], metavar="SECTION:PATH")
    revise.add_argument("--include", action="append", default=[], metavar="ID")
    revise.add_argument("--owner", default="Engineering")
    commands.add_parser("package").add_argument("output", type=Path)
    args = parser.parse_args()
    os.chdir(ROOT)
    data = read_json(source(REGISTER))
    files = inventory()
    if args.action == "update":
        update(data, files, args)
    else:
        old = None
        if getattr(args, "base", None):
            base = (
                git("rev-parse", "--verify", "--end-of-options", args.base + "^{commit}")
                .decode()
                .strip()
            )
            if git("ls-tree", base, "--", REGISTER):
                old = read_json(git("show", f"{base}:{REGISTER}"))
        validate(data, files, old)
        for path, expected in render(data).items():
            if source(path) != expected:
                raise ValueError(f"Stale generated file {path}")
        if args.action == "package":
            package(data, args.output)
    print(
        f"{len(files)} documents · {len(data['sections'])} sections · {data['history'][-1]['release']}"
    )


if __name__ == "__main__":
    try:
        main()
    except (KeyError, ValueError, OSError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
