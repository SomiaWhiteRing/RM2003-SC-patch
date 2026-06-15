from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
import xml.etree.ElementTree as ET

import pefile
from opencc import OpenCC


PE_NAMES = {
    "rpg2003.exe",
    "rpg_rt.exe.dat",
    "setup.exe.dat",
    "rpg_rt.exe",
}

# Do not binary-scan the Ultimate plugin DLLs. Their data sections contain
# pointer tables whose byte patterns can look like valid Big5 text; mutating
# those pointers makes RPG Maker fail during DLL initialization.
UNCHANGED_BINARY_NAMES = {
    "ultimate_eb.dll",
    "ultimate_rt_eb.dll.dat",
    "ultimate_rt_eb.dll",
}

LCF_SUFFIX_BY_NAME = {
    "rpg_rt.ldb.dat": ".ldb",
    "rpg_rt.ldb": ".ldb",
    "rpg_rt.lmt": ".lmt",
    "map0001.lmu": ".lmu",
    "map0002.lmu": ".lmu",
    "map0003.lmu": ".lmu",
}

DATA_NAMES = {
    "rpg_rt.ini",
}

INNO_BIG5_CHARSET = b"\x13CHINESEBIG5_CHARSET"
INNO_GB2312_CHARSET = b"\x0eGB2312_CHARSET\x00\x00\x00\x00\x00"


class Localizer:
    def __init__(self, glossary_path: Path | None = None) -> None:
        self.cc = OpenCC("t2s")
        self.terms: list[tuple[str, str]] = []
        if glossary_path is not None:
            raw_terms = json.loads(glossary_path.read_text(encoding="utf-8"))
            indexed_terms: list[tuple[int, str, str]] = []
            for index, item in enumerate(raw_terms):
                source = item["from"]
                target = item["to"]
                if len(source) != len(target):
                    raise ValueError(f"glossary term changes character length: {source!r} -> {target!r}")
                if len(source.encode("gbk")) != len(target.encode("gbk")):
                    raise ValueError(f"glossary term changes GBK byte length: {source!r} -> {target!r}")
                indexed_terms.append((index, source, target))
            indexed_terms.sort(key=lambda item: (-len(item[1]), item[0]))
            self.terms = [(source, target) for _index, source, target in indexed_terms]

    def convert(self, text: str) -> tuple[str, Counter[str]]:
        out = self.cc.convert(text)
        out = out.replace("\u2027", "\u00b7").replace("\ue43f", "\uff1f")
        counts: Counter[str] = Counter()
        for source, target in self.terms:
            hits = out.count(source)
            if hits:
                out = out.replace(source, target)
                counts[f"{source}->{target}"] += hits
        return out, counts


def add_glossary_stats(stats: dict[str, object], counts: Counter[str]) -> None:
    if not counts:
        return
    stats["glossary_replacements_total"] = sum(counts.values())
    stats["glossary_terms"] = dict(sorted(counts.items()))


def has_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)


class Report:
    def __init__(self) -> None:
        self.files: list[dict[str, object]] = []

    def add(self, path: Path, before: bytes, after: bytes, stats: dict[str, object]) -> None:
        self.files.append(
            {
                "path": str(path).replace("\\", "/"),
                "size": len(after),
                "sha256_before": hashlib.sha256(before).hexdigest(),
                "sha256_after": hashlib.sha256(after).hexdigest(),
                **stats,
            }
        )


