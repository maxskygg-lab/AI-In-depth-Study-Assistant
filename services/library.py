"""站内个人文库。只通过服务端生成的高熵登录码访问独立的版本化快照。"""

import base64
import hmac
import json
import re
import secrets
import threading
import time
import zlib
from dataclasses import dataclass, field

import streamlit as st
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes as crypto_hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .config import PINECONE_API_KEY, PINECONE_INDEX_NAME
from .log import get_logger

logger = get_logger("library")
# 全站只占一个独立 namespace。每次读取仅按当前工作区的具体 ID 取数。
_NAMESPACE = "personal-libraries-v1"
_BLOCK = 22_500  # 加密编码后约 30 KB，低于每条 metadata 的 40 KB 限额
_MAX_BLOCKS = 256
MAX_BYTES = 20 * 1024 * 1024
_LOCKS = [threading.Lock() for _ in range(64)]


class LibraryError(Exception):
    """可直接展示给用户的操作提示。"""


class Conflict(LibraryError):
    pass


def generate_code():
    value = base64.b32encode(secrets.token_bytes(20)).decode("ascii")
    return "YK-" + "-".join(value[i : i + 4] for i in range(0, len(value), 4))


def _credentials(code):
    code = re.sub(r"[\s-]", "", code).upper()
    if not re.fullmatch(r"YK[A-Z2-7]{32}", code):
        raise LibraryError("登录码格式有误，请粘贴完整的 YK 登录码。")
    # 输入是服务器生成的 160 位随机数，不能由用户设置为短口令。
    material = HKDF(
        algorithm=crypto_hashes.SHA256(), length=96, salt=None, info=b"research-library-v1"
    ).derive(base64.b32decode(code[2:]))
    return material[:32].hex(), material[32:]


@st.cache_resource
def _backend():
    from pinecone import Pinecone

    client = Pinecone(api_key=PINECONE_API_KEY)
    info = client.describe_index(PINECONE_INDEX_NAME)
    return client.Index(host=info.host), int(info.dimension)


def _fetch(ids):
    index, _ = _backend()
    result = {}
    for start in range(0, len(ids), 24):
        batch = ids[start : start + 24]
        vectors = index.fetch(ids=batch, namespace=_NAMESPACE).vectors
        for key in batch:
            if key in vectors:
                result[key] = vectors[key].metadata
    return result


def _write(entries):
    index, dimension = _backend()
    # 仅作记录存储，无相似度查询，保存笔记无需加载或下载模型。
    unit = [1.0] + [0.0] * (dimension - 1)
    for start in range(0, len(entries), 24):
        batch = entries[start : start + 24]
        response = index.upsert(
            namespace=_NAMESPACE,
            vectors=[{"id": key, "values": unit, "metadata": md} for key, md in batch],
        )
        if getattr(response, "upserted_count", len(batch)) != len(batch):
            raise LibraryError("云端未完整接收资料，请重试。")


def _head(workspace):
    return _fetch([workspace]).get(workspace)


def _visible(workspace, revision):
    for delay in (0, 0.2, 0.5, 1, 1.5):
        if delay:
            time.sleep(delay)
        if (_head(workspace) or {}).get("revision") == revision:
            return True
    return False


def _parts(data):
    """分开压缩记录和论文，写一条笔记不重传论文。"""
    size = 0
    parts = []
    counts = []
    for group in data:
        raw = json.dumps(group, ensure_ascii=False, separators=(",", ":")).encode()
        size += len(raw)
        if size > MAX_BYTES:
            raise LibraryError("文库超过 20 MiB 文本上限，请先下载备份，再精简资料。")
        packed = zlib.compress(raw, level=3)
        pieces = [packed[i : i + _BLOCK] for i in range(0, len(packed), _BLOCK)]
        counts.append(len(pieces))
        parts.extend(pieces)
    if len(parts) > _MAX_BLOCKS:
        raise LibraryError("压缩后超过单库容量，请先下载备份，再精简资料。")
    return counts, parts


def _digest(keys, piece):
    return hmac.digest(keys[32:], piece, "sha256").hex()


