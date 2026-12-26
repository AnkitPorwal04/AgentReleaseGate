"""Fetch one pinned publisher release; verify archive and executable before use."""
import argparse
import hashlib
import lzma
import os
from pathlib import Path
import platform
import tempfile
import urllib.request

VERSION = "28.5.0"
# GitHub go-gitea/gitea v28.5.0 release asset SHA-256 digests, pinned on 2026-12-26.
ASSETS = {
    ("Darwin", "arm64"): ("darwin-arm64", "f105d1c7dd4088f9aedfa59c96cf335dc88e4a4a0cd06ad9be66217d35504ba8", "7f69e4c66e1450a52f9016cd37dc83b2f86ad1e683c79bb560912862f17d217d"),
    ("Linux", "x86_64"): ("linux-amd64", "8acbab92d1a01ddb256898d361377423d5a2da6b937845f5d5b192a28eead023", "0f42727ad4b1ead8183b4dc73e6c5163a8c95ecb4317e766e6548cd81dc2c78b"),
}


def copy_and_digest(source, target, limit):
    digest = hashlib.sha256()
    count = 0
    while chunk := source.read(1024 * 1024):
        count += len(chunk)
        if count > limit:
            raise ValueError("release asset exceeds expected size limit")
        digest.update(chunk)
        target.write(chunk)
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        name, archive_digest, binary_digest = ASSETS[(platform.system(), platform.machine())]
    except KeyError:
        parser.error("unsupported staging host architecture")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    url = f"https://github.com/go-gitea/gitea/releases/download/v{VERSION}/gitea-{VERSION}-{name}.xz"
    with tempfile.TemporaryDirectory(prefix="arg-gitea-download-", dir=args.out.parent) as tmp:
        archive = Path(tmp) / "gitea.xz"
        executable = Path(tmp) / "gitea"
        with urllib.request.urlopen(url, timeout=30) as source, archive.open("wb") as target:
            if copy_and_digest(source, target, 64 * 1024 * 1024) != archive_digest:
                raise ValueError("Gitea archive digest mismatch")
        with lzma.open(archive, "rb") as source, executable.open("wb") as target:
            if copy_and_digest(source, target, 160 * 1024 * 1024) != binary_digest:
                raise ValueError("Gitea executable digest mismatch")
        executable.chmod(0o700)
        os.replace(executable, args.out)
    print(f"Verified Gitea {VERSION}: {binary_digest}")


if __name__ == "__main__":
    main()