def t2s_bytes_cp950_to_gbk(blob: bytes, localizer: Localizer) -> tuple[bytes, int, int, Counter[str]]:
    """Convert valid CP950 printable text runs to GBK, preserving byte length.

    RPG Maker database/map files are binary. Most localized strings are length-
    prefixed, but the format is broad enough that a full parser would be more
    code than value here. This scanner only accepts runs made of ASCII controls
    used in text plus valid CP950 CJK/fullwidth bytes, then applies the change
    only when the resulting GBK byte count is exactly the same.
    """

    out = bytearray(blob)
    converted = 0
    skipped = 0
    glossary_counts: Counter[str] = Counter()
    i = 0
    while i < len(blob):
        j = i
        raw = bytearray()
        has_cjk = False
        while j < len(blob):
            c = blob[j]
            if c in (9, 10, 13) or 0x20 <= c <= 0x7E:
                raw.append(c)
                j += 1
                continue
            if 0x81 <= c <= 0xFE and j + 1 < len(blob):
                pair = blob[j : j + 2]
                try:
                    ch = pair.decode("cp950")
                except UnicodeDecodeError:
                    break
                if (
                    "\u4e00" <= ch <= "\u9fff"
                    or "\u3000" <= ch <= "\u303f"
                    or "\uff00" <= ch <= "\uffef"
                ):
                    has_cjk = has_cjk or ("\u4e00" <= ch <= "\u9fff")
                    raw.extend(pair)
                    j += 2
                    continue
            break

        if has_cjk and raw:
            try:
                src = bytes(raw).decode("cp950")
                dst_text, counts = localizer.convert(src)
                dst = dst_text.encode("gbk")
            except UnicodeError:
                skipped += 1
            else:
                if len(dst) == len(raw):
                    out[i:j] = dst
                    converted += 1
                    glossary_counts.update(counts)
                else:
                    skipped += 1
            i = max(j, i + 1)
        else:
            i = max(j, i + 1)

    return bytes(out), converted, skipped, glossary_counts


def convert_len_prefixed_records(blob: bytes, localizer: Localizer) -> tuple[bytearray, int, int, Counter[str]]:
    """Convert Delphi resource string records: FF FF FF FF + length + bytes."""

    out = bytearray(blob)
    converted = 0
    skipped = 0
    glossary_counts: Counter[str] = Counter()
    i = 0
    while True:
        i = blob.find(b"\xff\xff\xff\xff", i)
        if i < 0:
            break
        if i + 8 > len(blob):
            break
        length = int.from_bytes(blob[i + 4 : i + 8], "little")
        start = i + 8
        end = start + length
        if 0 < length <= 2048 and end <= len(blob):
            raw = blob[start:end]
            nul_count = len(raw) - len(raw.rstrip(b"\x00"))
            payload = raw[: len(raw) - nul_count] if nul_count else raw
            try:
                src = payload.decode("cp950")
            except UnicodeDecodeError:
                pass
            else:
                if any("\u4e00" <= ch <= "\u9fff" for ch in src):
                    try:
                        dst_text, counts = localizer.convert(src)
                        dst = dst_text.encode("gbk") + (b"\x00" * nul_count)
                    except UnicodeError:
                        skipped += 1
                    else:
                        if len(dst) == len(raw):
                            out[start:end] = dst
                            converted += 1
                            glossary_counts.update(counts)
                        else:
                            skipped += 1
        i += 4
    return out, converted, skipped, glossary_counts


def convert_utf16le_strings(blob: bytes, localizer: Localizer) -> tuple[bytearray, int, int, Counter[str]]:
    """Convert UTF-16LE CJK sequences in-place when byte length is unchanged."""

    out = bytearray(blob)
    converted = 0
    skipped = 0
    glossary_counts: Counter[str] = Counter()
    i = 0
    while i + 4 <= len(blob):
        j = i
        units: list[int] = []
        has_cjk = False
        while j + 1 < len(blob):
            code = int.from_bytes(blob[j : j + 2], "little")
            if code == 0:
                break
            ch = chr(code)
            if (
                0x20 <= code <= 0x7E
                or "\u4e00" <= ch <= "\u9fff"
                or "\u3000" <= ch <= "\u303f"
                or "\uff00" <= ch <= "\uffef"
            ):
                units.append(code)
                has_cjk = has_cjk or ("\u4e00" <= ch <= "\u9fff")
                j += 2
                continue
            break
        if has_cjk and len(units) >= 1:
            src = "".join(chr(x) for x in units)
            dst, counts = localizer.convert(src)
            before = src.encode("utf-16le")
            after = dst.encode("utf-16le")
            if len(after) == len(before):
                out[i:j] = after
                converted += 1
                glossary_counts.update(counts)
            else:
                skipped += 1
            i = max(j, i + 2)
        else:
            i += 2
    return out, converted, skipped, glossary_counts


