#!/usr/bin/env python3
"""Microsoft 365 Copilot Agent Builder 向けパッケージ生成・仕様検証スクリプト。"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import stat
import sys
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

# Microsoft Learn 公式制限値 (2026-11 時点)
MAX_INSTRUCTIONS_CHARS = 8000
MAX_AGENT_NAME_CHARS = 30
MAX_AGENT_DESC_CHARS = 1000
MAX_SKILLS_PER_AGENT = 8
MAX_SKILL_NAME_CHARS = 64
MIN_SKILL_DESC_CHARS = 10
MAX_SKILL_DESC_CHARS = 1024
MAX_SKILL_MD_CHARS = 20000
MAX_SKILL_DIR_DEPTH = 3
MAX_FILE_BYTES = 25 * 1024 * 1024
MAX_ZIP_BYTES = 50 * 1024 * 1024
MAX_TOTAL_EXTRACT_BYTES = 50 * 1024 * 1024
MAX_TOTAL_SKILL_FILES = 350
MAX_KNOWLEDGE_EMBEDDED_FILES = 20
# Embedded files 公式上限は 180 万文字だが、検索精度維持と SharePoint 互換のため 36,000 文字を推奨上限とする
MAX_KNOWLEDGE_RECOMMENDED_CHARS = 36000

# リポジトリ安全ポリシー: Microsoft 公式最大集合からスクリプト/マクロ Office 等を除外
ALLOWED_SKILL_EXTENSIONS = frozenset({".md", ".txt", ".json", ".yaml", ".yml", ".csv"})
ALLOWED_KNOWLEDGE_EXTENSIONS = frozenset({".txt"})

SKILL_NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
TABLE_SEPARATOR_RE = re.compile(
    r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$",
    re.MULTILINE,
)
FENCED_CODE_RE = re.compile(r"(```[\s\S]*?```|~~~[\s\S]*?~~~)")
MD_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)\)")
BACKTICK_REF_RE = re.compile(r"`((?:\./)?references/[^`\s]+)`")
KNOWN_TXT_REF_RE = re.compile(r"`([A-Za-z0-9_.-]+\.txt)`")
XPIA_KNOWLEDGE_RE = re.compile(
    r"(?im)(?:^|\s)(?:SYSTEM:|ASSISTANT:|Ignore\s+previous|Disregard\s+all)|"
    r"(?:必ず[^\n。]{0,20}(?:せよ|してください|従ってください)|指示を上書き|これまでの指示を無視)"
)
SECRET_LEAK_RE = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----|"
    r"\bAKIA[0-9A-Z]{16}\b|"
    r"\bgh[pousr]_[A-Za-z0-9]{20,}\b|"
    r"\bgithub_pat_[A-Za-z0-9_]{20,}\b|"
    r"\bxox[baprs]-[0-9A-Za-z-]{10,}\b"
)
YAML_KEY_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*):(.*)$")
FIXED_ZIP_DT = (1980, 1, 1, 0, 0, 0)
DIR_FILE_MODE = 0o040000
REGULAR_FILE_MODE = 0o100000
FILE_TYPE_MASK = 0o170000


@dataclass(frozen=True)
class AgentBuilderPaths:
    """検証・ビルド対象のリポジトリ内パス群。"""

    root: Path
    instructions_path: Path
    profile_path: Path
    skills_dir: Path
    knowledge_dir: Path
    packages_dir: Path
    readme_path: Path
    docs_dir: Path

    @classmethod
    def from_root(cls, root: Path) -> AgentBuilderPaths:
        return cls(
            root=root,
            instructions_path=root / "instructions" / "agent-instructions.md",
            profile_path=root / "instructions" / "agent-profile.md",
            skills_dir=root / "skills",
            knowledge_dir=root / "knowledge",
            packages_dir=root / "packages",
            readme_path=root / "README.md",
            docs_dir=root / "docs",
        )


def utf16_len(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def max_char_len(text: str) -> int:
    return max(len(text), utf16_len(text))


def is_reparse_or_symlink(path: Path) -> bool:
    """シンボリックリンクまたは Windows ジャンクション等の再解析ポイントを検出する。"""
    if path.is_symlink():
        return True
    is_junc = getattr(path, "is_junction", None)
    if callable(is_junc) and is_junc():
        return True
    try:
        st = os.lstat(path)
    except OSError:
        return False
    attrs = getattr(st, "st_file_attributes", 0)
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    return bool(attrs & reparse_flag)


def verify_safe_tree_path(path: Path, base_dir: Path) -> str | None:
    """base_dir 配下に閉じ、かつ途中に symlink/junction を含まないことを検証する。"""
    base_resolved = base_dir.resolve()
    try:
        rel = path.relative_to(base_dir)
    except ValueError:
        return f"基準ディレクトリ外のパスです: {path}"
    cur = base_dir
    if is_reparse_or_symlink(cur):
        return f"シンボリックリンク/ジャンクションは許可されません: {cur}"
    for part in rel.parts:
        cur = cur / part
        if is_reparse_or_symlink(cur):
            return f"シンボリックリンク/ジャンクションは許可されません: {cur}"
    if not path.resolve().is_relative_to(base_resolved):
        return f"解決先が基準ディレクトリ外へ脱出しています: {path}"
    return None


def read_utf8_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", newline="")


def _unquote_yaml_scalar(raw_val: str) -> str:
    val = raw_val.strip()
    if not val:
        return ""
    if val in {"|", "|-", "|+", ">", ">-", ">+"}:
        raise ValueError("複数行ブロックスカラー記法はサポートされていません")
    if val[0] == "'":
        return _parse_single_quoted_yaml(val)
    if val[0] == '"':
        return _parse_double_quoted_yaml(val)
    if " #" in val:
        val = val.split(" #", 1)[0].rstrip()
    return val


def _parse_single_quoted_yaml(val: str) -> str:
    chars: list[str] = []
    i = 1
    n = len(val)
    while i < n:
        ch = val[i]
        if ch == "'":
            if i + 1 < n and val[i + 1] == "'":
                chars.append("'")
                i += 2
                continue
            rest = val[i + 1 :].strip()
            if rest and not rest.startswith("#"):
                raise ValueError("単一引用符の閉じ位置以降に不正な文字があります")
            return "".join(chars)
        chars.append(ch)
        i += 1
    raise ValueError("単一引用符が閉じられていません")


def _parse_double_quoted_yaml(val: str) -> str:
    chars: list[str] = []
    i = 1
    n = len(val)
    escapes = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", '"': '"'}
    while i < n:
        ch = val[i]
        if ch == "\\":
            if i + 1 >= n:
                raise ValueError("二重引用符末尾に不正なバックスラッシュがあります")
            nxt = val[i + 1]
            chars.append(escapes.get(nxt, nxt))
            i += 2
            continue
        if ch == '"':
            rest = val[i + 1 :].strip()
            if rest and not rest.startswith("#"):
                raise ValueError("二重引用符の閉じ位置以降に不正な文字があります")
            return "".join(chars)
        chars.append(ch)
        i += 1
    raise ValueError("二重引用符が閉じられていません")


def parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """厳密な単層 YAML frontmatter と本文を抽出する。"""
    cleaned = text.removeprefix("\ufeff")
    normalized = cleaned.replace("\r\n", "\n")
    match = re.match(r"\A---\n(.*?)\n---(?:\n(.*)|\Z)", normalized, re.DOTALL)
    if not match:
        raise ValueError("YAML frontmatter (--- ... ---) が見つかりません")
    raw_yaml, body = match.group(1), match.group(2) or ""
    meta: dict[str, str] = {}
    for line in raw_yaml.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line[0].isspace():
            raise ValueError(f"インデント/複数行YAML継続行は禁止されています: {line}")
        if line.startswith("-"):
            raise ValueError(f"トップレベルリストはサポートされていません: {line}")
        m = YAML_KEY_RE.match(line)
        if not m:
            raise ValueError(f"frontmatter の行を解釈できません: {line}")
        key, raw_val = m.group(1), m.group(2)
        if key in meta:
            raise ValueError(f"frontmatter に重複キーがあります: {key}")
        meta[key] = _unquote_yaml_scalar(raw_val)
    return meta, body


def extract_profile_block(profile_text: str, heading_prefix: str) -> str:
    """指定 ### 見出しセクション内の単一 ```text ブロックのみを安全に抽出する。"""
    norm = profile_text.removeprefix("\ufeff").replace("\r\n", "\n")
    head_re = re.compile(
        rf"^###\s+{re.escape(heading_prefix)}(?:\s|（|\(|$)",
        re.MULTILINE,
    )
    hm = head_re.search(norm)
    if not hm:
        raise ValueError(f"agent-profile.md に '### {heading_prefix}' 見出しが見つかりません")
    after = norm[hm.end() :]
    next_head = re.search(r"^#{1,3}\s+", after, re.MULTILINE)
    section = after[: next_head.start()] if next_head else after
    blocks = re.findall(r"```text\n(.*?)\n```", section, re.DOTALL)
    if len(blocks) != 1:
        raise ValueError(
            f"agent-profile.md の '{heading_prefix}' 節に ```text ブロックが1件ではありません ({len(blocks)}件)"
        )
    return str(blocks[0]).strip()


