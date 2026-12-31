"""Adds aiset-floor (tui/, a Go program) to the package: one wheel per system, so pip installs it next to aiset.

    python -m build && python tools/build_wheels.py [dist]

Takes the pure wheel in dist/ and writes the same package once per target, with the compiled program as a wheel
script. The pure wheel stays for every other system. Needs Go; compiles for all targets from any of them.
"""

import base64
import csv
import hashlib
import io
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

TUI = Path(__file__).resolve().parent.parent / "tui"
LICENSES = "aiset-floor-third-party.txt"

# (GOOS, GOARCH): platform tags. Without cgo the Linux program is static, so it runs on glibc and musl alike.
# macosx: the oldest macOS the Go version in tui/go.mod supports (https://go.dev/wiki/MinimumRequirements).
TARGETS = {
    ("windows", "amd64"): ["win_amd64"],
    ("windows", "arm64"): ["win_arm64"],
    ("linux", "amd64"): ["manylinux2014_x86_64", "manylinux_2_17_x86_64", "musllinux_1_1_x86_64"],
    ("linux", "arm64"): ["manylinux2014_aarch64", "manylinux_2_17_aarch64", "musllinux_1_1_aarch64"],
    ("darwin", "amd64"): ["macosx_13_0_x86_64"],
    ("darwin", "arm64"): ["macosx_13_0_arm64"],
}


def go(*args, target):
    env = {**os.environ, "CGO_ENABLED": "0", "GOOS": target[0], "GOARCH": target[1]}
    return subprocess.run(["go", *args], cwd=TUI, env=env, check=True, stdout=subprocess.PIPE).stdout.decode("utf-8")


def license_texts(name, folder):
    """A module's licence files; its README when it only names the licence there."""
    files = sorted(p for p in Path(folder).iterdir() if re.match(r"(?i)(licen[cs]e|copying|notice)", p.name))
    if not files:
        files = [p for p in Path(folder).glob("README*") if re.search(r"(?im)^#+ *licen[cs]e", p.read_text("utf-8"))]
    if not files:
        raise SystemExit(f"no licence found for {name} in {folder}")
    return "\n".join(p.read_text("utf-8").strip() + "\n" for p in files)


def third_party(target):
    """The licences of everything compiled into the program for this target."""
    goroot = go("env", "GOROOT", target=target).strip()
    modules = go("list", "-deps", "-f", "{{with .Module}}{{if not .Main}}{{.Path}} {{.Version}}\t{{.Dir}}{{end}}{{end}}",
                 ".", target=target)
    parts = [("Go standard library and runtime", goroot)]
    parts += [line.split("\t") for line in sorted(set(modules.splitlines())) if line]
    out = ["aiset-floor contains the software below, under these licences.\n"]
    out += [f"{'=' * 78}\n{name}\n{'=' * 78}\n\n{license_texts(name, folder)}" for name, folder in parts]
    return "\n".join(out).encode("utf-8")


def platform_wheel(pure, platforms, program, data, licenses):
    """Write the pure wheel's content plus the program as a wheel for `platforms`. Returns its path."""
    pure = Path(pure)
    name, version = pure.name.split("-")[:2]
    info = f"{name}-{version}.dist-info"
    with zipfile.ZipFile(pure) as z:
        files = {i.filename: (z.read(i), 0o644) for i in z.infolist() if not i.is_dir()}
    del files[f"{info}/RECORD"]

    files[f"{name}-{version}.data/scripts/{program}"] = (data, 0o755)
    files[f"{info}/licenses/{LICENSES}"] = (licenses, 0o644)
    metadata, found = re.subn(rb"(?m)^License-File: LICENSE(\r?\n)",
                              rb"\g<0>License-File: " + LICENSES.encode() + rb"\1", files[f"{info}/METADATA"][0], count=1)
    if not found:
        raise SystemExit(f"{pure.name}: METADATA has no 'License-File: LICENSE'")
    files[f"{info}/METADATA"] = (metadata, 0o644)
    tags = "".join(f"Tag: py3-none-{p}\n" for p in platforms)
    wheel = f"Wheel-Version: 1.0\nGenerator: aiset build_wheels\nRoot-Is-Purelib: false\n{tags}"
    files[f"{info}/WHEEL"] = (wheel.encode(), 0o644)

    record = io.StringIO()
    rows = csv.writer(record, lineterminator="\n")
    for path, (content, _) in files.items():
        digest = base64.urlsafe_b64encode(hashlib.sha256(content).digest()).rstrip(b"=").decode()
        rows.writerow([path, f"sha256={digest}", len(content)])
    rows.writerow([f"{info}/RECORD", "", ""])
    files[f"{info}/RECORD"] = (record.getvalue().encode("utf-8"), 0o644)

    out = pure.with_name(f"{name}-{version}-py3-none-{'.'.join(platforms)}.whl")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for path in sorted(files, key=lambda p: (p.startswith(info), p)):  # dist-info last, as the wheel spec asks
            content, mode = files[path]
            entry = zipfile.ZipInfo(path)
            entry.create_system = 3  # Unix, so the mode below counts wherever this runs
            entry.external_attr = (0o100000 | mode) << 16
            entry.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(entry, content)
    return out


def main():
    dist = Path(sys.argv[1] if len(sys.argv) > 1 else "dist").resolve()
    pure = list(dist.glob("aiset_cli-*-py3-none-any.whl"))
    if len(pure) != 1:
        raise SystemExit(f"expected one pure wheel in {dist}, found {len(pure)}; run `python -m build` first")
    build = dist / "aiset-floor.tmp"  # not a package file, so it must not stay in dist/
    for target, platforms in TARGETS.items():
        try:
            go("build", "-trimpath", "-ldflags=-s -w", "-o", str(build), ".", target=target)
            data = build.read_bytes()
        finally:
            build.unlink(missing_ok=True)
        program = "aiset-floor.exe" if target[0] == "windows" else "aiset-floor"
        print(platform_wheel(pure[0], platforms, program, data, third_party(target)).name, flush=True)


if __name__ == "__main__":
    main()