def convert_dfm_utf16_strings(blob: bytes, localizer: Localizer) -> tuple[bytearray, int, int, Counter[str]]:
    """Convert Delphi binary DFM UTF-16 strings.

    Binary DFM uses value type 0x12 for Unicode strings:
    0x12 + little-endian character count + UTF-16LE payload.
    """

    out = bytearray(blob)
    converted = 0
    skipped = 0
    glossary_counts: Counter[str] = Counter()
    i = 0
    while i + 5 <= len(blob):
        if blob[i] != 0x12:
            i += 1
            continue
        count = int.from_bytes(blob[i + 1 : i + 5], "little")
        start = i + 5
        end = start + (count * 2)
        if count <= 0 or count > 4096 or end > len(blob):
            i += 1
            continue
        raw = blob[start:end]
        try:
            src = raw.decode("utf-16le")
        except UnicodeDecodeError:
            i += 1
            continue
        if not any("\u4e00" <= ch <= "\u9fff" for ch in src):
            i = end
            continue
        dst, counts = localizer.convert(src)
        if len(dst) == len(src):
            out[start:end] = dst.encode("utf-16le")
            converted += 1
            glossary_counts.update(counts)
        else:
            skipped += 1
        i = end
    return out, converted, skipped, glossary_counts


def convert_dfm_resource(blob: bytes, localizer: Localizer) -> tuple[bytes, dict[str, int], Counter[str]]:
    out, utf16, utf16_skipped, glossary_counts = convert_dfm_utf16_strings(blob, localizer)

    # Binary DFM enum values are length-prefixed. Shorten the enum text and pad
    # the end of this resource blob so later resource offsets do not move.
    before_len = len(out)
    charset_hits = out.count(b"\x07\x13CHINESEBIG5_CHARSET")
    out = out.replace(b"\x07\x13CHINESEBIG5_CHARSET", b"\x07\x0eGB2312_CHARSET")
    if len(out) < before_len:
        out.extend(b"\x00" * (before_len - len(out)))

    return bytes(out), {
        "dfm_utf16_converted": utf16,
        "dfm_utf16_skipped": utf16_skipped,
        "dfm_charset_rewrites": charset_hits,
    }, glossary_counts


def convert_string_table_resource(blob: bytes, localizer: Localizer) -> tuple[bytes, dict[str, int], Counter[str]]:
    out = bytearray(blob)
    converted = 0
    skipped = 0
    glossary_counts: Counter[str] = Counter()
    pos = 0
    for _ in range(16):
        if pos + 2 > len(blob):
            break
        count = int.from_bytes(blob[pos : pos + 2], "little")
        pos += 2
        start = pos
        end = start + (count * 2)
        if end > len(blob):
            break
        raw = blob[start:end]
        if count:
            try:
                src = raw.decode("utf-16le")
            except UnicodeDecodeError:
                skipped += 1
            else:
                if any("\u4e00" <= ch <= "\u9fff" for ch in src):
                    dst, counts = localizer.convert(src)
                    if len(dst) == len(src):
                        out[start:end] = dst.encode("utf-16le")
                        converted += 1
                        glossary_counts.update(counts)
                    else:
                        skipped += 1
        pos = end
    return bytes(out), {
        "string_table_converted": converted,
        "string_table_skipped": skipped,
    }, glossary_counts


def resource_entries(pe: pefile.PE):
    if not hasattr(pe, "DIRECTORY_ENTRY_RESOURCE"):
        return
    for type_entry in pe.DIRECTORY_ENTRY_RESOURCE.entries:
        type_id = type_entry.struct.Id if type_entry.name is None else str(type_entry.name)
        for name_entry in type_entry.directory.entries:
            name_id = name_entry.struct.Id if name_entry.name is None else str(name_entry.name)
            for lang_entry in name_entry.directory.entries:
                data = lang_entry.data.struct
                yield type_id, name_id, lang_entry.struct.Id, data.OffsetToData, data.Size


