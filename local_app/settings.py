"""Validated, versioned preferences. Camera images and identities are never saved."""
from __future__ import annotations

import json
import math
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path


@dataclass
class Settings:
    version: int = 4
    camera: int = 0
    mode: str = "normal"
    background_source: str = "automatic"
    background_path: str = ""
    mirror: bool = True
    fps: float = 30.0
    width: int = 960
    height: int = 540
    camera_quality: str = "auto"
    framing: str = "cover"
    sensitivity: float = 0.62
    normal_seconds: float = 3.6
    naruto_seconds: float = 1.45
    teleport_seconds: float = .25
    teleport_hold: float = 1.0
    spider_seconds: float = .65
    cloak_seconds: float = 2.25
    void_seconds: float = 2.65
    virtual_camera: bool | None = None

    def validate(self):
        if self.version != 4:
            raise ValueError("Unsupported settings version")
        if self.mode not in ("normal", "naruto", "teleport", "spider", "mystic", "cloak", "void"):
            raise ValueError("Unknown effect")
        if self.background_source not in ("automatic", "empty", "image"):
            raise ValueError("Unknown background source")
        if self.camera_quality not in ("auto", "native") or self.framing not in ("cover", "contain"):
            raise ValueError("Invalid camera quality or framing")
        for name, lo, hi in (("camera", 0, 99), ("width", 160, 3840),
                             ("height", 120, 2160), ("fps", 1, 120),
                             ("sensitivity", .5, .95), ("normal_seconds", .2, 10),
                             ("naruto_seconds", .2, 10), ("teleport_seconds", .2, 10),
                             ("teleport_hold", .3, 3), ("spider_seconds", .5, 10),
                             ("cloak_seconds", .5, 10), ("void_seconds", .5, 10)):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not lo <= value <= hi:
                raise ValueError(f"Invalid {name}")
        for name in ("camera", "width", "height"):
            if not isinstance(getattr(self, name), int):
                raise ValueError(f"{name} must be an integer")
        if not isinstance(self.mirror, bool) or (self.virtual_camera is not None and not isinstance(self.virtual_camera, bool)):
            raise ValueError("Invalid camera options")
        if not isinstance(self.background_path, str):
            raise ValueError("Invalid image path")
        return self


def settings_path() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", str(Path.home() / ".local"))) / "VanishCam" / "settings.json"


def load_settings(path: Path | None = None) -> Settings:
    try:
        data = json.loads((path or settings_path()).read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("version", 1) == 1:
            data["version"] = 2
            # Replace the previous default once; preserve explicitly different
            # durations and all other preferences across this visual revision.
            if data.get("spider_seconds", 2.) == 2.:
                data["spider_seconds"] = .65
        if isinstance(data, dict) and data.get("version") == 2:
            data["version"] = 3
            if data.get("teleport_seconds", .8) == .8:
                data["teleport_seconds"] = .25
        if isinstance(data, dict) and data.get("version") == 3:
            data["version"] = 4
        if isinstance(data, dict) and data.get("mode") in ("cloak", "void"):
            data["mode"] = "mystic"
        allowed = {f.name for f in fields(Settings)}
        return Settings(**{k: v for k, v in data.items() if k in allowed}).validate()
    except (OSError, ValueError, TypeError, AttributeError):
        return Settings()


def save_settings(settings: Settings, path: Path | None = None) -> None:
    settings.validate()
    destination = path or settings_path()
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(".tmp")
    try:
        temporary.write_text(json.dumps(asdict(settings), ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
