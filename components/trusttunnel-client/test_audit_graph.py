import copy
import importlib.util
from pathlib import Path
import unittest

P = Path(__file__).resolve().with_name("audit_graph.py")
spec = importlib.util.spec_from_file_location("r2_audit", P)
r2 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r2)


class R2GraphTests(unittest.TestCase):
    def fixture(self, arch):
        nodes = {"0": {"id": "0", "ref": "conanfile"}}
        for i, ((context, recipe), (pid, prev)) in enumerate(r2.expected(arch).items(), 1):
            nodes[str(i)] = {"id": str(i), "context": context, "ref": recipe,
                             "package_id": pid, "prev": prev or "a" * 32}
        test = next(n for n in nodes.values() if n["ref"].startswith("gtest/"))
        test["test"] = True
        for i in ("26", "27"):
            nodes[i] = {**test, "id": i}
        return {"graph": {"nodes": nodes}}

    def test_exact_observed_graph(self):
        for arch in ("x86_64", "aarch64"):
            self.assertEqual(len(r2.verify_graph(self.fixture(arch), arch, check_shape=False)), 25)

    def test_reject_drift(self):
        for arch in ("x86_64", "aarch64"):
            good = self.fixture(arch)
            for field, value in (("package_id", "0" * 40), ("ref", "unapproved/1.0#abcd"),
                                 ("context", "unexpected"), ("prev", None)):
                changed = copy.deepcopy(good)
                changed["graph"]["nodes"]["1"][field] = value
                with self.assertRaises(ValueError):
                    r2.verify_graph(changed, arch, check_shape=False)
            changed = copy.deepcopy(good)
            changed["graph"]["nodes"].pop("1")
            with self.assertRaises(ValueError):
                r2.verify_graph(changed, arch, check_shape=False)
            changed = copy.deepcopy(good)
            changed["graph"]["nodes"]["26"]["prev"] = "b" * 32
            with self.assertRaises(ValueError):
                r2.verify_graph(changed, arch, check_shape=False)
            changed = copy.deepcopy(good)
            changed["graph"]["nodes"].pop("27")
            with self.assertRaises(ValueError):
                r2.verify_graph(changed, arch, check_shape=False)
            changed = copy.deepcopy(good)
            for node in changed["graph"]["nodes"].values():
                if node.get("ref", "").startswith("cmake/"):
                    node["prev"] = "0" * 32
            with self.assertRaises(ValueError):
                r2.verify_graph(changed, arch, check_shape=False)


if __name__ == "__main__":
    unittest.main()