def convert_pe_resources(buf: bytearray, localizer: Localizer) -> tuple[dict[str, int], Counter[str]]:
    stats = {
        "dfm_utf16_converted": 0,
        "dfm_utf16_skipped": 0,
        "dfm_charset_rewrites": 0,
        "string_table_converted": 0,
        "string_table_skipped": 0,
    }
    glossary_counts: Counter[str] = Counter()
    try:
        pe = pefile.PE(data=bytes(buf), fast_load=False)
    except pefile.PEFormatError:
        return stats, glossary_counts

    for type_id, _name_id, _lang_id, rva, size in resource_entries(pe) or []:
        try:
            offset = pe.get_offset_from_rva(rva)
        except Exception:
            continue
        blob = bytes(buf[offset : offset + size])
        if len(blob) != size:
            continue
        if type_id == 10 and blob.startswith(b"TPF0"):
            new_blob, res_stats, counts = convert_dfm_resource(blob, localizer)
        elif type_id == 6:
            new_blob, res_stats, counts = convert_string_table_resource(blob, localizer)
        else:
            continue
        if len(new_blob) != size:
            raise ValueError("resource converter changed resource size")
        buf[offset : offset + size] = new_blob
        for key, value in res_stats.items():
            stats[key] = stats.get(key, 0) + value
        glossary_counts.update(counts)
    return stats, glossary_counts


def convert_plain_cp950_pe_sections(buf: bytearray, localizer: Localizer) -> dict[str, int]:
    stats = {"pe_section_cp950_runs_converted": 0, "pe_section_cp950_runs_skipped": 0}
    try:
        pe = pefile.PE(data=bytes(buf), fast_load=True)
    except pefile.PEFormatError:
        return stats

    for section in pe.sections:
        name = section.Name.rstrip(b"\x00").decode("ascii", "ignore")
        if name not in {".data", ".rdata", "DATA"}:
            continue
        start = section.PointerToRawData
        end = start + section.SizeOfRawData
        if not start or end > len(buf):
            continue
        converted, skipped = 0, 0
        new_blob, converted, skipped, _counts = t2s_bytes_cp950_to_gbk(bytes(buf[start:end]), localizer)
        buf[start:end] = new_blob
        stats["pe_section_cp950_runs_converted"] += converted
        stats["pe_section_cp950_runs_skipped"] += skipped
    return stats


