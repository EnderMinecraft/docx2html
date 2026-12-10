from __future__ import annotations

import base64
import io
import posixpath
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from PIL import Image


MIME_MAP = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
    ".bmp": "image/bmp",
}


@dataclass
class MediaAsset:
    filename: str
    data: bytes
    mime_type: str


@dataclass
class MediaHandler:
    mode: str = "base64"  # "base64" | "assets"
    assets: Dict[str, MediaAsset] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)
    _path_to_filename: Dict[str, str] = field(default_factory=dict)

    def register_image(self, media_path: str, raw_bytes: bytes) -> Optional[str]:
        if media_path in self._path_to_filename:
            fname = self._path_to_filename[media_path]
            return self._src_for(self.assets[fname])

        base_name = posixpath.basename(media_path)
        stem, ext = posixpath.splitext(base_name)
        ext_low = ext.lower()

        data = raw_bytes
        final_ext = ext_low
        mime = MIME_MAP.get(ext_low)

        if mime is None:
            # Attempt conversion via Pillow (e.g., TIFF, EMF/WMF if supported)
            try:
                with Image.open(io.BytesIO(raw_bytes)) as im:
                    buf = io.BytesIO()
                    im.convert("RGBA").save(buf, format="PNG")
                    data = buf.getvalue()
                    final_ext = ".png"
                    mime = "image/png"
            except Exception:
                self.warnings.append(f"Unsupported image format '{base_name}'; skipped or left as raw.")
                return None

        candidate = f"{stem}{final_ext}"
        idx = 1
        while candidate in self.assets:
            candidate = f"{stem}_{idx}{final_ext}"
            idx += 1

        asset = MediaAsset(filename=candidate, data=data, mime_type=mime)
        self.assets[candidate] = asset
        self._path_to_filename[media_path] = candidate
        return self._src_for(asset)

    def _src_for(self, asset: MediaAsset) -> str:
        if self.mode == "assets":
            return f"assets/{asset.filename}"
        b64 = base64.b64encode(asset.data).decode("ascii")
        return f"data:{asset.mime_type};base64,{b64}"

    def write_assets_to(self, output_dir: Path) -> List[Path]:
        if not self.assets:
            return []
        assets_dir = output_dir / "assets"
        assets_dir.mkdir(parents=True, exist_ok=True)
        written: List[Path] = []
        for asset in self.assets.values():
            target = assets_dir / asset.filename
            target.write_bytes(asset.data)
            written.append(target)
        return written
