"""Integration through the actual command parser; no physical hardware required."""
import base64
import hashlib
import io
import json
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from pluslib_extensions_cli import cli, native, helpers


class Profiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.project = self.root / "robot with spaces"
        self.project.mkdir()
        self.data = self.root / "data"
        self.blobs = self.data / "blobs"
        self.blobs.mkdir(parents=True)
        mock = patch.object(native, "DATA", self.data)
        mock.start()
        self.addCleanup(mock.stop)
        self.index = {}
        for key in native.all_profiles():
            f = {"firmware/LemLib.a": key.encode(), "include/lemlib/api.hpp": b"stock api"}
            if key != "stock":
                f["include/pluslib/api.hpp"] = key.encode()
            if "wall-localization" in key:
                f["include/lemlib/distance.hpp"] = b"wall"
            self.index[key] = {p:self.put(b) for p,b in f.items()}
        for k in native.KERNELS:
            (self.data / (k + ".json")).write_text(json.dumps(self.index))
        for p, sha in self.index["stock"].items():
            path = self.project / p
            path.parent.mkdir(parents=True)
            path.write_bytes((self.blobs / sha).read_bytes())
        self.marker = self.project / "project.pros"
        self.meta = {"target":"v5", "templates":{"kernel":{"version":"4.2.2"},
                         "LemLib":{"version":"0.5.6","system_files":list(self.index["stock"])}}}
        self.marker.write_text(json.dumps(self.meta))
        self.source = self.project / "src/main.cpp"
        self.source.parent.mkdir()
        self.source.write_bytes(b"// this is my project\n")
        self.orig = self.marker.read_bytes()

    def put(self,b):
        h = hashlib.sha256(b).hexdigest()
        (self.blobs / h).write_bytes(b)
        return h

    def invoke(self,*args, success=True):
        out = io.StringIO()
        with redirect_stderr(out), redirect_stdout(out):
            code = cli.main([*args,"--project",str(self.project)])
        self.assertEqual(code, 0 if success else 1, out.getvalue())
        return out.getvalue()

    def preserved(self):
        self.assertEqual(self.source.read_bytes(), b"// this is my project\n")
        self.assertEqual(self.marker.read_bytes(), self.orig)

    def test_round_trip_all_combinations(self):
        keys=list(native.IDS)
        order=[0,1,0,2,0,1,0,2]  # Gray traversal: visits all eight states and returns to stock
        active=set()
        for n in order:
            k=keys[n]
            if k in active:
                self.invoke("remove",k)
                active.remove(k)
            else:
                self.invoke("install",k)
                active.add(k)
            self.assertIn("Native profile: "+native.profile(active),self.invoke("status"))
            self.preserved()
        self.assertFalse((self.project/native.STATE).exists())
        self.assertEqual((self.project/"firmware/LemLib.a").read_bytes(),b"stock")
        self.assertFalse((self.project/"include/pluslib/api.hpp").exists())

    def test_dry_run(self):
        self.invoke("install","custom-motions","--dry-run")
        self.preserved()
        self.assertFalse((self.project/native.STATE).exists())
        self.assertEqual((self.project/"firmware/LemLib.a").read_bytes(),b"stock")

    def test_refuse_unexpected_files(self):
        path = self.project/"include/pluslib/api.hpp"
        path.parent.mkdir()
        path.write_bytes(b"mine")
        self.invoke("install","wall-localization",success=False)
        self.assertEqual(path.read_bytes(),b"mine")

    def test_unselected_feature_conflicts(self):
        extra = self.project/"include/lemlib/distance.hpp"
        extra.write_bytes(b"someone added this")
        self.invoke("install","custom-motions",success=False)
        self.assertEqual(extra.read_bytes(),b"someone added this")
        self.assertEqual((self.project/"firmware/LemLib.a").read_bytes(),b"stock")

    def test_refuse_local_native_edits(self):
        self.invoke("install","custom-motions")
        f=self.project/"include/pluslib/api.hpp"
        f.write_bytes(b"edited")
        self.invoke("remove","custom-motions",success=False)
        self.assertEqual(f.read_bytes(),b"edited")

    def test_refuse_other_template_ownership(self):
        self.meta["templates"]["other"]={"version":"1.1.0","system_files":["include/pluslib/api.hpp"]}
        self.marker.write_text(json.dumps(self.meta))
        self.invoke("install","custom-motions",success=False)

    def test_corrupt_rollback_blobs_block_writes(self):
        sha=self.index["stock"]["firmware/LemLib.a"]
        (self.blobs/sha).write_bytes(b"bad")
        self.invoke("install","custom-motions",success=False)
        self.assertFalse((self.project/native.PENDING).exists())
        self.assertEqual((self.project/"firmware/LemLib.a").read_bytes(),b"stock")

    def test_crash_recovery(self):
        key="wall-localization"
        (self.project/"firmware/LemLib.a").write_bytes(key.encode())
        (self.project/native.PENDING).write_text(json.dumps({"format":1,"kernel":"4.2.2","from":"stock","to":key}))
        self.invoke("status",success=False)
        self.invoke("recover")
        self.invoke("status")
        self.preserved()

    def test_crash_does_not_overwrite_new_edits(self):
        target=self.project/"firmware/LemLib.a"
        target.write_bytes(b"foreign")
        (self.project/native.PENDING).write_text(json.dumps({"format":1,"kernel":"4.2.2","from":"stock","to":"custom-motions"}))
        self.invoke("recover",success=False)
        self.assertEqual(target.read_bytes(),b"foreign")

    def test_process_failure_rolls_back(self):
        real=native.write_atomic
        def failing(path,data):
            if path.name == native.STATE:
                raise OSError("injected error")
            return real(path,data)
        with patch.object(native,"write_atomic",side_effect=failing):
            self.invoke("install","gain-scheduling",success=False)
        self.invoke("status")
        self.preserved()
        self.assertFalse((self.project/native.PENDING).exists())

    def test_refuse_linked_destination(self):
        dest=self.project/"include/pluslib"
        try:
            dest.symlink_to(self.root,target_is_directory=True)
        except OSError:
            self.skipTest("symlink creation unavailable")
        self.invoke("install","custom-motions",success=False)

    def test_legacy_base_refused(self):
        self.meta["templates"]["PlusLib"]={"version":"0.2.1"}
        self.marker.write_text(json.dumps(self.meta))
        self.invoke("install","wall-localization",success=False)

    def test_helper_recovery(self):
        pkg=cli.load_catalog()["auto-grab"]
        journal=self.project/helpers.JOURNAL
        journal.write_text(json.dumps({"v":1,"id":"auto-grab","prior":False,"project":base64.b64encode(self.orig).decode(),"files":{}}))
        path=pkg["files"][0]
        src=Path(cli.__file__).parents[1]/"packages"/"auto-grab"/path
        local=self.project/path
        local.parent.mkdir(parents=True)
        local.write_bytes(src.read_bytes())
        self.invoke("recover")
        self.assertFalse(journal.exists())
        self.assertFalse(local.exists())
        self.preserved()

    def test_helper_refuses_modified_files(self):
        pkg=cli.load_catalog()["auto-grab"]
        for r in pkg["files"]:
            f=self.project/r
            f.parent.mkdir(parents=True,exist_ok=True)
            f.write_bytes(b"someone edited this")
        self.meta["templates"][pkg["template"]]={"version":"0.1.0","system_files":pkg["files"]}
        self.marker.write_text(json.dumps(self.meta))
        self.invoke("remove","auto-grab",success=False)
        self.assertFalse((self.project/helpers.JOURNAL).exists())