def convert_lcf_file(blob: bytes, localizer: Localizer, suffix: str, tools_dir: Path) -> tuple[bytes, dict[str, object]]:
    lcf2xml = tools_dir / "lcf2xml.exe"
    lcfstrings = tools_dir / "lcfstrings.exe"
    if not lcf2xml.is_file():
        raise FileNotFoundError(f"missing lcf2xml.exe: {lcf2xml}")
    if not lcfstrings.is_file():
        raise FileNotFoundError(f"missing lcfstrings.exe: {lcfstrings}")

    with tempfile.TemporaryDirectory(prefix="rm2k3_lcf_") as tmp_name:
        tmp = Path(tmp_name)
        src_lcf = tmp / f"RPG_RT{suffix}"
        src_lcf.write_bytes(blob)

        subprocess.run(
            [str(lcf2xml), "--encoding", "Big5", str(src_lcf)],
            cwd=tmp,
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        edb_suffix = {
            ".ldb": ".edb",
            ".lmt": ".emt",
            ".lmu": ".emu",
        }[suffix]
        xml_path = src_lcf.with_suffix(edb_suffix)
        tree = ET.parse(xml_path)
        converted = 0
        skipped = 0
        glossary_counts: Counter[str] = Counter()

        for elem in tree.iter():
            for attr in ("text", "tail"):
                value = getattr(elem, attr)
                if not value or not has_cjk(value):
                    continue
                new_value, counts = localizer.convert(value)
                try:
                    new_value.encode("gbk")
                except UnicodeError:
                    skipped += 1
                    continue
                if new_value != value:
                    setattr(elem, attr, new_value)
                    converted += 1
                    glossary_counts.update(counts)

        tree.write(xml_path, encoding="utf-8", xml_declaration=True)

        subprocess.run(
            [str(lcf2xml), "--encoding", "GBK", str(xml_path)],
            cwd=tmp,
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        after = src_lcf.read_bytes()

        # Verify the serialized LCF can be parsed with the target encoding.
        subprocess.run(
            [str(lcfstrings), "-s", str(src_lcf), "GBK"],
            cwd=tmp,
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

    stats: dict[str, object] = {
        "lcf_xml_text_nodes_converted": converted,
        "lcf_xml_text_nodes_skipped": skipped,
        "lcf_size_before": len(blob),
        "lcf_size_after": len(after),
    }
    add_glossary_stats(stats, glossary_counts)
    return after, stats


def convert_pe_like(blob: bytes, localizer: Localizer, file_name: str) -> tuple[bytes, dict[str, object]]:
    glossary_counts: Counter[str] = Counter()
    out, prefixed, prefixed_skipped, counts = convert_len_prefixed_records(blob, localizer)
    glossary_counts.update(counts)

    table_hits = out.count(b"CHINESEBIG5_CHARSET\x00")
    out = out.replace(b"CHINESEBIG5_CHARSET\x00", b"GB2312_CHARSET\x00\x00\x00\x00\x00\x00")

    resource_stats, counts = convert_pe_resources(out, localizer)
    glossary_counts.update(counts)
    section_stats = {"pe_section_cp950_runs_converted": 0, "pe_section_cp950_runs_skipped": 0}

    stats: dict[str, object] = {
        "len_prefixed_converted": prefixed,
        "len_prefixed_skipped": prefixed_skipped,
        "charset_table_rewrites": table_hits,
        **resource_stats,
        **section_stats,
    }
    add_glossary_stats(stats, glossary_counts)
    return bytes(out), stats


def convert_file(
    rel: Path,
    src: Path,
    dst: Path,
    localizer: Localizer,
    tools_dir: Path,
    report: Report,
) -> None:
    before = src.read_bytes()
    name = src.name.lower()
    allow_size_change = False
    if name in UNCHANGED_BINARY_NAMES:
        after = before
        stats = {"copied_unchanged_binary": True}
    elif name in LCF_SUFFIX_BY_NAME:
        after, stats = convert_lcf_file(before, localizer, LCF_SUFFIX_BY_NAME[name], tools_dir)
        allow_size_change = True
    elif name in PE_NAMES:
        after, stats = convert_pe_like(before, localizer, name)
    elif name in DATA_NAMES:
        after, converted, skipped, counts = t2s_bytes_cp950_to_gbk(before, localizer)
        stats = {
            "cp950_runs_converted": converted,
            "cp950_runs_skipped": skipped,
        }
        add_glossary_stats(stats, counts)
    else:
        after = before
        stats = {"copied": True}

    if not allow_size_change and len(after) != len(before):
        raise ValueError(f"size changed for {rel}: {len(before)} -> {len(after)}")

    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(after)
    report.add(rel, before, after, stats)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--report", type=Path, default=Path("build_sc_payload_report.json"))
    parser.add_argument("--glossary", type=Path, default=Path(__file__).with_name("sc_glossary.json"))
    parser.add_argument("--lcf-tools-dir", type=Path, default=Path(__file__).with_name("easyrpg"))
    args = parser.parse_args()

    source = args.source.resolve()
    out = args.out.resolve()
    if not source.is_dir():
        raise SystemExit(f"source directory not found: {source}")
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    glossary = args.glossary.resolve() if args.glossary else None
    if glossary is not None and not glossary.is_file():
        raise SystemExit(f"glossary file not found: {glossary}")
    localizer = Localizer(glossary)
    tools_dir = args.lcf_tools_dir.resolve()
    report = Report()
    for src in source.rglob("*"):
        if src.is_file():
            rel = src.relative_to(source)
            convert_file(rel, src, out / rel, localizer, tools_dir, report)

    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report.files, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"written: {out}")
    print(f"report: {args.report.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
