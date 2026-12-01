"""Read vendor inputs as data. Keep ASAR external entries and ZIP members intact."""
from __future__ import annotations
import hashlib
import io
import json
import mmap
from pathlib import Path, PurePosixPath
import struct
import zipfile


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def checked_name(key):
    if not key or key in (".", "..") or any(c in key for c in "/\\:\0"):
        raise ValueError("资源包中含有不安全的条目名称")


class Asar:
    def __init__(self, data):
        self.data = data
        size, header_size, payload, json_size = struct.unpack_from("<4I", data)
        self.start = 8 + header_size
        if size != 4 or header_size != payload + 4 or 4 + json_size > payload or self.start > len(data):
            raise ValueError("不支持此 ASAR 格式")
        self.raw_header = data[16:16 + json_size]
        self.header = json.loads(self.raw_header)
        self.entries = {}
        self._visit(self.header["files"], "")

    def _visit(self, tree, prefix):
        for key, entry in tree.items():
            checked_name(key)
            path = prefix + key
            if "files" in entry:
                self._visit(entry["files"], path + "/")
            else:
                self.entries[path] = entry

    def read(self, path):
        e = self.entries[path]
        start = self.start + int(e["offset"])
        if start < self.start or e["size"] < 0 or start + e["size"] > len(self.data):
            raise ValueError("ASAR 中的文件范围无效")
        return self.data[start:start + e["size"]]

    def check(self, external):
        for path, entry in self.entries.items():
            if "link" in entry:
                continue
            if entry.get("unpacked"):
                ext = external.joinpath(*PurePosixPath(path).parts)
                if not ext.resolve().is_relative_to(external.resolve()):
                    raise ValueError("外置资源越界")
                data = ext.read_bytes()
            else:
                data = self.read(path)
            info = entry.get("integrity", {})
            if len(data) != entry["size"] or info.get("algorithm") != "SHA256" or sha(data) != info.get("hash"):
                raise ValueError("资源校验失败 " + path)
            block = info["blockSize"]
            if not isinstance(block, int) or block <= 0:
                raise ValueError("ASAR 校验块大小无效")
            hashes = [sha(data[i:i + block]) for i in range(0, len(data), block)]
            if info["blocks"] != (hashes or [sha(b"")]) and not (not data and info["blocks"] == []):
                raise ValueError("资源分块校验失败 " + path)

    def rebuild(self, changes):
        # Mutate a private header so subsequent operations can still read the original.
        target = Asar(self.data)
        body = io.BytesIO()
        for path, entry in target.entries.items():
            if "offset" not in entry:
                continue
            data = changes[path] if path in changes else self.read(path)
            entry["offset"] = str(body.tell())
            if path in changes:
                entry["size"] = len(data)
                integrity = entry["integrity"]
                step = integrity["blockSize"]
                integrity.update(hash=sha(data), blocks=[sha(data[i:i + step]) for i in range(0, len(data), step)] or [sha(b"")])
            body.write(data)
        header = json.dumps(target.header, ensure_ascii=False, separators=(",", ":")).encode()
        pad = (-len(header)) % 4
        return struct.pack("<4I", 4, 8 + len(header) + pad, 4 + len(header) + pad, len(header)) + header + bytes(pad) + body.getvalue()


def inspect_launcher(executable):
    marker = b"dL7pKGdnNz796PbbjQWNKmHXBZaB9tsX"
    with executable.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as image:
        pos = image.find(marker)
        if pos < 0 or image.find(marker, pos + 1) >= 0:
            raise ValueError("无法确认 Electron Fuses")
        at = pos + len(marker)
        version, count = image[at:at + 2]
        wire = image[at + 2:at + 2 + count]
        if version != 1 or len(wire) < 6 or wire[4:5] != b"0":
            raise ValueError("客户端启用了 ASAR 完整性保护，或使用了未知格式。已停止。")
        # Read the named Integrity/ElectronAsar resource, without loading the executable.
        pe = struct.unpack_from("<I", image, 60)[0]
        if image[pe:pe+4] != b"PE\0\0":
            raise ValueError("启动程序不是 PE 文件")
        sections = struct.unpack_from("<H", image, pe + 6)[0]
        optional_size = struct.unpack_from("<H", image, pe + 20)[0]
        opt = pe + 24
        directory = opt + (112 if struct.unpack_from("<H", image, opt)[0] == 523 else 96)
        resource_rva = struct.unpack_from("<I", image, directory + 16)[0]
        def file_offset(rva):
            for i in range(sections):
                size, start, physical, offset = struct.unpack_from("<4I", image, opt + optional_size + i * 40 + 8)
                if start <= rva < start + min(size, physical):
                    return offset + rva - start
            raise ValueError("启动器资源表无效")
        base = file_offset(resource_rva)
        def entries(offset):
            named, ids = struct.unpack_from("<HH", image, base + offset + 12)
            for i in range(named + ids):
                key, address = struct.unpack_from("<II", image, base + offset + 16 + i * 8)
                if key & 0x80000000:
                    at = base + (key & 0x7fffffff)
                    length = struct.unpack_from("<H", image, at)[0]
                    key = image[at + 2:at + 2 + 2 * length].decode("utf-16-le").lower()
                yield key, address
        for typ, t in entries(0):
            if typ != "integrity": continue
            for key, k in entries(t & 0x7fffffff):
                if key != "electronasar": continue
                for _, record in entries(k & 0x7fffffff):
                    rva, length = struct.unpack_from("<II", image, base + record)
                    off = file_offset(rva)
                    items = json.loads(image[off:off + length].rstrip(b"\0"))
                    for it in items:
                        if it["file"].replace("\\", "/").lower() == "resources/app.asar" and it["alg"] == "SHA256":
                            return wire.decode(), it["value"].lower()
    raise ValueError("启动器中没有可核对的本版原包指纹")


def frontend_zip(server):
    matches = []
    with server.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
        if data.find(b"web_bundle_path") < 0 or data.find(b"compiled web UI to serve") < 0:
            raise ValueError("此版本未识别到本地 Web 资源包参数")
        mark = b"PK\x05\x06"
        pos = data.find(mark)
        while pos >= 0:
            if pos + 22 <= len(data):
                disk, cd_disk, count_disk, count, size, off, comment = struct.unpack_from("<4H2IH", data, pos + 4)
                start, end = pos - size - off, pos + 22 + comment
                if disk == cd_disk == 0 and count_disk == count and start >= 0 and end <= len(data) and data[start:start+4] == b"PK\x03\x04":
                    blob = data[start:end]
                    with zipfile.ZipFile(io.BytesIO(blob)) as z:
                        if "index.html" in z.namelist() and len(z.infolist()) == count:
                            if len(set(z.namelist())) != count or z.testzip():
                                raise ValueError("Web 资源包校验失败")
                            matches.append(blob)
            pos = data.find(mark, pos + 4)
    if len(matches) != 1:
        raise ValueError("未能唯一定位本版主界面资源包")
    return matches[0]
