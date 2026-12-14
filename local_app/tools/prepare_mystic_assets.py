"""Bake the supplied GLBs into local, CPU-friendly webcam assets.

The runtime mesh keeps its geometry, UV texture and normals. Baked views remain
available for CPU fallback; the portal keeps animated spark textures. Originals
are read only. Run with --cloak, --portal and --video paths to rebuild.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess

import cv2
import numpy as np


class GLB:
    def __init__(self, path):
        data = Path(path).read_bytes()
        if data[:4] != b"glTF":
            raise ValueError("Expected a binary glTF file")
        length = struct.unpack_from("<I", data, 12)[0]
        self.doc = json.loads(data[20:20+length])
        offset = 20+length
        self.binary = data[offset+8:offset+8+struct.unpack_from("<I", data, offset)[0]]
        self.sha256 = hashlib.sha256(data).hexdigest()

    def accessor(self, index):
        item = self.doc["accessors"][index]
        view = self.doc["bufferViews"][item["bufferView"]]
        dtype = np.dtype({5121: "u1", 5123: "<u2", 5125: "<u4", 5126: "<f4"}[item["componentType"]])
        channels = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}[item["type"]]
        return np.ndarray((item["count"], channels), dtype=dtype, buffer=self.binary,
            offset=view.get("byteOffset", 0)+item.get("byteOffset", 0),
            strides=(view.get("byteStride", dtype.itemsize*channels), dtype.itemsize)).copy()

    def image(self, index):
        view = self.doc["bufferViews"][self.doc["images"][index]["bufferView"]]
        start = view.get("byteOffset", 0)
        return cv2.imdecode(np.frombuffer(self.binary[start:start+view["byteLength"]], np.uint8), cv2.IMREAD_COLOR)


def cloak_view(model, angle):
    primitive = model.doc["meshes"][0]["primitives"][0]
    vertices = model.accessor(primitive["attributes"]["POSITION"])
    normals = model.accessor(primitive["attributes"]["NORMAL"])
    uv = model.accessor(primitive["attributes"]["TEXCOORD_0"])
    faces = model.accessor(primitive["indices"]).reshape(-1, 3)
    material = model.doc["materials"][primitive["material"]]
    texture_index = material["pbrMetallicRoughness"]["baseColorTexture"]["index"]
    texture = model.image(model.doc["textures"][texture_index]["source"])
    theta = np.deg2rad(angle)
    rotation = np.float32([[np.cos(theta), 0, np.sin(theta)], [0, 1, 0], [-np.sin(theta), 0, np.cos(theta)]])
    vertices = vertices @ rotation.T
    normals = normals @ rotation.T
    height, width = 768, 640
    scale = (height-24)/np.ptp(vertices[:, 1])
    points = np.column_stack(((vertices[:, 0]-(vertices[:, 0].min()+vertices[:, 0].max())*.5)*scale+width*.5,
                              (vertices[:, 1].max()-vertices[:, 1])*scale+12, vertices[:, 2]))
    rgba = np.zeros((height, width, 4), np.uint8)
    depth = np.full((height, width), -np.inf, np.float32)
    light = np.float32([-.3, .45, .84])
    for face in faces:
        tri = points[face]
        x0, y0 = np.maximum(0, np.floor(tri[:, :2].min(axis=0)).astype(int))
        x1, y1 = np.minimum([width-1, height-1], np.ceil(tri[:, :2].max(axis=0)).astype(int))
        if x0 > x1 or y0 > y1:
            continue
        a, b, c = tri
        denom = (b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1])
        if abs(denom) < 1e-8:
            continue
        xx, yy = np.meshgrid(np.arange(x0, x1+1)+.5, np.arange(y0, y1+1)+.5)
        w0 = ((b[1]-c[1])*(xx-c[0])+(c[0]-b[0])*(yy-c[1]))/denom
        w1 = ((c[1]-a[1])*(xx-c[0])+(a[0]-c[0])*(yy-c[1]))/denom
        w2 = 1-w0-w1
        z = w0*a[2]+w1*b[2]+w2*c[2]
        take = (w0 >= -.001)&(w1 >= -.001)&(w2 >= -.001)&(z > depth[y0:y1+1, x0:x1+1])
        if not take.any():
            continue
        weights = np.stack((w0[take], w1[take], w2[take]), axis=1)
        sample = weights @ uv[face]
        tx = np.clip(np.rint(sample[:, 0]*(texture.shape[1]-1)).astype(int), 0, texture.shape[1]-1)
        ty = np.clip(np.rint(sample[:, 1]*(texture.shape[0]-1)).astype(int), 0, texture.shape[0]-1)
        shading = .74+.48*np.abs((weights @ normals[face]) @ light)
        color = texture[ty, tx].astype(np.float32)*shading[:, None]
        color *= np.float32([.94, .98, 1.16])  # Deep crimson, preserving the source brocade.
        patch = rgba[y0:y1+1, x0:x1+1]
        patch[take, :3] = np.clip(color, 0, 255).astype(np.uint8)
        patch[take, 3] = 255
        depth[y0:y1+1, x0:x1+1][take] = z[take]
    return cv2.resize(rgba, (320, 384), interpolation=cv2.INTER_AREA)


def prepare(cloak, portal, video, output):
    output.mkdir(parents=True, exist_ok=True)
    cape, ring = GLB(cloak), GLB(portal)
    views = np.stack([cloak_view(cape, angle) for angle in (-32, 0, 32)])
    outer_views = np.stack([cloak_view(cape, angle) for angle in (148, 180, 212)])
    # Swirl materials are animation frames, separate from the GLB environment.
    sparks = []
    for material in ring.doc["materials"]:
        if material.get("name", "").startswith("swirl"):
            texture = material["pbrMetallicRoughness"]["baseColorTexture"]["index"]
            im = ring.image(ring.doc["textures"][texture]["source"])
            # Remove the empty widescreen margins; retain every travelling spark.
            sparks.append(cv2.resize(im[:, 90:422], (256, 256), interpolation=cv2.INTER_AREA))
    np.savez_compressed(output/"mystic-models.npz", cloak=views, portal=np.stack(sparks))
    np.savez_compressed(output/"mystic-cloak-outer.npz", cloak=outer_views)
    primitive = cape.doc["meshes"][0]["primitives"][0]
    material = cape.doc["materials"][primitive["material"]]
    texture_index = material["pbrMetallicRoughness"]["baseColorTexture"]["index"]
    np.savez_compressed(output/"mystic-cloak-mesh.npz",
        vertices=cape.accessor(primitive["attributes"]["POSITION"]).astype('f4'),
        normals=cape.accessor(primitive["attributes"]["NORMAL"]).astype('f4'),
        uv=cape.accessor(primitive["attributes"]["TEXCOORD_0"]).astype('f4'),
        indices=cape.accessor(primitive["indices"]).reshape(-1).astype('u4'),
        texture=cape.image(cape.doc["textures"][texture_index]["source"]))
    cv2.imwrite(str(output/"mystic-cloak-preview.png"), views[1])
    # The supplied clip starts drawing at ~2.5 s. Keep that attack and the
    # following crackling sustain, with short fades to prevent playback clicks.
    for name, start, duration in (("mystic-portal.wav", 2.48, 4.8), ("mystic-cloak.wav", 3.15, .85),
                                  ("mystic-pull.wav", 5.1, 1.7)):
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", str(start),
            "-i", str(video), "-t", str(duration), "-vn", "-af",
            f"afade=t=in:d=0.015,afade=t=out:st={duration-.09}:d=0.09", "-ar", "44100", "-ac", "2",
            "-c:a", "pcm_s16le", str(output/name)], check=True)
    manifest = {"cloak": {**cape.doc["asset"].get("extras", {}), "sha256": cape.sha256},
                "portal": {**ring.doc["asset"].get("extras", {}), "sha256": ring.sha256},
                "audio": {"source": Path(video).name, "sha256": hashlib.sha256(Path(video).read_bytes()).hexdigest(),
                          "portal_range": [2.48, 7.28], "cloak_range": [3.15, 4.0], "pull_range": [5.1, 6.8]}}
    (output/"mystic-sources.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Baked {len(views)} mesh views and {len(sparks)} portal frames into {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cloak", type=Path, required=True)
    parser.add_argument("--portal", type=Path, required=True)
    parser.add_argument("--video", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parents[1]/"assets")
    args = parser.parse_args()
    prepare(args.cloak, args.portal, args.video, args.output)
