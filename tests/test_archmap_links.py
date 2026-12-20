"""Architecture view: links, wiring and labels read from configuration, on a small workspace."""
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from aiset import archmap  # noqa: E402

class Workspace(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name

    def write(self, relative, text=""):
        path = os.path.join(self.root, *relative.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)

    def monorepo(self, *units):
        os.makedirs(os.path.join(self.root, ".git"))
        for unit in units:
            self.write(f"{unit}/requirements.txt", "fastapi\n")

    def repos(self, *names):
        for name in names:
            os.makedirs(os.path.join(self.root, name, ".git"))
            self.write(f"{name}/requirements.txt", "fastapi\n")

    def build(self):
        with patch.object(archmap, "CODE_ROOT", self.root), patch.object(archmap, "_frontend_links", return_value=[]):
            self.data = archmap.build()
        return self.data

    def fingerprint(self):
        with patch.object(archmap, "CODE_ROOT", self.root):
            return archmap.fingerprint()

    def repo(self, name):
        return next(r for r in self.data["repos"] if r["id"] == name)

    def links(self, confidence="exact"):
        return {(e["from"], e["to"]) for e in self.data["edges"] if e["kind"] == "http" and e["confidence"] == confidence}

    def components(self, name):
        return {c["id"]: c["confidence"] for c in self.repo(name)["components"]}

    def deploys(self, name):
        return {d["kind"]: d["file"] for d in self.repo(name)["deploy"]}

    def printed(self):
        """Everything a reader can see of the map."""
        return "\n".join([json.dumps(self.data), archmap.text(self.data), archmap.mermaid(self.data, True)]
                         + [archmap.text(self.data, r["id"]) for r in self.data["repos"]])


class RequirementsTest(Workspace):
    def setUp(self):
        super().setUp()
        self.monorepo("svc")

    def found(self):
        self.build()
        return self.repo("svc")["framework"], set(self.components("svc"))

    def test_the_requirements_folder_is_read(self):
        self.write("svc/requirements.txt", "")
        self.write("svc/requirements/base.txt", "fastapi\n")
        self.write("svc/requirements/extra/prod.txt", "kafka-python\n")
        self.write("svc/notes/redis.txt", "redis\n")
        self.write("svc/old-requirements/redis.txt", "redis\n")

        self.assertEqual(self.found(), ("FastAPI", {"kafka"}))

    def test_every_include_spelling(self):
        self.write("svc/deps/base.in", "fastapi\nkafka-python\n")
        for option in ("-r ", "-r", "--requirement ", "--requirement="):
            for path in ("deps/base.in", "./deps/base.in  # shared", '"deps/base.in"'):
                with self.subTest(option=option, path=path):
                    self.write("svc/requirements.txt", option + path + "\n")
                    self.assertEqual(self.found(), ("FastAPI", {"kafka"}))

    def test_a_constraints_file_installs_nothing(self):
        for path in ("constraints.txt", "svc/constraints.txt", "svc/requirements/constraints.txt", "svc/requirements-constraints.txt", "svc/requirements/Constraints-py39.txt",
                     "svc/requirements/constraints/py39.txt", "svc/requirements/Constraints/requirements.txt"):
            self.write(path, "fastapi==1\nkafka-python==2\npsycopg2==2\n")
            for option in ("-c ", "-c", "--constraint ", "--constraint="):
                with self.subTest(path=path, option=option):
                    self.write("svc/requirements.txt", f"{option}{os.path.relpath(path, 'svc')}\nflask\n")
                    self.assertEqual(self.found(), ("Flask", set()))

    def test_a_constraints_file_that_is_included_counts(self):
        self.write("svc/constraints.txt", "flask\nkafka-python\n")
        self.write("svc/requirements.txt", "-r constraints.txt\n")

        self.assertEqual(self.found(), ("Flask", {"kafka"}))

    def test_only_the_path_below_the_requirements_folder_names_constraints(self):
        self.write("svc/requirements.txt", "")
        self.write("svc/constraints/requirements.txt", "flask\n")
        self.write("svc/constraints/requirements/pins.txt", "kafka-python\n")

        self.assertEqual(self.found(), ("Flask", {"kafka"}))

    def test_no_line_of_a_requirements_file_is_lost(self):
        self.write("svc/requirements/README.txt", "kafka-python is not used\n")
        self.write("svc/requirements/dev.txt", "-r prod.txt\n")
        for line in ("redis==5", "redis (5.0)", "redis 5.0 # cache", "redis,", "redis @ ${URL}", "redis{{cookiecutter.redis}}", "redis=v5", "redis^5", "redis is used", "\ufeffredis", "redis[hiredis]"):
            for path, text in (("requirements.txt", line), ("requirements.txt", "-r deps.in"), ("requirements-dev.txt", line), ("requirements/prod.txt", line), ("requirements/requirements.txt", line)):
                with self.subTest(line=line, path=path, text=text):
                    self.write("svc/requirements.txt", "")
                    self.write("svc/requirements-dev.txt", "")
                    self.write("svc/requirements/prod.txt", "")
                    self.write("svc/requirements/requirements.txt", "")
                    self.write("svc/deps.in", line + "\n")
                    self.write("svc/" + path, text + "\n")
                    self.assertEqual(self.found(), (None, {"redis"}))

    def test_what_counts_in_a_requirements_folder(self):
        self.write("svc/requirements.txt", "")
        for line in ("redis", "  redis  ", "redis==5", "redis>=5,<6", "redis ~= 5", "redis!=4", "redis (>=5)", "redis[hiredis]", "redis [hiredis,x] >=5", "redis; python_version > '3'", "redis ; (extra == 'x')",
                     "redis; sys_platform == 'win32'", "redis; os.name == 'posix'", "redis; 'x' in extra", "redis @ https://example.com/r.whl", "redis @ file:///r.whl", "redis # cache", "redis \\",
                     "redis --hash=sha256:0", "redis==5 --hash=sha256:0", "redis -C x=1", "redis=5.0=py_0", "redis = 5.*", "redis=*=py_0", "\ufeffredis"):
            with self.subTest(line=line):
                self.write("svc/requirements/base.txt", line + "\n")
                self.assertEqual(self.found(), (None, {"redis"}))
        for line in ("redis is not used", "redis, kafka", "redis: the cache", "redis (the cache)", "redis - the cache", "redis -- the cache", "redis; the cache", "redis; platform team", "redis; extra cache",
                     "redis @ the office", "redis = cache", "redis is = 5", "redis 5 is the cache", "redis5 = cache", "# redis", "-e redis"):
            with self.subTest(line=line):
                self.write("svc/requirements/base.txt", line + "\n")
                self.assertEqual(self.found(), (None, set()))

    def test_includes_are_relative_to_the_including_file_and_may_leave_the_unit(self):
        self.write("svc/requirements.txt", "-r deps/a.in\n")
        self.write("svc/deps/a.in", "-r b.in\n")
        self.write("svc/deps/b.in", "-r ../../shared/base.in\n-r ./a.in\nfastapi\n")  # a.in: a cycle
        self.write("shared/base.in", "kafka-python\n")

        self.assertEqual(self.found(), ("FastAPI", {"kafka"}))
        self.assertEqual(self.repo("svc")["components"][0]["evidence"][0]["file"], "../shared/base.in")

    def test_an_include_outside_the_unit_is_part_of_the_fingerprint(self):
        self.write("svc/requirements.txt", "-r ../shared/base.in\n")
        before = self.fingerprint()
        self.write("shared/base.in", "kafka-python\n")

        self.assertNotEqual(self.fingerprint(), before)

    def test_includes_that_are_skipped(self):
        with tempfile.TemporaryDirectory() as outside:
            for path in (os.path.join(outside, "x.txt"), os.path.join(self.root, "svc", ".env"), os.path.join(self.root, "svc", "secrets", "x.txt")):
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w", encoding="utf-8") as f:
                    f.write("redis\n")
            includes = ["missing.txt", "https://example.com/r.txt", outside + "/x.txt", "../../" + os.path.basename(outside) + "/x.txt", ".env", "secrets/x.txt", "x\0y", ".", ""]
            try:
                os.symlink(os.path.join(outside, "x.txt"), os.path.join(self.root, "svc", "link.in"))
                includes.append("link.in")
            except (OSError, NotImplementedError):
                pass  # Windows without the symlink privilege
            for include in includes:
                with self.subTest(include=include):
                    self.write("svc/requirements.txt", f"-r {include}\nfastapi\n")
                    self.assertEqual(self.found(), ("FastAPI", set()))
            if "link.in" in includes:
                os.makedirs(os.path.join(self.root, "svc", "requirements"))
                os.symlink(os.path.join(outside, "x.txt"), os.path.join(self.root, "svc", "requirements", "x.txt"))
                self.assertEqual(self.found(), ("FastAPI", set()))

    def test_a_unit_that_is_a_link_is_read_whole(self):
        with tempfile.TemporaryDirectory() as outside:
            for path, text in (("requirements.txt", "-r base.in\n"), ("base.in", "kafka-python\n")):
                with open(os.path.join(outside, path), "w", encoding="utf-8") as f:
                    f.write(text)
            try:
                os.symlink(outside, os.path.join(self.root, "linked"), target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("needs the symlink privilege")
            self.build()

            self.assertEqual(self.components("linked"), {"kafka": "declared"})


if __name__ == "__main__":
    unittest.main()
