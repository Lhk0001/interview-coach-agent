"""上传文档（简历 / 岗位 JD）：格式 / 大小校验、源文件留存与文本提取（PDF / DOCX / TXT / Markdown）。

- 简历与 JD 共用 ``resumes`` / ``resume_versions`` 两张表，用 ``kind`` 区分（``resume`` / ``jd``）；
- 源文件按 ``RESUME_DIR/<user_id>/<resume_id>/v<版本>-<sha前缀>.<扩展名>`` 原样留存，可随时下载；
- 提取文本仅用于面试出题 / 结合岗位要求（写入版本记录，不写日志正文）；
- 旧版 ``.doc`` 不支持（需转存为 ``.docx``）；扫描件 / 图片型 PDF 提取不到文字时给出明确提示。
"""
from __future__ import annotations

import io
import os
import re
import shutil
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import List, Optional, Tuple

from . import config

ALLOWED_EXTENSIONS = ("pdf", "docx", "txt", "md")
KINDS = ("resume", "jd")
EXTENSION_MIME = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "txt": "text/plain; charset=utf-8",
    "md": "text/markdown; charset=utf-8",
}
MAX_TEXT_CHARS = 20000
_DOCX_MAX_XML_BYTES = 12 * 1024 * 1024
_USER_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_RESUME_ID_PATTERN = re.compile(r"^[A-Za-z0-9]{1,32}$")
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class ResumeError(ValueError):
    """上传文档校验 / 解析 / 存储失败；消息可直接展示给用户。"""


def validate_kind(kind: str) -> str:
    """校验资料类型（``resume`` 简历 / ``jd`` 岗位描述），非法值抛 ResumeError。"""
    value = (kind or "resume").strip().lower()
    if value not in KINDS:
        raise ResumeError("不支持的资料类型，仅支持 resume（简历）或 jd（岗位 JD）")
    return value


def kind_label(kind: str) -> str:
    """资料类型的中文称呼（用于提示与日志）。"""
    return "JD" if kind == "jd" else "简历"


# ------------------------------ 文件名与格式 ------------------------------


