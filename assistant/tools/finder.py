"""Dosya bulma ve açma: "geçen hafta indirdiğim faturayı bul", "Rapor.docx'i aç", "İndirilenler klasörünü aç".

Yalnızca kullanıcı klasörlerinde (Masaüstü, Belgeler, İndirilenler, Resimler, Müzik, Videolar) arar ve açar.
Program / betik dosyaları (.exe, .bat, .ps1 ...) güvenlik nedeniyle açılmaz.
"""
import os
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from assistant.errors import SecurityError
from assistant.logger import log_event
from assistant.tools import files
from assistant.tools.registry import register_tool, RiskLevel
from assistant.tools.textmatch import normalize

MAX_RESULTS = 20
MAX_SCANNED = 60000          # bu kadar dosyaya bakınca dur (çok büyük klasörlerde takılmasın)
MAX_SCAN_SEC = 6
SKIP_DIRS = {"node_modules", "__pycache__", ".git", ".venv", "venv", "$recycle.bin", "appdata"}
# Açılırsa kod çalıştıran dosya türleri
BLOCKED_EXTENSIONS = {
    ".exe", ".bat", ".cmd", ".com", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".msi",
    ".msp", ".scr", ".pif", ".reg", ".hta", ".jar", ".cpl", ".msc", ".lnk", ".url", ".appref-ms", ".py",
    ".pyw", ".sys", ".dll", ".inf",
}

FolderOrAll = Literal["All", "Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos"]


class FindFilesParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(default="", max_length=100, description=(
        "Dosya adında geçen sözcük(ler), örneğin 'fatura', 'rapor 2026', 'tatil'. Sadece türe veya tarihe göre "
        "aranıyorsa boş bırak."
    ))
    extension: str = Field(default="", max_length=10, description=(
        "Dosya türü uzantısı, noktasız: 'pdf', 'docx', 'jpg', 'mp3'. Tür söylenmediyse boş bırak."
    ))
    folder: FolderOrAll = Field(default="All", description=(
        "Aranacak klasör; söylenmediyse 'All' (bütün kullanıcı klasörleri). " + files.FOLDER_HELP
    ))
    modified_within_days: int | None = Field(default=None, ge=1, le=3650, description=(
        "Yalnızca son kaç günde değiştirilen / indirilen dosyalar: 'bugün' = 1, 'dün' = 2, 'geçen hafta' = 7, "
        "'bu ay' = 31. Zaman söylenmediyse yazma."
    ))


class OpenFileParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    folder: Literal["Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos"] = Field(
        description="Dosyanın bulunduğu kullanıcı klasörü. " + files.FOLDER_HELP)
    path: str = Field(default="", max_length=260, description=(
        "Klasörün içindeki dosya yolu, find_files sonucundaki 'path' gibi: 'Rapor.docx' ya da "
        "'Faturalar\\Aralik.pdf'. Klasörün kendisini (Dosya Gezgini'nde) açmak için boş bırak; alt klasör "
        "açmak için alt klasörün yolunu yaz."
    ))


def _matches(name, words, extension):
    if extension and not name.lower().endswith("." + extension):
        return False
    normalized = normalize(name)
    return all(word in normalized for word in words)


def find_files(query="", extension="", folder="All", modified_within_days=None):
    words = normalize(query).split()
    extension = extension.strip().lower().lstrip(".")
    if not words and not extension and modified_within_days is None:
        raise ValueError("Aramak için bir ad, dosya türü ya da zaman aralığı gerekli.")
    since = time.time() - modified_within_days * 86400 if modified_within_days else None
    folders = list(files.KNOWN_FOLDERS) if folder == "All" else [folder]

    found, scanned, started, stopped_early = [], 0, time.time(), False
    for name in folders:
        try:
            root = files.get_known_folder(name)
        except (KeyError, FileNotFoundError, OSError):
            continue
        for current, dirs, filenames in os.walk(root):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d.lower() not in SKIP_DIRS]
            for filename in filenames:
                scanned += 1
                if not _matches(filename, words, extension):
                    continue
                full = Path(current) / filename
                try:
                    stat = full.stat()
                except OSError:
                    continue
                if since and stat.st_mtime < since:
                    continue
                found.append((stat.st_mtime, name, full.relative_to(root), stat.st_size))
            if scanned >= MAX_SCANNED or time.time() - started > MAX_SCAN_SEC:
                stopped_early = True
                break
        if stopped_early:
            break

    found.sort(reverse=True)               # en yeni önce
    return {
        "total": len(found),
        "truncated": len(found) > MAX_RESULTS,
        "search_incomplete": stopped_early,
        "items": [{
            "name": rel.name,
            "folder": name,
            "path": str(rel),
            "size_kb": round(size / 1024),
            "modified": datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M"),
        } for mtime, name, rel, size in found[:MAX_RESULTS]],
    }


def open_file(folder, path=""):
    target = files.resolve_path(folder, path.strip())     # klasörün dışına çıkmayı engeller
    if not target.exists():
        raise FileNotFoundError(f"'{path}' bulunamadı ({folder} klasöründe). Önce find_files ile ara.")
    if target.is_file() and target.suffix.lower() in BLOCKED_EXTENSIONS:
        log_event("rejected", tool="open_file", path=str(target), reason="çalıştırılabilir dosya")
        raise SecurityError(f"'{target.name}' bir program/betik dosyası; güvenlik nedeniyle açılamaz.")
    os.startfile(target)
    return {"opened": True, "name": target.name, "type": "klasör" if target.is_dir() else "dosya"}


register_tool(
    name="find_files",
    description=(
        "Kullanıcı klasörlerinde (alt klasörler dahil) dosya arar: adında geçen sözcüğe, dosya türüne ve son kaç "
        "günde değiştirildiğine göre. En yeni dosyalar önce gelir, en fazla 20 sonuç. Her sonuçta 'folder' ve "
        "'path' vardır; dosyayı açmak için open_file'a bunları ver. 'search_incomplete' true ise arama çok büyük "
        "olduğu için yarıda kesilmiştir. Bir klasörün içeriğini listelemek için list_files'ı kullan."
    ),
    func=find_files,
    risk_level=RiskLevel.SAFE,
    params=FindFilesParams,
    summary=(
        "Kullanıcı klasörlerinde, alt klasörler dahil, adına / türüne / tarihine göre dosya arar ('geçen hafta "
        "indirdiğim faturayı bul')."
    ),
)

register_tool(
    name="open_file",
    description=(
        "Kullanıcı klasörlerindeki bir dosyayı varsayılan programıyla açar (PDF, Word, resim, müzik ...) ya da bir "
        "klasörü Dosya Gezgini'nde açar (path boşsa klasörün kendisi). Dosya yeri bilinmiyorsa önce find_files ile "
        "ara. Program ve betik dosyaları (.exe, .bat, .ps1 ...) güvenlik nedeniyle açılmaz. Uygulama açmak için "
        "open_app / open_any_app'i kullan."
    ),
    func=open_file,
    risk_level=RiskLevel.SAFE,
    params=OpenFileParams,
    summary="Kullanıcı klasörlerindeki bir dosyayı açar ya da bir klasörü Dosya Gezgini'nde açar ('İndirilenler'i aç').",
)
