"""Run Tesseract OCR over scanned PNG billing documents and save raw text per document.

Reads PNG files from ``--scans-dir`` (default ``data/scans``) and writes one
UTF-8 ``.txt`` file per document into ``--output-dir`` (default ``data/ocr``).
The raw OCR text is stored unaltered for downstream extraction and evaluation.

Backend resolution order:
1. Local Tesseract binary (explicit ``--tesseract-cmd``, ``TESSERACT_CMD``, ``PATH``,
   or standard Windows install paths), invoked via ``pytesseract``.
2. Docker fallback image (``snf-tesseract:local``, built from ``Dockerfile.tesseract``)
   when Tesseract cannot be installed locally (see ``docs/BRIEF.md``).
"""

from __future__ import annotations

import argparse
import os
import shlex
import shutil
import subprocess
from pathlib import Path

import pytesseract
from PIL import Image

DEFAULT_SCANS_DIR = Path("data/scans")
DEFAULT_OCR_DIR = Path("data/ocr")
DEFAULT_TESSERACT_CONFIG = "--psm 4"
DEFAULT_DOCKER_IMAGE = "snf-tesseract:local"

_WINDOWS_TESSERACT_CANDIDATES = (
    Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
    Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
)


def find_tesseract_cmd(explicit_cmd: str | None = None) -> str:
    """Locate a local Tesseract binary, raising RuntimeError if unavailable."""
    if explicit_cmd:
        if Path(explicit_cmd).is_file() or shutil.which(explicit_cmd):
            return explicit_cmd
        raise RuntimeError(f"Specified Tesseract binary not found: {explicit_cmd}")

    env_cmd = os.environ.get("TESSERACT_CMD")
    if env_cmd:
        if Path(env_cmd).is_file() or shutil.which(env_cmd):
            return env_cmd
        raise RuntimeError(f"TESSERACT_CMD points to missing binary: {env_cmd}")

    on_path = shutil.which("tesseract")
    if on_path:
        return on_path

    candidates = list(_WINDOWS_TESSERACT_CANDIDATES)
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        candidates.append(Path(local_app_data) / "Programs" / "Tesseract-OCR" / "tesseract.exe")

    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)

    raise RuntimeError(
        "Local Tesseract OCR binary not found. Install Tesseract locally "
        "(e.g., `winget install tesseract-ocr.tesseract`), set TESSERACT_CMD, "
        f"or build the Docker fallback image (`docker build -f Dockerfile.tesseract -t {DEFAULT_DOCKER_IMAGE} .`)."
    )