def normalize_filename(filename: str) -> str:
    """清洗上传文件名：去掉路径与控制字符、限制长度；仅用于展示与保存元数据。"""
    raw = (filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    raw = _CONTROL_CHARS.sub("", raw).strip().strip(".")
    raw = re.sub(r'\s+', ' ', raw)
    if len(raw) > 150:
        stem, dot, ext = raw.rpartition(".")
        if dot and 0 < len(ext) <= 8:
            raw = f"{stem[: 150 - len(ext) - 1]}.{ext}"
        else:
            raw = raw[:150]
    return raw or "resume"


def resolve_ext(filename: str) -> str:
    """校验扩展名，返回小写扩展名；不在白名单时抛 ResumeError。"""
    name = normalize_filename(filename)
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext == "doc":
        raise ResumeError("暂不支持旧版 .doc 文件，请在 Word / WPS 中另存为 .docx 后再上传")
    if ext not in ALLOWED_EXTENSIONS:
        raise ResumeError("仅支持 PDF、Word（.docx）、TXT、Markdown 文件")
    return ext


def mime_for(ext: str) -> str:
    return EXTENSION_MIME.get(ext, "application/octet-stream")


# ------------------------------ 文本提取 ------------------------------


def normalize_text(text: str) -> str:
    """统一换行、去控制字符与行尾空白、压缩连续空行。"""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL_CHARS.sub("", text)
    lines = [line.rstrip() for line in text.split("\n")]
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _extract_pdf(data: bytes) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - 依赖缺失时的兜底
        raise ResumeError("服务器缺少 PDF 解析组件，暂时无法读取 PDF 文件") from exc
    try:
        reader = PdfReader(io.BytesIO(data))
        if getattr(reader, "is_encrypted", False):
            try:
                decrypted = reader.decrypt("")
            except Exception:
                decrypted = 0
            if not decrypted:
                raise ResumeError("PDF 已加密，请先解除密码保护后再上传")
        pages = [page.extract_text() or "" for page in reader.pages]
        return "\n\n".join(pages)
    except ResumeError:
        raise
    except Exception as exc:
        raise ResumeError("PDF 解析失败，请确认文件未损坏且为标准 PDF") from exc


def _docx_paragraph_text(node: ET.Element) -> str:
    parts: List[str] = []
    for child in node.iter():
        tag = child.tag
        if tag == f"{_W}t":
            parts.append(child.text or "")
        elif tag == f"{_W}tab":
            parts.append("\t")
        elif tag in (f"{_W}br", f"{_W}cr"):
            parts.append("\n")
    return "".join(parts)


def _docx_block_text(block: ET.Element) -> List[str]:
    """提取 body 下的段落 / 表格 / 内容控件文本；表格按行以 `` | `` 拼接单元格。"""
    lines: List[str] = []
    for child in block:
        if child.tag == f"{_W}p":
            lines.append(_docx_paragraph_text(child))
        elif child.tag == f"{_W}tbl":
            for row in child.findall(f"{_W}tr"):
                cells = []
                for cell in row.findall(f"{_W}tc"):
                    cell_text = " ".join(
                        part for part in (_docx_paragraph_text(p).strip() for p in cell.findall(f"{_W}p"))
                        if part
                    )
                    cells.append(cell_text)
                lines.append(" | ".join(cells))
        elif child.tag == f"{_W}sdt":
            content = child.find(f"{_W}sdtContent")
            if content is not None:
                lines.extend(_docx_block_text(content))
    return lines


def _extract_docx(data: bytes) -> str:
    """用标准库解析 .docx（zip + document.xml），不依赖 python-docx。"""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            try:
                info = archive.getinfo("word/document.xml")
            except KeyError as exc:
                raise ResumeError("Word 文件结构不完整（缺少正文），请确认是有效的 .docx 文件") from exc
            if info.file_size > _DOCX_MAX_XML_BYTES:
                raise ResumeError("Word 文件内容过大，无法解析，请精简后再上传")
            xml_bytes = archive.read(info)
    except ResumeError:
        raise
    except Exception as exc:
        raise ResumeError("Word 文件解析失败，请确认是有效的 .docx 文件") from exc
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise ResumeError("Word 文件解析失败，请确认是有效的 .docx 文件") from exc
    body = root.find(f"{_W}body")
    if body is None:
        return ""
    return "\n".join(_docx_block_text(body))


def _extract_plain(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ResumeError("文本文件编码无法识别，请另存为 UTF-8 后上传")


def extract_text(filename: str, data: bytes) -> Tuple[str, str, bool]:
    """从上传文件中提取简历文本。

    返回 ``(清洗后的文本, 扩展名, 是否因超长截断)``；校验 / 解析失败抛 ``ResumeError``。
    """
    ext = resolve_ext(filename)
    if not data:
        raise ResumeError("文件内容为空，请重新选择文件")
    if ext == "pdf":
        raw = _extract_pdf(data)
    elif ext == "docx":
        raw = _extract_docx(data)
    else:
        raw = _extract_plain(data)
    text = normalize_text(raw)
    if not text:
        if ext == "pdf":
            raise ResumeError(
                "未从 PDF 中提取到文字，可能是扫描件或图片型 PDF；请上传文字版文件或直接粘贴文本"
            )
        raise ResumeError("未从文件中提取到有效文字，请检查文件内容")
    truncated = len(text) > MAX_TEXT_CHARS
    if truncated:
        text = text[:MAX_TEXT_CHARS].rstrip()
    return text, ext, truncated


# ------------------------------ 源文件存储 ------------------------------


def resume_root() -> Path:
    """上传文档存储根目录；未配置 ``RESUME_DIR`` 时抛 ResumeError。"""
    raw = config.resume_dir()
    if not raw:
        raise ResumeError("服务器未配置文件存储目录（RESUME_DIR），暂时无法保存上传文件")
    return Path(raw)


def build_stored_path(user_id: str, resume_id: str, version: int, ext: str, sha256: str) -> str:
    """生成源文件相对路径（仅由受控字段拼接，不含用户文件名）。"""
    return f"{user_id}/{resume_id}/v{int(version)}-{sha256[:12]}.{ext}"


def _resolve_stored(rel_path: str) -> Optional[Path]:
    """把相对路径解析到存储根目录内；越界或非法路径返回 None。"""
    raw = config.resume_dir()
    if not raw or not rel_path:
        return None
    root = Path(raw).resolve()
    target = (root / rel_path).resolve()
    try:
        target.relative_to(root)
    except ValueError:
        return None
    return target


def write_original(rel_path: str, data: bytes) -> Path:
    """原子写入源文件（同目录临时文件 + 替换，权限 0600）；失败抛 ResumeError。"""
    target = _resolve_stored(rel_path)
    if target is None:
        raise ResumeError("文件存储路径非法或未配置 RESUME_DIR")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".upload.", suffix=".tmp", dir=str(target.parent))
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
            os.replace(tmp_name, target)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
        try:
            os.chmod(target, 0o600)
        except OSError:
            pass
        return target
    except OSError as exc:
        raise ResumeError(f"文件保存失败：{exc.strerror or exc}") from exc


def original_file(rel_path: str) -> Optional[Path]:
    """返回磁盘上存在的源文件路径；不存在或越界返回 None。"""
    target = _resolve_stored(rel_path)
    if target is None or not target.is_file():
        return None
    return target


def read_original(rel_path: str) -> Optional[bytes]:
    target = original_file(rel_path)
    if target is None:
        return None
    try:
        return target.read_bytes()
    except OSError:
        return None


def remove_stored_file(rel_path: str) -> None:
    """删除单个源文件（写库失败 / 版本冲突时清理孤儿文件）。"""
    target = _resolve_stored(rel_path)
    if target is None:
        return
    try:
        target.unlink(missing_ok=True)
    except OSError:
        pass


def remove_resume_files(user_id: str, resume_id: str) -> None:
    """删除一份上传文档（简历 / JD）的全部版本源文件（删除整个目录）。"""
    if not _USER_ID_PATTERN.match(user_id or "") or not _RESUME_ID_PATTERN.match(resume_id or ""):
        return
    raw = config.resume_dir()
    if not raw:
        return
    shutil.rmtree(Path(raw) / user_id / resume_id, ignore_errors=True)


def remove_user_files(user_id: str) -> None:
    """删除某用户的全部上传文档源文件（注销账号时调用）。"""
    if not _USER_ID_PATTERN.match(user_id or ""):
        return
    raw = config.resume_dir()
    if not raw:
        return
    shutil.rmtree(Path(raw) / user_id, ignore_errors=True)


def stored_files_exist(rel_path: str) -> bool:
    return original_file(rel_path) is not None