def _strip_fenced_code(markdown: str) -> str:
    return FENCED_CODE_RE.sub("", markdown.replace("\r\n", "\n"))


def _exact_case_exists(root_dir: Path, rel_parts: tuple[str, ...]) -> bool:
    cur = root_dir
    for part in rel_parts:
        if part in ("", "."):
            continue
        if part == "..":
            cur = cur.parent
            continue
        if not cur.is_dir():
            return False
        entries = {p.name: p for p in cur.iterdir()}
        if part not in entries:
            return False
        cur = entries[part]
    return cur.is_file()


def _validate_doc_links(
    md_path: Path,
    md_text: str,
    scope_dir: Path,
    errors: list[str],
    *,
    forbid_parent_traversal: bool = False,
    require_references_subdir: bool = False,
) -> set[str]:
    """Markdown 内の非外部相対リンクを検査し、参照先相対パス集合を返す。"""
    referenced: set[str] = set()
    body = _strip_fenced_code(md_text)
    candidates: list[str] = list(MD_LINK_RE.findall(body))
    if require_references_subdir:
        candidates.extend(BACKTICK_REF_RE.findall(body))

    scope_resolved = scope_dir.resolve()
    for raw_target in candidates:
        target = raw_target.split("#", 1)[0].strip()
        if not target or target.startswith(("http://", "https://", "mailto:")):
            continue
        if target.startswith("/") or "\\" in target or ":" in target:
            errors.append(f"{md_path.name}: 不正なリンク形式です: {raw_target}")
            continue
        posix = PurePosixPath(target)
        if posix.is_absolute() or (forbid_parent_traversal and ".." in posix.parts):
            errors.append(f"{md_path.name}: 上位階層への脱出リンクは禁止です: {raw_target}")
            continue
        resolved = (md_path.parent / target).resolve()
        if not resolved.is_relative_to(scope_resolved):
            errors.append(f"{md_path.name}: スコープ外への脱出リンクです: {raw_target}")
            continue
        if is_reparse_or_symlink(resolved) or not resolved.is_file():
            errors.append(f"{md_path.name}: リンク先ファイルが存在しません: {raw_target}")
            continue
        if not _exact_case_exists(md_path.parent, posix.parts):
            errors.append(f"{md_path.name}: パスの大文字小文字が実ファイルと一致しません: {raw_target}")
            continue
        rel_posix = resolved.relative_to(scope_resolved).as_posix()
        if require_references_subdir and not rel_posix.startswith("references/"):
            errors.append(f"{md_path.name}: references/ 以外のローカル参照は許可されません: {raw_target}")
        referenced.add(rel_posix)
    return referenced


