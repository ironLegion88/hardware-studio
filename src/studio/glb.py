"""Write glTF 2.0 binaries with explicit per-product mesh nodes."""

import json
import struct

import DracoPy
import numpy as np

DRACO = "KHR_draco_mesh_compression"


class BinaryGLTF:
    def __init__(self):
        self.data = bytearray()
        self.doc = {
            "asset": {"version": "2.0", "generator": "hardware-studio"},
            "scene": 0,
            "nodes": [],
            "meshes": [],
            "materials": [],
            "accessors": [],
            "bufferViews": [],
        }

    def view(self, data):
        self.data.extend(b"\0" * (-len(self.data) % 4))
        self.doc["bufferViews"].append({
            "buffer": 0, "byteOffset": len(self.data), "byteLength": len(data),
        })
        self.data.extend(data)
        return len(self.doc["bufferViews"]) - 1

    def accessor(self, array, fmt, *, compressed=False, extrema=False):
        component = 5125 if array.dtype == np.uint32 else 5126
        accessor = {"componentType": component, "count": len(array), "type": fmt}
        if extrema:
            accessor["min"] = array.min(axis=0).tolist()
            accessor["max"] = array.max(axis=0).tolist()
        if not compressed:
            accessor["bufferView"] = self.view(array.astype(array.dtype.newbyteorder("<")).tobytes())
        self.doc["accessors"].append(accessor)
        return len(self.doc["accessors"]) - 1

    def material(self, color):
        material = {"pbrMetallicRoughness": {
            "baseColorFactor": [*color, 1], "metallicFactor": 0, "roughnessFactor": 0.56,
        }}
        materials = self.doc["materials"]
        if material not in materials:
            materials.append(material)
        return materials.index(material)

    def mesh(self, mesh, compress):
        primitives = []
        for color, positions, normals, faces in mesh.primitives:
            primitive = {"material": self.material(color)}
            if compress:
                blob = DracoPy.encode(
                    positions.astype(np.float64), faces, normals=normals.astype(np.float64),
                    quantization_bits=18, normal_quantization_bits=12, compression_level=7,
                )
                decoded = DracoPy.decode(blob)
                mapping = {attr["attribute_type"]: attr["unique_id"] for attr in decoded.attributes}
                primitive["extensions"] = {DRACO: {
                    "bufferView": self.view(blob), "attributes": {"POSITION": mapping[0], "NORMAL": mapping[1]},
                }}
                positions, faces, normals = decoded.points, decoded.faces, decoded.normals
            primitive["attributes"] = {
                "POSITION": self.accessor(positions, "VEC3", compressed=compress, extrema=True),
                "NORMAL": self.accessor(normals, "VEC3", compressed=compress),
            }
            primitive["indices"] = self.accessor(faces.astype(np.uint32).reshape(-1), "SCALAR", compressed=compress)
            primitives.append(primitive)
        index = len(self.doc["meshes"])
        self.doc["nodes"].append({"name": mesh.id, "mesh": index})
        self.doc["meshes"].append({"name": mesh.id, "primitives": primitives})

    def save(self, path, compress):
        self.doc["scenes"] = [{"nodes": list(range(len(self.doc["nodes"])))}]
        self.doc["buffers"] = [{"byteLength": len(self.data)}]
        if compress:
            self.doc["extensionsUsed"] = self.doc["extensionsRequired"] = [DRACO]
        metadata = json.dumps(self.doc, separators=(",", ":"), ensure_ascii=False).encode()
        metadata += b" " * (-len(metadata) % 4)
        self.data.extend(b"\0" * (-len(self.data) % 4))
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("wb") as file:
            file.write(struct.pack("<4sII", b"glTF", 2, 28 + len(metadata) + len(self.data)))
            file.write(struct.pack("<I4s", len(metadata), b"JSON"))
            file.write(metadata)
            file.write(struct.pack("<I4s", len(self.data), b"BIN\0"))
            file.write(self.data)


def write_glb(path, meshes, *, compress=True):
    gltf = BinaryGLTF()
    for mesh in meshes:
        gltf.mesh(mesh, compress)
    gltf.save(path, compress)