def _docker_image_available(image: str = DEFAULT_DOCKER_IMAGE) -> bool:
    """Return True if Docker is reachable and ``image`` exists locally."""
    if not shutil.which("docker"):
        return False
    proc = subprocess.run(
        ["docker", "image", "inspect", image],
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.returncode == 0


def resolve_ocr_backend(
    explicit_cmd: str | None = None,
    *,
    docker_image: str = DEFAULT_DOCKER_IMAGE,
    force_docker: bool = False,
) -> tuple[str, str]:
    """Resolve the OCR backend as ``("local", cmd_path)`` or ``("docker", image)``."""
    if not force_docker:
        try:
            return ("local", find_tesseract_cmd(explicit_cmd))
        except RuntimeError:
            if explicit_cmd:
                raise

    if _docker_image_available(docker_image):
        return ("docker", docker_image)

    raise RuntimeError(
        "Neither a local Tesseract binary nor the Docker fallback image "
        f"'{docker_image}' is available. Install Tesseract locally or run: "
        f"docker build -f Dockerfile.tesseract -t {docker_image} ."
    )


def _ocr_image_docker(
    image_path: Path,
    *,
    docker_image: str = DEFAULT_DOCKER_IMAGE,
    lang: str = "eng",
    config: str = DEFAULT_TESSERACT_CONFIG,
) -> str:
    """Run Tesseract inside the local Docker image on a single PNG file."""
    resolved = image_path.resolve()
    mount_dir = str(resolved.parent)
    extra_args = shlex.split(config) if config else []
    cmd = [
        "docker",
        "run",
        "--rm",
        "-v",
        f"{mount_dir}:/work:ro",
        docker_image,
        f"/work/{resolved.name}",
        "stdout",
        "-l",
        lang,
        *extra_args,
    ]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Docker Tesseract failed on {image_path.name}: {proc.stderr.strip()}")
    return proc.stdout


def ocr_image(
    image_path: Path,
    *,
    tesseract_cmd: str | None = None,
    docker_image: str = DEFAULT_DOCKER_IMAGE,
    force_docker: bool = False,
    lang: str = "eng",
    config: str = DEFAULT_TESSERACT_CONFIG,
) -> str:
    """Extract raw text from a single PNG image using local Tesseract or Docker fallback."""
    backend, target = resolve_ocr_backend(
        explicit_cmd=tesseract_cmd,
        docker_image=docker_image,
        force_docker=force_docker,
    )
    if backend == "docker":
        return _ocr_image_docker(
            image_path,
            docker_image=target,
            lang=lang,
            config=config,
        )

    pytesseract.pytesseract.tesseract_cmd = target
    with Image.open(image_path) as img:
        return pytesseract.image_to_string(img, lang=lang, config=config)


def ocr_directory(
    scans_dir: Path = DEFAULT_SCANS_DIR,
    output_dir: Path = DEFAULT_OCR_DIR,
    *,
    tesseract_cmd: str | None = None,
    docker_image: str = DEFAULT_DOCKER_IMAGE,
    force_docker: bool = False,
    lang: str = "eng",
    config: str = DEFAULT_TESSERACT_CONFIG,
) -> dict[str, Path]:
    """Run OCR on every ``*.png`` file in ``scans_dir`` and write ``<doc_id>.txt`` files."""
    png_files = sorted(scans_dir.glob("*.png"))
    if not png_files:
        raise FileNotFoundError(f"No PNG files found in {scans_dir}")

    backend, target = resolve_ocr_backend(
        explicit_cmd=tesseract_cmd,
        docker_image=docker_image,
        force_docker=force_docker,
    )
    output_dir.mkdir(parents=True, exist_ok=True)

    results: dict[str, Path] = {}
    for png_path in png_files:
        doc_id = png_path.stem
        raw_text = ocr_image(
            png_path,
            tesseract_cmd=target if backend == "local" else None,
            docker_image=target if backend == "docker" else docker_image,
            force_docker=(backend == "docker"),
            lang=lang,
            config=config,
        )
        out_path = output_dir / f"{doc_id}.txt"
        out_path.write_text(raw_text, encoding="utf-8")
        results[doc_id] = out_path

    return results


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run Tesseract OCR on scanned PNG billing documents and save raw text."
    )
    parser.add_argument(
        "--scans-dir",
        type=Path,
        default=DEFAULT_SCANS_DIR,
        help=f"Directory containing scanned PNG files (default: {DEFAULT_SCANS_DIR})",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OCR_DIR,
        help=f"Directory to write raw OCR .txt files (default: {DEFAULT_OCR_DIR})",
    )
    parser.add_argument(
        "--tesseract-cmd",
        type=str,
        default=None,
        help="Optional explicit path to a local tesseract executable.",
    )
    parser.add_argument(
        "--docker",
        action="store_true",
        help=f"Force Docker fallback image ({DEFAULT_DOCKER_IMAGE}).",
    )
    parser.add_argument(
        "--config",
        type=str,
        default=DEFAULT_TESSERACT_CONFIG,
        help=f"Tesseract CLI config flags (default: '{DEFAULT_TESSERACT_CONFIG}')",
    )
    args = parser.parse_args()

    backend, target = resolve_ocr_backend(
        explicit_cmd=args.tesseract_cmd,
        force_docker=args.docker,
    )
    outputs = ocr_directory(
        scans_dir=args.scans_dir,
        output_dir=args.output_dir,
        tesseract_cmd=args.tesseract_cmd,
        force_docker=args.docker,
        config=args.config,
    )
    print(f"OCR complete for {len(outputs)} documents via {backend} ({target}) -> '{args.output_dir}':")
    for doc_id, txt_path in outputs.items():
        char_count = len(txt_path.read_text(encoding="utf-8"))
        print(f"  {doc_id}: {char_count} chars -> {txt_path}")


if __name__ == "__main__":
    main()
