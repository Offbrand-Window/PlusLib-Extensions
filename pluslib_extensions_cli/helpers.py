"""Journal Conductor's isolated header-only installation; never restore unrelated changes."""
import base64
import copy
import json
from . import cli, native

JOURNAL = ".pluslib-helpers.pending.json"


def without(registry, template):
    data = copy.deepcopy(registry)
    cfg = cli.unwrap(data, "project")
    cfg["templates"].pop(template, None)
    return data


def files(project, pkg):
    return {p: native.hash_file(native.inspect(project, p)) for p in pkg["files"]}


def restore(project, catalog, journal):
    doc = cli.read_json(journal)
    cli.require(isinstance(doc, dict) and doc.get("v") == 1 and doc.get("id") in catalog and
                isinstance(doc.get("prior"), bool), "Invalid helper recovery journal.")
    pkg = catalog[doc["id"]]
    old = base64.b64decode(doc["project"], validate=True)
    previous = json.loads(old.decode("utf-8-sig"))
    current = cli.read_json(native.inspect(project, "project.pros"))
    template = pkg["template"]
    cli.require(without(current, template) == without(previous, template),
                "Project metadata changed independently. Preserve changes before manual recovery.")
    def record(data):
        templates = cli.unwrap(data, "project")["templates"]
        if template not in templates:
            return False
        row = cli.unwrap(templates[template], template)
        cli.require(row["version"] == pkg["version"] and row.get("name", template) == template and
                    cli.records_files(row) == {p.casefold() for p in pkg["files"]},
                    "The recovery template metadata doesn't match its catalog.")
        return True
    record(current)
    cli.require(record(previous) == doc["prior"], "Mismatched recovery registry.")
    before = files(project, pkg)
    cli.require(all(v is None or v == pkg["file_sha256"][p] for p, v in before.items()),
                "Locally modified extension file. Recovery will not overwrite it.")
    expect = {}
    if doc["prior"]:
        for p in pkg["files"]:
            data = base64.b64decode(doc["files"][p], validate=True)
            cli.require(native.hashlib.sha256(data).hexdigest() == pkg["file_sha256"][p], "Invalid recovery copy.")
            expect[p] = data
    for p, actual in before.items():
        path = native.inspect(project, p)
        if doc["prior"] and actual is None:
            native.write_atomic(path, expect[p])
        if not doc["prior"] and actual is not None:
            path.unlink()
    if (project / "project.pros").read_bytes() != old:
        native.write_atomic(project / "project.pros", old)
    journal.unlink()


def run(project, catalog, pkg=None, *, remove=False, dry=False):
    with native.lock(project):
        cli.require(not native.inspect(project, native.PENDING).exists(), "Interrupted native transaction. Run 'pluslib recover'.")
        journal = native.inspect(project, JOURNAL)
        if pkg is None:
            if journal.exists():
                restore(project, catalog, journal)
                print("Recovered the previous header-only template state.")
            return
        cli.require(not journal.exists(), "Interrupted helper transaction. Run 'pluslib recover'.")
        templates = cli.project_templates(project)
        name = pkg["template"]
        present = name in templates
        if not remove:
            cli.check_requirements(pkg, templates)
        if present or not remove:
            cli.check_paths(project, pkg, templates, installing=not present)
            wanted = pkg["file_sha256"] if present else dict.fromkeys(pkg["files"])
            cli.require(files(project, pkg) == wanted,
                        "Modified, missing or conflicting extension files. Back up and restore before continuing.")
        if dry or (present != remove):
            print(f"{'Dry run' if dry else 'No change'}: {pkg['id']} is " + ("installed." if present else "not installed."))
            return
        old = (project / "project.pros").read_bytes()
        doc = {"v": 1, "id": pkg["id"], "prior": present, "project": base64.b64encode(old).decode(),
               "files": {p:base64.b64encode((project / p).read_bytes()).decode() for p in pkg["files"]} if present else {}}
        native.write_json(journal, doc)
        try:
            (cli.remove if remove else cli.install)(project, pkg)
            cli.require(files(project, pkg) == (dict.fromkeys(pkg["files"]) if remove else pkg["file_sha256"]),
                        "Installed helper does not match release bytes.")
        except (Exception, KeyboardInterrupt):
            restore(project, catalog, journal)
            raise
        journal.unlink()
