"""Dosya araçları testleri.
`folders` fikstürü Desktop/Downloads/... klasörlerini geçici bir klasöre yönlendirir;
gerçek Masaüstü veya İndirilenler'e hiçbir şey yapılmaz."""
import os
from datetime import datetime

import pytest

from assistant.errors import SecurityError
from assistant.executor import execute
from assistant.tools import files


def make(path, text="x", mtime=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


# ---------- get_known_folder / resolve_path ----------

def test_real_known_folder_is_found():
    """Kayıt defterinden SADECE okur, hiçbir şeyi değiştirmez."""
    path = files.get_known_folder("Downloads")
    assert path.is_dir()


def test_unknown_known_folder():
    with pytest.raises(KeyError):
        files.get_known_folder("Windows")


def test_resolve_nested_subfolder(folders):
    assert files.resolve_path("Desktop", "A\\B") == (folders["Desktop"] / "A" / "B").resolve()


@pytest.mark.parametrize("subfolder", ["..", "..\\..\\Windows", "A\\..\\..\\Downloads", "C:\\Windows"])
def test_resolve_cannot_escape_root(folders, subfolder):
    with pytest.raises(SecurityError):
        files.resolve_path("Desktop", subfolder)


# ---------- list_files ----------

def test_list_files_newest_first(folders):
    make(folders["Downloads"] / "eski.pdf", mtime=1_000_000_000)
    make(folders["Downloads"] / "yeni.pdf", mtime=1_700_000_000)
    (folders["Downloads"] / "Klasor").mkdir()
    result = execute("list_files", {"folder": "Downloads"})
    assert result["status"] == "ok"
    data = result["result"]
    assert data["total"] == 3
    assert data["truncated"] is False
    names = [item["name"] for item in data["items"]]
    assert names.index("yeni.pdf") < names.index("eski.pdf")


def test_list_files_item_details(folders):
    make(folders["Desktop"] / "a.txt", text="12345", mtime=1_700_000_000)
    (folders["Desktop"] / "Dir").mkdir()
    items = {i["name"]: i for i in execute("list_files", {"folder": "Desktop"})["result"]["items"]}
    assert items["a.txt"]["type"] == "dosya"
    assert items["a.txt"]["size"] == 5
    assert items["a.txt"]["modified"] == datetime.fromtimestamp(1_700_000_000).strftime("%Y-%m-%d")
    assert items["Dir"]["type"] == "klasör"
    assert items["Dir"]["size"] is None


def test_list_files_pattern_and_subfolder(folders):
    make(folders["Documents"] / "Faturalar" / "f1.pdf")
    make(folders["Documents"] / "Faturalar" / "not.txt")
    result = execute("list_files", {"folder": "Documents", "subfolder": "Faturalar", "pattern": "*.pdf"})
    assert [i["name"] for i in result["result"]["items"]] == ["f1.pdf"]


def test_list_files_truncates_at_max(folders):
    for i in range(files.MAX_ITEMS + 5):
        make(folders["Music"] / f"s{i}.mp3")
    data = execute("list_files", {"folder": "Music"})["result"]
    assert data["total"] == files.MAX_ITEMS + 5
    assert len(data["items"]) == files.MAX_ITEMS
    assert data["truncated"] is True


def test_list_files_empty_folder(folders):
    data = execute("list_files", {"folder": "Videos"})["result"]
    assert data["total"] == 0 and data["items"] == []


def test_list_files_missing_subfolder(folders):
    result = execute("list_files", {"folder": "Desktop", "subfolder": "Yok"})
    assert result["status"] == "error"
    assert "FileNotFoundError" in result["error"]


def test_list_files_subfolder_is_a_file(folders):
    make(folders["Desktop"] / "dosya.txt")
    result = execute("list_files", {"folder": "Desktop", "subfolder": "dosya.txt"})
    assert "NotADirectoryError" in result["error"]


@pytest.mark.parametrize("pattern", ["..\\*", "../*", "**\\*.pdf", "A\\*.txt", ".."])
def test_list_files_forbidden_pattern(folders, pattern):
    assert execute("list_files", {"folder": "Desktop", "pattern": pattern})["status"] == "rejected"


def test_list_files_unknown_folder(folders):
    assert execute("list_files", {"folder": "Windows"})["status"] == "error"


# ---------- create_folder ----------

def test_create_folder(folders):
    result = execute("create_folder", {"folder": "Documents", "new_folder": "Faturalar"})
    assert result["status"] == "ok"
    assert result["result"]["created"] is True
    assert (folders["Documents"] / "Faturalar").is_dir()


def test_create_nested_folder(folders):
    execute("create_folder", {"folder": "Documents", "new_folder": "A\\B\\C"})
    assert (folders["Documents"] / "A" / "B" / "C").is_dir()


def test_create_existing_folder_is_not_error(folders):
    (folders["Desktop"] / "Var").mkdir()
    result = execute("create_folder", {"folder": "Desktop", "new_folder": "Var"})
    assert result["status"] == "ok"
    assert result["result"]["created"] is False
    assert result["result"]["path"] == str(folders["Desktop"] / "Var")


def test_create_folder_where_file_exists(folders):
    make(folders["Desktop"] / "ayni")
    result = execute("create_folder", {"folder": "Desktop", "new_folder": "ayni"})
    assert "FileExistsError" in result["error"]


@pytest.mark.parametrize("name", ["", "   ", "a<b", "a:b", "a?b", "a*b", 'a"b', "a|b"])
def test_create_folder_invalid_name(folders, name):
    assert execute("create_folder", {"folder": "Desktop", "new_folder": name})["status"] == "error"


def test_create_folder_cannot_escape(folders):
    result = execute("create_folder", {"folder": "Desktop", "new_folder": "..\\..\\Kacak"})
    assert result["status"] == "rejected"
    assert not (folders["Desktop"].parent.parent / "Kacak").exists()


# ---------- delete_files ----------

def test_delete_files_approved(folders, trash, yes):
    make(folders["Downloads"] / "a.tmp")
    make(folders["Downloads"] / "b.tmp")
    make(folders["Downloads"] / "kalsin.txt")
    (folders["Downloads"] / "klasor.tmp").mkdir()      # klasörler silinmemeli
    result = execute("delete_files", {"folder": "Downloads", "pattern": "*.tmp"}, yes)
    assert result["status"] == "ok"
    assert result["result"]["count"] == 2
    assert result["result"]["deleted"] == ["a.tmp", "b.tmp"]
    assert result["result"]["to_recycle_bin"] is True
    assert trash == ["a.tmp", "b.tmp"]
    assert (folders["Downloads"] / "kalsin.txt").exists()
    assert (folders["Downloads"] / "klasor.tmp").is_dir()


def test_delete_files_preview_lists_files(folders, trash, yes):
    make(folders["Downloads"] / "a.tmp")
    execute("delete_files", {"folder": "Downloads", "pattern": "*.tmp"}, yes)
    assert "1 dosya Geri Dönüşüm Kutusu'na gönderilecek: a.tmp" in yes.last_reason


def test_delete_files_preview_shortens_long_list(folders, trash, yes):
    for i in range(files.PREVIEW_NAMES + 5):
        make(folders["Downloads"] / f"f{i:02}.tmp")
    execute("delete_files", {"folder": "Downloads", "pattern": "*.tmp"}, yes)
    assert "... ve 5 dosya daha" in yes.last_reason


@pytest.mark.parametrize("approver_name", ["no", None])
def test_delete_files_without_approval_deletes_nothing(folders, trash, request, approver_name):
    approver = request.getfixturevalue(approver_name) if approver_name else None
    make(folders["Downloads"] / "a.tmp")
    result = execute("delete_files", {"folder": "Downloads", "pattern": "*.tmp"}, approver)
    assert result["status"] == "rejected"
    assert trash == []
    assert (folders["Downloads"] / "a.tmp").exists()


def test_delete_files_no_match_does_not_ask(folders, trash, yes):
    result = execute("delete_files", {"folder": "Downloads", "pattern": "*.pdf"}, yes)
    assert "FileNotFoundError" in result["error"]
    assert not yes.asked


def test_delete_files_batch_limit(folders, trash, yes):
    for i in range(files.MAX_BATCH + 1):
        make(folders["Downloads"] / f"f{i}.tmp")
    result = execute("delete_files", {"folder": "Downloads", "pattern": "*.tmp"}, yes)
    assert "ValueError" in result["error"]
    assert not yes.asked
    assert trash == []


def test_delete_files_pattern_is_required(folders, yes):
    assert execute("delete_files", {"folder": "Downloads"}, yes)["status"] == "error"


@pytest.mark.parametrize("args", [
    {"folder": "Downloads", "pattern": "..\\*"},
    {"folder": "Downloads", "subfolder": "..\\..", "pattern": "*"},
])
def test_delete_files_cannot_escape(folders, trash, yes, args):
    assert execute("delete_files", args, yes)["status"] == "rejected"
    assert not yes.asked
    assert trash == []


# ---------- move_files ----------

def test_move_files_approved(folders, yes):
    src = folders["Downloads"]
    make(src / "a.pdf")
    make(src / "b.pdf")
    make(src / "c.txt")
    (src / "Arsiv").mkdir()
    result = execute("move_files", {
        "folder": "Downloads", "pattern": "*.pdf",
        "dest_folder": "Downloads", "dest_subfolder": "Arsiv",
    }, yes)
    assert result["status"] == "ok"
    assert result["result"]["moved"] == ["a.pdf", "b.pdf"]
    assert result["result"]["skipped"] == []
    assert sorted(p.name for p in (src / "Arsiv").iterdir()) == ["a.pdf", "b.pdf"]
    assert (src / "c.txt").exists()
    assert not (src / "a.pdf").exists()


def test_move_files_between_known_folders(folders, yes):
    make(folders["Downloads"] / "f.pdf")
    result = execute("move_files", {"folder": "Downloads", "pattern": "f.pdf", "dest_folder": "Documents"}, yes)
    assert result["status"] == "ok"
    assert (folders["Documents"] / "f.pdf").exists()


def test_move_files_never_overwrites(folders, yes):
    src = folders["Downloads"]
    make(src / "a.pdf", text="yeni")
    make(src / "Arsiv" / "a.pdf", text="eski")
    args = {"folder": "Downloads", "pattern": "*.pdf", "dest_folder": "Downloads", "dest_subfolder": "Arsiv"}
    result = execute("move_files", args, yes)
    assert result["result"]["skipped"] == ["a.pdf"]
    assert result["result"]["count"] == 0
    assert (src / "Arsiv" / "a.pdf").read_text(encoding="utf-8") == "eski"
    assert (src / "a.pdf").exists()
    assert "ATLANACAK" in yes.last_reason


def test_move_files_does_not_move_folders(folders, yes):
    make(folders["Downloads"] / "a.pdf")
    (folders["Downloads"] / "klasor.pdf").mkdir()
    result = execute("move_files", {"folder": "Downloads", "pattern": "*.pdf", "dest_folder": "Documents"}, yes)
    assert result["result"]["moved"] == ["a.pdf"]
    assert (folders["Downloads"] / "klasor.pdf").is_dir()


def test_move_files_preview(folders, yes):
    make(folders["Downloads"] / "a.pdf")
    execute("move_files", {"folder": "Downloads", "pattern": "*.pdf", "dest_folder": "Documents"}, yes)
    assert f"1 dosya {folders['Documents']} klasörüne taşınacak: a.pdf" in yes.last_reason


def test_move_files_denied_moves_nothing(folders, no):
    make(folders["Downloads"] / "a.pdf")
    result = execute("move_files", {"folder": "Downloads", "pattern": "*.pdf", "dest_folder": "Documents"}, no)
    assert result["status"] == "rejected"
    assert (folders["Downloads"] / "a.pdf").exists()


@pytest.mark.parametrize("dest_subfolder, error", [
    ("Yok", "FileNotFoundError"),
    ("", "ValueError"),               # kaynak ve hedef aynı
    ("dosya.txt", "NotADirectoryError"),
])
def test_move_files_bad_destination(folders, yes, dest_subfolder, error):
    make(folders["Downloads"] / "a.pdf")
    make(folders["Downloads"] / "dosya.txt")
    result = execute("move_files", {
        "folder": "Downloads", "pattern": "*.pdf",
        "dest_folder": "Downloads", "dest_subfolder": dest_subfolder,
    }, yes)
    assert error in result["error"]
    assert not yes.asked


def test_move_files_destination_cannot_escape(folders, yes):
    make(folders["Downloads"] / "a.pdf")
    result = execute("move_files", {
        "folder": "Downloads", "pattern": "*.pdf",
        "dest_folder": "Downloads", "dest_subfolder": "..\\..\\Windows",
    }, yes)
    assert result["status"] == "rejected"
    assert not yes.asked
    assert (folders["Downloads"] / "a.pdf").exists()
