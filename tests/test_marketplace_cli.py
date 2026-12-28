import copy
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from pluslib_extensions_cli import cli


class MarketplaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.project = self.root / "Robot Project"
        self.project.mkdir()
        self.catalog = cli.load_catalog()
        self.package = copy.deepcopy(self.catalog["auto-grab"])
        self.core = {"name": "PlusLib", "version": "0.2.1", "system_files": ["include/pluslib/api.hpp"], "user_files": []}
        self.kernel = {"name": "kernel", "version": "4.2.2", "system_files": ["include/pros/rtos.hpp"], "user_files": []}
        self.templates = {"PlusLib": self.core, "kernel": self.kernel}
        self.write_project()
        self.core_path = self.project / "include/pluslib/api.hpp"
        self.core_path.parent.mkdir(parents=True)
        self.core_path.write_bytes(b"base unchanged")
        self.commands = []
        self.fetched_package = None
        self.fetched_data = {}

    def write_project(self):
        obj = {"py/object": "pros.conductor.project.Project", "py/state": {"target": "v5", "templates": self.templates}}
        (self.project / "project.pros").write_text(json.dumps(obj))

    def archive_for(self, package=None, changes=None, extra=None):
        package = package or self.package
        meta = {"name": package["template"], "version": package["version"], "target": "v5",
                "metadata": {}, "supported_kernels": ">=4.2.1,<4.3.0", "system_files": package["files"], "user_files": []}
        meta.update(changes or {})
        entries = {"template.pros": json.dumps({"py/object": "pros.conductor.templates.external_template.ExternalTemplate", "py/state": meta})}
        entries.update({filename: f"sample {filename}" for filename in package["files"]})
        entries.update(extra or {})
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            for name, data in entries.items():
                archive.writestr(name, data)
        return stream.getvalue()

    def download_stub(self, package, path):
        path.write_bytes(self.archive_for(package))

    def pros_stub(self, project, *args):
        self.assertEqual(project, self.project)
        self.commands.append(args)
        if args[0] == "fetch":
            with zipfile.ZipFile(args[1]) as archive:
                meta = json.loads(archive.read("template.pros"))["py/state"]
                self.fetched_package = meta
                self.fetched_data = {f: archive.read(f) for f in meta["system_files"]}
        elif args[0] == "apply":
            meta = self.fetched_package
            self.assertEqual(args, ("apply", f"{meta['name']}@{meta['version']}", "--no-download", "--no-upgrade"))
            self.templates[meta["name"]] = copy.deepcopy(meta)
            for filename, content in self.fetched_data.items():
                path = self.project / filename
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)
        elif args[0] == "uninstall":
            name, version = args[1].split("@")
            self.assertEqual(args, ("uninstall", f"{name}@{version}", "--no-remove-empty-dirs"))
            for filename in self.templates.pop(name)["system_files"]:
                (self.project / filename).unlink()
        else:
            self.fail(f"Unexpected PROS command {args}")
        self.write_project()

    def check_core(self):
        self.assertEqual(cli.project_templates(self.project)["PlusLib"], self.core)
        self.assertEqual(self.core_path.read_bytes(), b"base unchanged")
        self.assertEqual(cli.project_templates(self.project)["kernel"], self.kernel)

    def test_catalog_unique_and_depot_matches(self):
        self.assertEqual(set(self.catalog), {"auto-grab", "lift-calibration"})
        depot = json.loads((Path(cli.__file__).parents[1] / "depot/stable.json").read_text())
        self.assertEqual({d["name"] for d in depot}, {p["template"] for p in self.catalog.values()})
        for p in self.catalog.values():
            d = next(d for d in depot if d["name"] == p["template"])
            self.assertEqual(d["version"], p["version"])
            self.assertEqual(d["metadata"]["location"], p["url"])
            self.assertRegex(p["sha256"], r"^[a-f0-9]{64}$")

    def test_project_detection(self):
        nested = self.project / "src" / "autonomous"
        nested.mkdir(parents=True)
        self.assertEqual(cli.find_project(nested), self.project)
        self.assertEqual(cli.find_project(self.project / "project.pros"), self.project)
        with self.assertRaises(cli.MarketplaceError):
            cli.find_project(self.root)
        with patch.object(Path, "cwd", return_value=self.root):
            self.assertIsNone(cli.find_project(required=False))

    def test_info_and_list_are_readonly(self):
        before = (self.project / "project.pros").read_bytes()
        with patch.object(cli, "download", side_effect=AssertionError("network")), patch.object(cli, "run_pros", side_effect=AssertionError("PROS")):
            self.assertEqual(cli.main(["info", "auto-grab"]), 0)
            self.assertEqual(cli.main(["list", "--project", str(self.project)]), 0)
            self.assertEqual(cli.main(["installed", "--project", str(self.project)]), 0)
        self.assertEqual((self.project / "project.pros").read_bytes(), before)

    def test_unknown_id_no_pros_or_network(self):
        with patch.object(cli, "download", side_effect=AssertionError("network")), patch.object(cli, "run_pros", side_effect=AssertionError("PROS")):
            with self.assertRaises(SystemExit) as exc:
                cli.main(["install", "kernel; echo injected", "--project", str(self.project)])
            self.assertEqual(exc.exception.code, 2)

    def test_require_core_and_supported_versions(self):
        with patch.object(cli, "download", side_effect=AssertionError("network")):
            self.templates.pop("PlusLib")
            self.write_project()
            with self.assertRaisesRegex(cli.MarketplaceError, "PlusLib is not installed"):
                cli.install(self.project, self.package)
            self.templates["PlusLib"] = {**self.core, "version": "0.1.0"}
            self.write_project()
            with self.assertRaisesRegex(cli.MarketplaceError, "Unsupported PlusLib"):
                cli.install(self.project, self.package)
            self.templates["PlusLib"] = self.core
            self.templates["kernel"] = {**self.kernel, "version": "3.8.0"}
            self.write_project()
            with self.assertRaisesRegex(cli.MarketplaceError, "Unsupported PROS kernel"):
                cli.install(self.project, self.package)

    def test_install_both_remove_one_keep_core_and_other(self):
        lift = self.catalog["lift-calibration"]
        with patch.object(cli, "download", side_effect=self.download_stub) as dl, patch.object(cli, "run_pros", side_effect=self.pros_stub):
            cli.install(self.project, self.package)
            cli.install(self.project, lift)
            cli.install(self.project, self.package)  # repeated request is a no-op
            self.assertEqual(dl.call_count, 2)
            self.check_core()
            self.assertTrue(all((self.project / f).is_file() for f in self.package["files"] + lift["files"]))
            cli.remove(self.project, self.package)
            cli.remove(self.project, self.package)  # absent removal is a no-op
            self.assertFalse(any((self.project / f).exists() for f in self.package["files"]))
            self.assertTrue(all((self.project / f).is_file() for f in lift["files"]))
            self.check_core()
            cli.remove(self.project, lift)
            self.check_core()
        self.assertEqual([cmd[0] for cmd in self.commands], ["fetch", "apply", "fetch", "apply", "uninstall", "uninstall"])

    def test_refuse_existing_file_and_shared_ownership(self):
        collision = self.project / self.package["files"][0]
        collision.parent.mkdir(parents=True)
        collision.write_bytes(b"own code")
        with patch.object(cli, "download", side_effect=AssertionError("network")):
            with self.assertRaisesRegex(cli.MarketplaceError, "overwritten"):
                cli.install(self.project, self.package)
            collision.unlink()
            self.templates["Other"] = {"name": "Other", "version": "1.0.0", "system_files": [self.package["files"][0]]}
            self.write_project()
            with self.assertRaisesRegex(cli.MarketplaceError, "already belongs"):
                cli.install(self.project, self.package)

    def test_reject_unsafe_paths_and_manifest(self):
        for changes, extra in ((None, {"../escape": "oops"}), (None, {"include/pros/rtos.hpp": "oops"}),
                               ({"name": "PlusLib"}, None), ({"user_files": ["src/main.cpp"]}, None),
                               ({"metadata": {"py/object": "bad"}}, None)):
            with self.subTest(changes=changes, extra=extra):
                archive = self.root / "bad.zip"
                archive.write_bytes(self.archive_for(changes=changes, extra=extra))
                with self.assertRaises(cli.MarketplaceError):
                    cli.inspect_archive(archive, self.package)

    def test_reject_symlinked_parent(self):
        target = self.root / "elsewhere"
        target.mkdir()
        (self.project / "include/pluslib_extensions").symlink_to(target, target_is_directory=True)
        with patch.object(cli, "download", side_effect=AssertionError("network")):
            with self.assertRaisesRegex(cli.MarketplaceError, "symlinked"):
                cli.install(self.project, self.package)

    def test_checksum_failure(self):
        archive = self.archive_for()
        class Response(io.BytesIO):
            def geturl(self):
                return "https://release-assets.githubusercontent.com/signed"
        class Opener:
            def open(self, url, timeout):
                return Response(archive)
        with patch.object(cli, "build_opener", return_value=Opener()):
            self.package["sha256"] = "0" * 64
            with self.assertRaisesRegex(cli.MarketplaceError, "checksum mismatch"):
                cli.download(self.package, self.root / "bad-hash.zip")
            self.package["sha256"] = hashlib.sha256(archive).hexdigest()
            cli.download(self.package, self.root / "good-hash.zip")
            cli.inspect_archive(self.root / "good-hash.zip", self.package)

    def test_pending_release_no_download(self):
        self.package["sha256"] = None
        with patch.object(cli, "build_opener", side_effect=AssertionError("network")):
            with self.assertRaisesRegex(cli.MarketplaceError, "no published checksum"):
                cli.download(self.package, self.root / "pending.zip")

    def test_reject_untrusted_hosts(self):
        for url in ("http://github.com/foo", "https://github.com.evil.test/foo", "https://github.com@evil.test/foo",
                    "https://localhost/foo", "https://github.com:8000/foo"):
            self.assertFalse(cli.allowed_https(url))
        self.assertTrue(cli.allowed_https("https://release-assets.githubusercontent.com/file"))

    def test_subprocess_never_shell(self):
        with patch.object(cli.shutil, "which", return_value="/usr/bin/pros"), patch.object(subprocess, "run") as run:
            cli.run_pros(self.project, "apply", "PlusLibExtAutoGrab@0.1.0", "--no-download", "--no-upgrade")
            run.assert_called_once_with(["/usr/bin/pros", "c", "apply", "PlusLibExtAutoGrab@0.1.0", "--no-download", "--no-upgrade"], cwd=self.project, check=True, shell=False)

    def test_no_success_when_pros_does_not_update_project(self):
        with patch.object(cli, "download", side_effect=self.download_stub), patch.object(cli, "run_pros"):
            with self.assertRaisesRegex(cli.MarketplaceError, "clean isolated install"):
                cli.install(self.project, self.package)

    def test_refuse_remove_unknown_version_or_owner(self):
        self.templates[self.package["template"]] = {"name": self.package["template"], "version": "0.0.9", "system_files": self.package["files"]}
        self.write_project()
        with patch.object(cli, "run_pros", side_effect=AssertionError("PROS")):
            with self.assertRaisesRegex(cli.MarketplaceError, "differs from this catalog"):
                cli.remove(self.project, self.package)


if __name__ == "__main__":
    unittest.main()
