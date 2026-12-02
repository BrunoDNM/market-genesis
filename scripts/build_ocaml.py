"""Build the native library with Dune and copy it alongside the Python wrapper."""

from pathlib import Path
import hashlib
import json
import shutil
import subprocess

root = Path(__file__).resolve().parents[1]
subprocess.run(
    [
        "sh",
        str(root / "scripts/ocaml.sh"),
        "dune",
        "build",
        "--profile",
        "release",
        "libmarket_genesis_ocaml.so",
    ],
    check=True,
)
temporary = root / "market_genesis_native/libmarket_genesis_ocaml.so.tmp"
shutil.copyfile(root / "ocaml/_build/default/libmarket_genesis_ocaml.so", temporary)
temporary.chmod(0o755)
temporary.replace(root / "market_genesis_native/libmarket_genesis_ocaml.so")


def version(*args):
    return subprocess.check_output(["sh", str(root / "scripts/ocaml.sh"), *args], text=True).strip()


metadata = {
    "ocaml": version("ocamlc", "-version"),
    "dune": version("dune", "--version"),
    "abi": 1,
    "library_sha256": hashlib.sha256(
        (root / "market_genesis_native/libmarket_genesis_ocaml.so").read_bytes()
    ).hexdigest(),
}
(root / "market_genesis_native/ocaml_build.json").write_text(json.dumps(metadata, indent=2) + "\n")
print("Built market_genesis_native/libmarket_genesis_ocaml.so")