def _restore(workspace, keys_for_data, head):
    cipher = Fernet(base64.urlsafe_b64encode(keys_for_data[:32]))
    counts, hashes = json.loads(head["catalog"])
    if not (
        len(counts) == 2
        and all(type(n) is int and n > 0 for n in counts)
        and sum(counts) == len(hashes) <= _MAX_BLOCKS
        and all(re.fullmatch("[a-f0-9]{64}", h) for h in hashes)
    ):
        raise LibraryError("文库目录异常，已停止加载以保护原资料。")
    keys = [workspace + "-" + h for h in hashes]
    found = _fetch(list(dict.fromkeys(keys)))
    groups, offset, remaining = [], 0, MAX_BYTES
    for count in counts:
        packed = bytearray()
        for i in range(offset, offset + count):
            item = found.get(keys[i])
            if not item:
                raise LibraryError("资料还没同步完整，请稍后重新登录。原文库未被覆盖。")
            piece = cipher.decrypt(item["data"].encode("ascii"))
            if not hmac.compare_digest(_digest(keys_for_data, piece), hashes[i]):
                raise LibraryError("资料校验未通过，已停止加载。")
            packed.extend(piece)
        decoder = zlib.decompressobj()
        raw = decoder.decompress(packed, remaining + 1)
        if not decoder.eof or len(raw) > remaining:
            raise LibraryError("文库数据不完整，已停止加载。")
        groups.append(json.loads(raw))
        offset += count
        remaining -= len(raw)
    return groups


@dataclass
class Session:
    workspace: str
    revision: str
    catalog: str
    _keys: bytes = field(repr=False)

    def save(self, data):
        counts, parts = _parts(data)
        hashes = [_digest(self._keys, piece) for piece in parts]
        catalog = json.dumps([counts, hashes], separators=(",", ":"))
        if self.catalog == catalog:
            return
        # 单实例内串行提交。先写内容，再切换目录。旧窗口不能静默覆盖新版本。
        with _LOCKS[int(self.workspace[:2], 16) % len(_LOCKS)]:
            previous = _head(self.workspace)
            if previous and previous.get("catalog") == catalog:
                self.revision, self.catalog = previous["revision"], catalog
                return
            if not previous or previous.get("revision") != self.revision:
                raise Conflict("另一窗口已更新文库，请先下载本页资料，再重新登录。")
            before = set(json.loads(self.catalog)[1]) if self.catalog else set()
            cipher = Fernet(base64.urlsafe_b64encode(self._keys[:32]))
            entries = {
                self.workspace + "-" + h: {"data": cipher.encrypt(piece).decode("ascii")}
                for h, piece in zip(hashes, parts)
                if h not in before
            }
            if entries:
                _write(list(entries.items()))
            revision = secrets.token_hex(16)
            _write([(self.workspace, {"revision": revision, "catalog": catalog})])
            if not _visible(self.workspace, revision):
                raise LibraryError("尚未确认云端保存成功，请重试或下载备份。")
            self.revision, self.catalog = revision, catalog
            obsolete = [self.workspace + "-" + h for h in before.difference(hashes)]
            if obsolete:
                try:
                    _backend()[0].delete(ids=obsolete, namespace=_NAMESPACE)
                except Exception as exc:
                    logger.warning("library_cleanup_failed error=%s", type(exc).__name__)


def create_library(issued_code):
    """仅由服务器对当前页面新生成的码调用，不允许用登录表单的输入创建。"""
    wid, keys = _credentials(issued_code)
    revision = secrets.token_hex(16)
    if _head(wid):
        raise LibraryError("该文库已创建，请使用刚保存的登录码登录。")
    _write([(wid, {"revision": revision, "catalog": ""})])
    if not _visible(wid, revision):
        raise LibraryError("尚未确认创建成功，请保留登录码，稍后尝试登录。")
    return Session(wid, revision, "", keys)


def open_library(code):
    wid, keys = _credentials(code)
    head = _head(wid)
    if not head:
        raise LibraryError("未找到对应文库，请检查登录码。刚创建的文库可稍后重试。")
    data = _restore(wid, keys, head) if head["catalog"] else None
    return Session(wid, head["revision"], head["catalog"], keys), data