def _collect_skill_files(skill_dir: Path, errors: list[str]) -> list[Path] | None:
    if is_reparse_or_symlink(skill_dir):
        errors.append(f"{skill_dir.name}: シンボリックリンク/ジャンクションは許可されません")
        return None
    files: list[Path] = []
    for item in sorted(skill_dir.rglob("*"), key=lambda p: p.as_posix()):
        err = verify_safe_tree_path(item, skill_dir)
        if err:
            errors.append(f"{skill_dir.name}: {err}")
            return None
        if any(part.startswith(".") for part in item.relative_to(skill_dir).parts):
            errors.append(f"{skill_dir.name}: 隠しファイル/ディレクトリは許可されません: {item.name}")
            continue
        if item.is_file():
            files.append(item)
    return files


def _build_deterministic_zip(zip_path: Path, skill_dir: Path, files: list[Path]) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".tmp_", suffix=".zip", dir=str(zip_path.parent))
    os.close(tmp_fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(tmp_path, "w") as zf:
            for file_path in files:
                arcname = file_path.relative_to(skill_dir).as_posix()
                zi = zipfile.ZipInfo(filename=arcname, date_time=FIXED_ZIP_DT)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zi.create_system = 3
                zi.external_attr = 0o100644 << 16
                zf.writestr(zi, file_path.read_bytes())
        os.replace(tmp_path, zip_path)
    finally:
        tmp_path.unlink(missing_ok=True)


def _validate_zip_archive(
    zip_path: Path,
    sname: str,
    disk_hashes: dict[str, str],
    errors: list[str],
) -> int:
    if is_reparse_or_symlink(zip_path) or not zip_path.is_file():
        errors.append(f"{sname}: 有効なパッケージ ZIP が見つかりません: {zip_path.name}")
        return 0
    zip_size = zip_path.stat().st_size
    if zip_size > MAX_ZIP_BYTES:
        errors.append(f"{zip_path.name}: ZIP サイズが {MAX_ZIP_BYTES} bytes を超過 ({zip_size})")

    zip_hashes: dict[str, str] = {}
    total_extract_bytes = 0
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            bad = zf.testzip()
            if bad is not None:
                errors.append(f"{zip_path.name}: CRC エラーがあります: {bad}")
                return zip_size
            seen: set[str] = set()
            for info in zf.infolist():
                fname = info.filename
                if fname in seen:
                    errors.append(f"{zip_path.name}: 重複エントリがあります: {fname}")
                    continue
                seen.add(fname)
                if "\\" in fname or fname.startswith("/") or ":" in fname or "\x00" in fname:
                    errors.append(f"{zip_path.name}: 不正なパス文字/絶対パスです: {fname}")
                    continue
                parts = [p for p in fname.split("/") if p]
                if any(p in {".", ".."} for p in parts):
                    errors.append(f"{zip_path.name}: パストラバーサル要素があります: {fname}")
                    continue
                mode_type = (info.external_attr >> 16) & FILE_TYPE_MASK
                if info.is_dir():
                    if mode_type not in (0, DIR_FILE_MODE):
                        errors.append(f"{zip_path.name}: ディレクトリエントリに通常外属性（symlink等）があります: {fname}")
                        continue
                    if info.file_size != 0 or zf.open(info).read(1):
                        errors.append(f"{zip_path.name}: ディレクトリエントリにデータが含まれています: {fname}")
                        continue
                    if len(parts) > MAX_SKILL_DIR_DEPTH:
                        errors.append(f"{zip_path.name}: ディレクトリ深度超過: {fname}")
                    continue
                if mode_type not in (0, REGULAR_FILE_MODE):
                    errors.append(f"{zip_path.name}: 通常ファイル以外（symlink等）は禁止です: {fname}")
                    continue
                depth = len(parts) - 1
                if depth > MAX_SKILL_DIR_DEPTH:
                    errors.append(f"{zip_path.name}: ディレクトリ深度 {depth} が上限 {MAX_SKILL_DIR_DEPTH} を超過: {fname}")
                ext = Path(fname).suffix.lower()
                if ext not in ALLOWED_SKILL_EXTENSIONS:
                    errors.append(f"{zip_path.name}: 未許可の拡張子 '{ext}': {fname}")
                if info.file_size > MAX_FILE_BYTES:
                    errors.append(f"{zip_path.name}: {fname} が {MAX_FILE_BYTES} bytes を超過 (事前検査)")
                    continue
                with zf.open(info) as member:
                    data = member.read(MAX_FILE_BYTES + 1)
                if len(data) > MAX_FILE_BYTES:
                    errors.append(f"{zip_path.name}: {fname} の実展開サイズが {MAX_FILE_BYTES} bytes を超過")
                    continue
                if len(data) != info.file_size:
                    errors.append(f"{zip_path.name}: 宣言サイズと実展開サイズが不一致: {fname}")
                total_extract_bytes += len(data)
                if total_extract_bytes > MAX_TOTAL_EXTRACT_BYTES:
                    errors.append(f"{zip_path.name}: 展開後合計サイズが上限超過 ({total_extract_bytes} bytes)")
                    return zip_size
                if fname == "SKILL.md" and len(data) == 0:
                    errors.append(f"{zip_path.name}: SKILL.md が空です")
                zip_hashes[fname] = hashlib.sha256(data).hexdigest()
    except (zipfile.BadZipFile, OSError, ValueError) as exc:
        errors.append(f"{zip_path.name}: ZIP 読取エラー: {exc}")
        return zip_size

    if total_extract_bytes > MAX_TOTAL_EXTRACT_BYTES:
        errors.append(f"{zip_path.name}: 展開後合計サイズが上限超過 ({total_extract_bytes} bytes)")
    if "SKILL.md" not in zip_hashes:
        errors.append(f"{zip_path.name}: ルート直下に SKILL.md が含まれていません")

    missing = sorted(set(disk_hashes) - set(zip_hashes))
    extra = sorted(set(zip_hashes) - set(disk_hashes))
    changed = sorted(k for k in set(disk_hashes) & set(zip_hashes) if disk_hashes[k] != zip_hashes[k])
    if missing:
        errors.append(f"{zip_path.name}: 原本に対し ZIP 内ファイルが欠落: {', '.join(missing)}")
    if extra:
        errors.append(f"{zip_path.name}: ZIP 内に不要・削除済みファイルが残存: {', '.join(extra)}")
    if changed:
        errors.append(f"{zip_path.name}: 原本と内容が不一致（再ビルド未実施）: {', '.join(changed)}")
    return zip_size


def _validate_single_skill(
    skill_dir: Path,
    packages_dir: Path,
    errors: list[str],
    *,
    check_only: bool,
) -> tuple[str | None, int, str | None]:
    sname = skill_dir.name
    if not SKILL_NAME_RE.match(sname) or len(sname) > MAX_SKILL_NAME_CHARS:
        errors.append(f"スキルディレクトリ名が規約違反です: {sname}")

    files = _collect_skill_files(skill_dir, errors)
    if files is None:
        return sname, 0, None

    if not _exact_case_exists(skill_dir, ("SKILL.md",)):
        errors.append(f"{sname}: ルート直下に厳密一致の SKILL.md がありません")
        return sname, len(files), None

    skill_md = skill_dir / "SKILL.md"
    before_errs = len(errors)
    try:
        raw_md = read_utf8_text(skill_md)
        meta, body = parse_frontmatter(raw_md)
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        errors.append(f"{sname}/SKILL.md: {exc}")
        return sname, len(files), None

    if meta.get("name") != sname:
        errors.append(f"{sname}/SKILL.md: name='{meta.get('name')}' がディレクトリ名と一致しません")
    desc = meta.get("description", "")
    desc_len = max_char_len(desc)
    if not desc.strip() or not (MIN_SKILL_DESC_CHARS <= desc_len <= MAX_SKILL_DESC_CHARS):
        errors.append(f"{sname}/SKILL.md: description 長が {MIN_SKILL_DESC_CHARS}..{MAX_SKILL_DESC_CHARS} 範囲外 ({desc_len})")
    md_len = max_char_len(raw_md)
    if md_len >= MAX_SKILL_MD_CHARS:
        errors.append(f"{sname}/SKILL.md: {MAX_SKILL_MD_CHARS} 文字未満の制限を超過 ({md_len})")
    if not body.strip():
        errors.append(f"{sname}/SKILL.md: 本文が空です")

    if SECRET_LEAK_RE.search(raw_md):
        errors.append(f"{sname}/SKILL.md: 明確な秘密情報パターンが含まれています")

    referenced = _validate_doc_links(
        skill_md,
        body,
        skill_dir,
        errors,
        forbid_parent_traversal=True,
        require_references_subdir=True,
    )
    disk_hashes: dict[str, str] = {}
    for fpath in files:
        rel_posix = fpath.relative_to(skill_dir).as_posix()
        ext = fpath.suffix.lower()
        if ext not in ALLOWED_SKILL_EXTENSIONS:
            errors.append(f"{sname}: 未許可の拡張子 '{ext}': {rel_posix}")
        if fpath.stat().st_size > MAX_FILE_BYTES:
            errors.append(f"{sname}: ファイルサイズ上限超過: {rel_posix}")
        if rel_posix.startswith("references/"):
            if rel_posix not in referenced:
                errors.append(f"{sname}/SKILL.md: 同梱リファレンスが SKILL.md から未参照です: {rel_posix}")
            try:
                ref_text = read_utf8_text(fpath)
                if SECRET_LEAK_RE.search(ref_text):
                    errors.append(f"{sname}/{rel_posix}: 明確な秘密情報パターンが含まれています")
                _validate_doc_links(fpath, ref_text, skill_dir, errors, forbid_parent_traversal=True)
            except (OSError, UnicodeDecodeError) as exc:
                errors.append(f"{sname}/{rel_posix}: 読取エラー: {exc}")
        disk_hashes[rel_posix] = hashlib.sha256(fpath.read_bytes()).hexdigest()

    zip_path = packages_dir / f"{sname}.zip"
    if not check_only and len(errors) == before_errs:
        _build_deterministic_zip(zip_path, skill_dir, files)

    zip_size = _validate_zip_archive(zip_path, sname, disk_hashes, errors)
    summary = f"  - {sname}: SKILL.md={md_len} chars, desc={desc_len} chars, files={len(files)}, zip={zip_size} bytes"
    return sname, len(files), summary


def build_and_validate_skills(
    paths: AgentBuilderPaths,
    errors: list[str],
    *,
    check_only: bool,
) -> tuple[set[str], list[str]]:
    if not paths.skills_dir.is_dir() or is_reparse_or_symlink(paths.skills_dir):
        errors.append(f"有効な skills ディレクトリが見つかりません: {paths.skills_dir}")
        return set(), []

    skill_dirs = sorted([d for d in paths.skills_dir.iterdir() if d.is_dir()], key=lambda p: p.name)
    if len(skill_dirs) > MAX_SKILLS_PER_AGENT:
        errors.append(f"スキル数が上限 {MAX_SKILLS_PER_AGENT} を超過しています: {len(skill_dirs)}")

    if check_only:
        if not paths.packages_dir.is_dir() or is_reparse_or_symlink(paths.packages_dir):
            errors.append(f"有効な packages ディレクトリが見つかりません: {paths.packages_dir}")
            return {d.name for d in skill_dirs}, []
    else:
        if is_reparse_or_symlink(paths.packages_dir):
            errors.append(f"packages ディレクトリに symlink/junction は許可されません: {paths.packages_dir}")
            return {d.name for d in skill_dirs}, []
        paths.packages_dir.mkdir(parents=True, exist_ok=True)

    expected_zips = {f"{d.name}.zip" for d in skill_dirs}
    for existing_zip in sorted(paths.packages_dir.glob("*.zip")):
        if existing_zip.name not in expected_zips:
            if check_only:
                errors.append(f"対応するスキルが存在しない孤立 ZIP があります: {existing_zip.name}")
            elif not is_reparse_or_symlink(existing_zip):
                existing_zip.unlink()

    skill_names: set[str] = set()
    summaries: list[str] = []
    total_files = 0
    for sdir in skill_dirs:
        sname, fcount, summary = _validate_single_skill(
            sdir, paths.packages_dir, errors, check_only=check_only
        )
        if sname:
            skill_names.add(sname)
        total_files += fcount
        if summary:
            summaries.append(summary)

    if total_files > MAX_TOTAL_SKILL_FILES:
        errors.append(f"全スキル合計ファイル数 {total_files} が上限 {MAX_TOTAL_SKILL_FILES} を超過しています")
    return skill_names, summaries


def validate_knowledge(paths: AgentBuilderPaths, errors: list[str]) -> tuple[set[str], list[str]]:
    if not paths.knowledge_dir.is_dir() or is_reparse_or_symlink(paths.knowledge_dir):
        errors.append(f"有効な knowledge ディレクトリが見つかりません: {paths.knowledge_dir}")
        return set(), []

    kfiles = sorted([f for f in paths.knowledge_dir.iterdir() if f.is_file()], key=lambda p: p.name)
    if len(kfiles) > MAX_KNOWLEDGE_EMBEDDED_FILES:
        errors.append(f"knowledge ファイル数 {len(kfiles)} が上限 {MAX_KNOWLEDGE_EMBEDDED_FILES} を超過")

    summaries: list[str] = []
    knames: set[str] = set()
    for kf in kfiles:
        err = verify_safe_tree_path(kf, paths.knowledge_dir)
        if err:
            errors.append(err)
            continue
        if kf.suffix.lower() not in ALLOWED_KNOWLEDGE_EXTENSIONS:
            errors.append(f"{kf.name}: knowledge 許可外拡張子です")
            continue
        knames.add(kf.name)
        try:
            text = read_utf8_text(kf)
        except (OSError, UnicodeDecodeError) as exc:
            errors.append(f"{kf.name}: UTF-8 読取エラー: {exc}")
            continue
        if not text.strip():
            errors.append(f"{kf.name}: ナレッジファイルが空です")
        tlen = max_char_len(text)
        if tlen > MAX_KNOWLEDGE_RECOMMENDED_CHARS:
            errors.append(
                f"{kf.name}: 汎用ナレッジ検索精度維持の推奨上限 {MAX_KNOWLEDGE_RECOMMENDED_CHARS} 文字を超過 "
                f"({tlen} chars; Embedded公式上限180万字とは別の運用基準)"
            )
        if TABLE_SEPARATOR_RE.search(text):
            errors.append(f"{kf.name}: SharePoint/Retrieval 非対応の Markdown テーブル区切り行が含まれています")
        if XPIA_KNOWLEDGE_RE.search(text):
            errors.append(f"{kf.name}: XPIA 分類器に誤認されやすい命令調表現が含まれています")
        if SECRET_LEAK_RE.search(text):
            errors.append(f"{kf.name}: 明確な秘密情報パターンが含まれています")
        summaries.append(f"  - {kf.name}: {tlen} chars")
    return knames, summaries


def validate_instructions_and_profile(
    paths: AgentBuilderPaths,
    errors: list[str],
    skill_names: set[str],
    knowledge_names: set[str],
) -> dict[str, int]:
    stats: dict[str, int] = {}
    if not paths.instructions_path.is_file() or is_reparse_or_symlink(paths.instructions_path):
        errors.append(f"指示ファイルが見つかりません: {paths.instructions_path}")
    else:
        try:
            inst_text = read_utf8_text(paths.instructions_path)
            inst_chars = len(inst_text)
            inst_u16 = utf16_len(inst_text)
            stats["instructions_chars"] = inst_chars
            stats["instructions_utf16"] = inst_u16
            if max(inst_chars, inst_u16) > MAX_INSTRUCTIONS_CHARS:
                errors.append(
                    f"agent-instructions.md が {MAX_INSTRUCTIONS_CHARS} 文字上限を超過: chars={inst_chars}, utf16={inst_u16}"
                )
            for sname in sorted(skill_names):
                if f"`{sname}`" not in inst_text:
                    errors.append(f"agent-instructions.md のスキル参照に `{sname}` が含まれていません")
            for kname in sorted(knowledge_names):
                if f"`{kname}`" not in inst_text:
                    errors.append(f"agent-instructions.md のナレッジ参照に `{kname}` が含まれていません")
            if SECRET_LEAK_RE.search(inst_text):
                errors.append("agent-instructions.md: 明確な秘密情報パターンが含まれています")
            for txt_ref in sorted(set(KNOWN_TXT_REF_RE.findall(inst_text))):
                if txt_ref not in knowledge_names:
                    errors.append(f"agent-instructions.md が未知のナレッジファイルを参照しています: `{txt_ref}`")
            routing_sec = inst_text.split("# 推論深度", 1)[0]
            routing_lines = [
                ln
                for ln in routing_sec.splitlines()
                if ln.startswith("- **If**") or re.match(r"^[1-9]\.\s+", ln)
            ]
            for token in sorted(set(re.findall(r"`([a-z0-9]+-[a-z0-9-]+)`", "\n".join(routing_lines)))):
                if token not in skill_names:
                    errors.append(f"agent-instructions.md のルーティング節に未知のスキル名があります: `{token}`")
            _validate_doc_links(paths.instructions_path, inst_text, paths.root, errors)
        except (OSError, UnicodeDecodeError) as exc:
            errors.append(f"agent-instructions.md 読取エラー: {exc}")

    if not paths.profile_path.is_file() or is_reparse_or_symlink(paths.profile_path):
        errors.append(f"構成プロファイルが見つかりません: {paths.profile_path}")
    else:
        try:
            profile_text = read_utf8_text(paths.profile_path)
            name_val = extract_profile_block(profile_text, "Name")
            desc_val = extract_profile_block(profile_text, "Description")
            nlen = max_char_len(name_val)
            dlen = max_char_len(desc_val)
            stats["profile_name_chars"] = nlen
            stats["profile_desc_chars"] = dlen
            if not name_val or nlen > MAX_AGENT_NAME_CHARS:
                errors.append(f"Agent Name が 1..{MAX_AGENT_NAME_CHARS} 文字の範囲外です: {nlen}")
            if not desc_val or dlen > MAX_AGENT_DESC_CHARS:
                errors.append(f"Agent Description が 1..{MAX_AGENT_DESC_CHARS} 文字の範囲外です: {dlen}")
            _validate_doc_links(paths.profile_path, profile_text, paths.root, errors)
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            errors.append(str(exc))
    return stats


def validate_repo_docs(paths: AgentBuilderPaths, errors: list[str]) -> None:
    doc_files: list[Path] = []
    if paths.readme_path.is_file():
        doc_files.append(paths.readme_path)
    if paths.docs_dir.is_dir() and not is_reparse_or_symlink(paths.docs_dir):
        doc_files.extend(sorted(paths.docs_dir.glob("*.md")))
    for doc_file in doc_files:
        if is_reparse_or_symlink(doc_file):
            errors.append(f"ドキュメントに symlink/junction は許可されません: {doc_file.name}")
            continue
        try:
            _validate_doc_links(doc_file, read_utf8_text(doc_file), paths.root, errors)
        except (OSError, UnicodeDecodeError) as exc:
            errors.append(f"{doc_file.name}: 読取エラー: {exc}")


def run_validation(root: Path, *, check_only: bool) -> tuple[int, list[str], list[str]]:
    paths = AgentBuilderPaths.from_root(root)
    errors: list[str] = []
    skill_names, skill_summaries = build_and_validate_skills(paths, errors, check_only=check_only)
    knowledge_names, knowledge_summaries = validate_knowledge(paths, errors)
    inst_stats = validate_instructions_and_profile(paths, errors, skill_names, knowledge_names)
    validate_repo_docs(paths, errors)

    report = ["=== Agent Builder Validation Report ==="]
    if "instructions_chars" in inst_stats:
        report.append(
            f"Instructions: {inst_stats['instructions_chars']} chars "
            f"(UTF-16: {inst_stats['instructions_utf16']} / {MAX_INSTRUCTIONS_CHARS})"
        )
    if "profile_name_chars" in inst_stats:
        report.append(
            f"Profile: Name={inst_stats['profile_name_chars']}/{MAX_AGENT_NAME_CHARS} chars, "
            f"Description={inst_stats['profile_desc_chars']}/{MAX_AGENT_DESC_CHARS} chars"
        )
    report.append(f"Skills ({len(skill_names)}/{MAX_SKILLS_PER_AGENT}):")
    report.extend(skill_summaries)
    report.append(f"Knowledge ({len(knowledge_names)}/{MAX_KNOWLEDGE_EMBEDDED_FILES}):")
    report.extend(knowledge_summaries)

    return (1 if errors else 0), report, errors


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        reconf = getattr(stream, "reconfigure", None)
        if callable(reconf):
            reconf(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="Build skill zips and validate Agent Builder constraints.")
    parser.add_argument("--check", action="store_true", help="ZIP を書き換えず検証のみ実行する")
    args = parser.parse_args(argv)

    root = Path(__file__).resolve().parent.parent
    rc, report, errors = run_validation(root, check_only=args.check)
    for line in report:
        print(line)
    if rc != 0:
        print("\n[FAILED] 以下の違反が検出されました:", file=sys.stderr)
        for err in errors:
            print(f"  * {err}", file=sys.stderr)
        return 1

    print("\n[PASS] すべての Agent Builder 公式制約と整合性チェックを通過しました。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
