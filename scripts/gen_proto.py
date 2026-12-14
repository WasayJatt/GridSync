"""Generate Python gRPC stubs from proto/gridsync.proto.

Usage (from the repository root):

    python scripts/gen_proto.py          # regenerate
    python scripts/gen_proto.py --check  # fail if committed stubs are stale (CI)

Stubs are written to src/gridsync/networking/generated/ and the generated
absolute import is rewritten to a package-relative import.
"""

import argparse
import sys
import tempfile
from pathlib import Path

from grpc_tools import protoc

ROOT = Path(__file__).resolve().parents[1]
PROTO_DIR = ROOT / "proto"
OUT_DIR = ROOT / "src" / "gridsync" / "networking" / "generated"
FILES = ("gridsync_pb2.py", "gridsync_pb2.pyi", "gridsync_pb2_grpc.py")


def generate(target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    include = Path(protoc.__file__).parent / "_proto"
    code = protoc.main([
        "grpc_tools.protoc",
        f"-I{PROTO_DIR}",
        f"-I{include}",
        f"--python_out={target}",
        f"--pyi_out={target}",
        f"--grpc_python_out={target}",
        str(PROTO_DIR / "gridsync.proto"),
    ])
    if code != 0:
        raise SystemExit(f"protoc failed with exit code {code}")
    grpc_file = target / "gridsync_pb2_grpc.py"
    text = grpc_file.read_text(encoding="utf-8")
    text = text.replace("import gridsync_pb2 as gridsync__pb2", "from . import gridsync_pb2 as gridsync__pb2")
    grpc_file.write_text(text, encoding="utf-8")
    (target / "__init__.py").write_text('"""Generated gRPC stubs. Do not edit; run scripts/gen_proto.py."""\n', encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if not args.check:
        generate(OUT_DIR)
        print(f"Generated stubs in {OUT_DIR.relative_to(ROOT)}")
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        fresh = Path(tmp)
        generate(fresh)
        stale = [
            name for name in FILES
            if not (OUT_DIR / name).exists()
            or (OUT_DIR / name).read_text(encoding="utf-8") != (fresh / name).read_text(encoding="utf-8")
        ]
    if stale:
        print("Stale generated stubs: " + ", ".join(stale) + ". Run python scripts/gen_proto.py")
        return 1
    print("Generated stubs are up to date")
    return 0


if __name__ == "__main__":
    sys.exit(main())
