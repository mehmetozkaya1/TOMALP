from pathlib import Path
import winreg, os
import shutil
from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal
from send2trash import send2trash

from assistant.logger import log_event
from assistant.errors import SecurityError
from assistant.tools.registry import register_tool, RiskLevel

EXT_PATH = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
KNOWN_FOLDERS = {
    "Desktop": "Desktop",
    "Documents": "Personal",
    "Downloads": "{374DE290-123F-4565-9164-39C4925E467B}",
    "Pictures": "My Pictures",
    "Music": "My Music",
    "Videos": "My Video"
}
FORBIDDEN_PATTERNS = ["\\", "/", "..", "**"]
FORBIDDEN_CHARS = ["<", ">", ":", '"', "|", "?", "*"]
MAX_ITEMS = 50
MAX_BATCH = 100          # Tek seferde silinebilecek / taşınabilecek en fazla dosya
PREVIEW_NAMES = 10       # Onay sorusunda adı tek tek gösterilecek en fazla dosya

FolderName = Literal["Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos"]
FOLDER_HELP = (
    "Türkçe adları İngilizce karşılığına çevir: Masaüstü=Desktop, Belgeler=Documents, "
    "İndirilenler=Downloads, Resimler=Pictures, Müzik=Music, Videolar=Videos."
)
PATTERN_HELP = (
    "Dosya adı kalıbı, örneğin '*.tmp' veya 'fatura*.pdf'. '*' klasördeki TÜM dosyalar demektir, "
    "dikkatli kullan. '\\', '/', '..' veya '**' içeremez. Yalnızca dosyalar etkilenir, klasörler etkilenmez."
)

class ListFilesParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    folder: Literal["Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos"] = Field(
        description=(
            "Listelenecek kullanıcı klasörü. Türkçe adları İngilizce karşılığına çevir: "
            "Masaüstü=Desktop, Belgeler=Documents, İndirilenler=Downloads, "
            "Resimler=Pictures, Müzik=Music, Videolar=Videos."
        )
    )
    subfolder: str = Field(
        default="",
        description=(
            "Seçilen klasörün içindeki alt klasör yolu, örneğin 'Faturalar' veya 'Faturalar\\2026'. "
            "Klasörün kendisi listelenecekse boş bırak. '..' ile üst klasöre çıkılamaz."
        ),
    )
    pattern: str = Field(
        default="*",
        description=(
            "Dosya adı kalıbı. '*' her şey demektir. Örnekler: '*.pdf' (PDF dosyaları), "
            "'fatura*' (adı 'fatura' ile başlayanlar). Kalıp '\\', '/', '..' veya '**' içeremez; "
            "alt klasöre gitmek için subfolder kullan."
        ),
    )

class CreateFolderParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    folder: Literal["Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos"] = Field(
        description=(
            "Yeni klasörün içinde oluşturulacağı kullanıcı klasörü. Türkçe adları İngilizce "
            "karşılığına çevir: Masaüstü=Desktop, Belgeler=Documents, İndirilenler=Downloads, "
            "Resimler=Pictures, Müzik=Music, Videolar=Videos."
        )
    )
    new_folder: str = Field(description=(
        "Oluşturulacak klasörün adı veya iç içe yolu, örneğin 'Faturalar' ya da "
        "'Faturalar\\2026\\Aralık'. İç içe yolda eksik ara klasörler de oluşturulur. "
        "Boş olamaz; < > : \" | ? * karakterlerini içeremez; '..' ile seçilen klasörün "
        "dışına çıkamaz."
    ))

class DeleteFilesParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    folder: FolderName = Field(description="Silinecek dosyaların bulunduğu kullanıcı klasörü. " + FOLDER_HELP)
    subfolder: str = Field(default="", description="Seçilen klasörün içindeki alt klasör yolu, örneğin 'Faturalar'. Klasörün kendisi için boş bırak.")
    pattern: str = Field(description=PATTERN_HELP)

class MoveFilesParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    folder: FolderName = Field(description="Taşınacak dosyaların bulunduğu kullanıcı klasörü. " + FOLDER_HELP)
    subfolder: str = Field(default="", description="Kaynak klasörün içindeki alt klasör yolu. Klasörün kendisi için boş bırak.")
    pattern: str = Field(description=PATTERN_HELP)
    dest_folder: FolderName = Field(description="Dosyaların taşınacağı kullanıcı klasörü. " + FOLDER_HELP)
    dest_subfolder: str = Field(default="", description="Hedef klasörün içindeki alt klasör yolu, örneğin 'Faturalar\\2026'. Bu klasör önceden var olmalı; yoksa önce create_folder ile oluştur.")

def get_known_folder(name: str) -> Path:
    value = KNOWN_FOLDERS.get(name)
    if value is None:
        raise KeyError(f"Bu klasör tanınmıyor. Tanınanlar: {', '.join(KNOWN_FOLDERS.keys())}")
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, EXT_PATH) as key:
        result = winreg.QueryValueEx(key, value)
        result_path = Path(os.path.expandvars(result[0]))
        if not result_path.exists():
            raise FileNotFoundError(f"{result_path} dosya yolu bulunmuyor!")
        return result_path


def resolve_path(folder, subfolder="") -> Path:
    starting_path = get_known_folder(folder)
    root = starting_path.resolve()
    target = (root / subfolder).resolve()
    if not target.is_relative_to(root):
        log_event("rejected", folder=folder, subfolder=subfolder, target=target, reason="Verilen dosya konumu sistemin kritik dosyalarının bulunduğu bir yer olduğu için değişime izin verilmemektedir.")
        raise SecurityError("Bu dosya konumuna erişim izniniz yok!")
    return target


def _check_pattern(folder, subfolder, pattern):
    for forbidden_pattern in FORBIDDEN_PATTERNS:
        if forbidden_pattern in pattern:
            log_event("rejected", folder=folder, subfolder=subfolder, pattern=pattern, reason="Verilen pattern değeri uygun değil ve belirtilen yolun dışındaki konumlara da erişmeye izin veriyor.")
            raise SecurityError(f"Kalıp '{forbidden_pattern}' içeremez! Alt klasöre gitmek için subfolder kullan.")


def list_files(folder, subfolder="", pattern="*"):
    _check_pattern(folder, subfolder, pattern)
    path = resolve_path(folder, subfolder)
    if not path.exists():
        raise FileNotFoundError(f"{path} dosya yolu bulunamadı!")
    if not path.is_dir():
        raise NotADirectoryError(f"{path} bir klasör değil!")
    files = path.glob(pattern)
    sorted_files = sorted(files, key=lambda x: x.stat().st_mtime, reverse=True)
    all_files_dict = {
        "path": str(path),
        "total": len(sorted_files),
        "truncated": False,
        "items": []
    }

    for idx, file in enumerate(sorted_files):
        if idx == MAX_ITEMS:
            all_files_dict["truncated"] = True
            break
        name = file.name
        file_type = "klasör" if file.is_dir() else "dosya"
        size = file.stat().st_size if not file.is_dir() else None
        modified = datetime.fromtimestamp(file.stat().st_mtime).strftime("%Y-%m-%d")
        info_dict = {
            "name": name,
            "type": file_type,
            "size": size,
            "modified": modified
        }
        all_files_dict["items"].append(info_dict)

    return all_files_dict


def create_folder(folder, new_folder):
    if new_folder is None or new_folder.strip() == "":
        raise ValueError("Oluşturulacak klasör ismi boş olamaz!")
    for char in FORBIDDEN_CHARS:
        if char in new_folder:
            raise ValueError(f"Verilen dosya adında geçersiz karakter ({char}) bulunuyor, verilen karakterler bulunmamalı: {FORBIDDEN_CHARS}")
    path = resolve_path(folder, new_folder)
    if path.exists():
        if path.is_dir():
            return {
                "path": str(path),
                "created": False
            }
        else:
            raise FileExistsError(f"{path} dosyası zaten bulunuyor.")

    path.mkdir(parents=True)
    return {
        "path": str(path),
        "created": True
    }


def _files_for_batch(folder, subfolder, pattern):
    """Toplu işlem (silme/taşıma) için kalıba uyan DOSYALARI bulur.
    Klasörleri dahil etmez. Hiç dosya yoksa ya da çok fazlaysa hata verir."""
    _check_pattern(folder, subfolder, pattern)
    path = resolve_path(folder, subfolder)
    if not path.exists():
        raise FileNotFoundError(f"{path} dosya yolu bulunamadı!")
    if not path.is_dir():
        raise NotADirectoryError(f"{path} bir klasör değil!")
    files = sorted((f for f in path.glob(pattern) if f.is_file()), key=lambda f: f.name.lower())
    if len(files) == 0:
        raise FileNotFoundError(f"{path} içinde '{pattern}' kalıbına uyan dosya yok.")
    if len(files) > MAX_BATCH:
        raise ValueError(
            f"'{pattern}' kalıbına {len(files)} dosya uyuyor; tek seferde en fazla {MAX_BATCH} dosya "
            "işlenebilir. Daha dar bir kalıp kullan."
        )
    return path, files


def _name_list(files):
    names = [f.name for f in files[:PREVIEW_NAMES]]
    text = ", ".join(names)
    if len(files) > PREVIEW_NAMES:
        text += f" ... ve {len(files) - PREVIEW_NAMES} dosya daha"
    return text


def preview_delete_files(folder, pattern, subfolder=""):
    path, files = _files_for_batch(folder, subfolder, pattern)
    return (
        f"{path} klasöründeki {len(files)} dosya Geri Dönüşüm Kutusu'na gönderilecek: "
        f"{_name_list(files)}"
    )


def delete_files(folder, pattern, subfolder=""):
    path, files = _files_for_batch(folder, subfolder, pattern)
    deleted = []
    for f in files:
        send2trash(str(f))
        deleted.append(f.name)
    return {
        "path": str(path),
        "count": len(deleted),
        "deleted": deleted,
        "to_recycle_bin": True
    }


def _destination(dest_folder, dest_subfolder, source_path):
    dest = resolve_path(dest_folder, dest_subfolder)
    if not dest.exists():
        raise FileNotFoundError(f"Hedef klasör {dest} bulunamadı! Önce create_folder ile oluştur.")
    if not dest.is_dir():
        raise NotADirectoryError(f"Hedef {dest} bir klasör değil!")
    if dest == source_path:
        raise ValueError("Kaynak ve hedef klasör aynı olamaz!")
    return dest


def preview_move_files(folder, pattern, dest_folder, subfolder="", dest_subfolder=""):
    path, files = _files_for_batch(folder, subfolder, pattern)
    dest = _destination(dest_folder, dest_subfolder, path)
    existing = [f.name for f in files if (dest / f.name).exists()]
    text = f"{path} klasöründeki {len(files)} dosya {dest} klasörüne taşınacak: {_name_list(files)}"
    if existing:
        text += f"\nHedefte aynı adla zaten bulunan {len(existing)} dosya ATLANACAK (üzerine yazılmaz)."
    return text


def move_files(folder, pattern, dest_folder, subfolder="", dest_subfolder=""):
    path, files = _files_for_batch(folder, subfolder, pattern)
    dest = _destination(dest_folder, dest_subfolder, path)
    moved, skipped = [], []
    for f in files:
        target = dest / f.name
        if target.exists():
            skipped.append(f.name)
            continue
        shutil.move(str(f), str(target))
        moved.append(f.name)
    return {
        "from": str(path),
        "to": str(dest),
        "count": len(moved),
        "moved": moved,
        "skipped": skipped
    }


register_tool(
    name="list_files",
    description=(
        "Kullanıcının kendi klasörlerinden birindeki (Masaüstü, Belgeler, İndirilenler, Resimler, "
        "Müzik, Videolar) dosya ve klasörleri listeler. İstenirse bir alt klasöre bakar ve dosya "
        "adı kalıbıyla filtreler (örneğin sadece PDF'ler). Her öğe için ad, tür (dosya/klasör), "
        "boyut (bayt) ve son değiştirilme tarihini döndürür. Sonuçlar en yeniden en eskiye sıralıdır "
        "ve en fazla 50 öğe döner; 'total' toplam sayıyı, 'truncated' listenin kısaltılıp "
        "kısaltılmadığını gösterir. Hiçbir şeyi değiştirmez. Dosyaları görmek, aramak veya saymak "
        "için run_powershell yerine bu aracı kullan."
    ),
    func=list_files,
    risk_level=RiskLevel.SAFE,
    params=ListFilesParams,
    summary=(
        "Kullanıcı klasörlerindeki (Masaüstü, Belgeler, İndirilenler, Resimler, Müzik, Videolar) "
        "dosyaları listeler, arar veya sayar; hiçbir şeyi değiştirmez."
    )
)

register_tool(
    name="create_folder",
    func=create_folder,
    risk_level=RiskLevel.SAFE,
    params=CreateFolderParams,
    description=(
        "Kullanıcının kendi klasörlerinden birinin (Masaüstü, Belgeler, İndirilenler, Resimler, "
        "Müzik, Videolar) içinde yeni bir klasör oluşturur. İç içe yol verilirse eksik ara "
        "klasörleri de oluşturur. 'path' oluşturulan klasörün tam yolunu, 'created' klasörün yeni "
        "oluşturulup oluşturulmadığını gösterir: klasör zaten varsa hiçbir şey değiştirmez ve "
        "created=false döner; bu bir hata değildir, işleme devam edebilirsin. Aynı adda bir dosya "
        "varsa hata verir. Dosya taşımadan önce hedef klasörü hazırlamak için de kullanılır. "
        "Klasör oluşturmak için run_powershell yerine bu aracı kullan."
    ),
    summary=(
        "Kullanıcı klasörlerinden birinin içinde yeni klasör oluşturur "
        "('... diye klasör aç' da oluştur anlamına gelir)."
    )
)

register_tool(
    name="delete_files",
    description=(
        "Kullanıcı klasörlerinden birindeki, kalıba uyan DOSYALARI Geri Dönüşüm Kutusu'na gönderir "
        "(kalıcı silmez, kullanıcı geri alabilir). Klasörleri silmez. Tek seferde en fazla 100 dosya. "
        "Her kullanımda kullanıcıya hangi dosyaların silineceği gösterilir ve onay istenir. "
        "'count' silinen dosya sayısını, 'deleted' adlarını gösterir. Kalıba uyan dosya yoksa hata "
        "verir. Emin değilsen önce list_files ile ne silineceğine bak. Dosya silmek için "
        "run_powershell kullanma; PowerShell ile silme yasaktır."
    ),
    func=delete_files,
    risk_level=RiskLevel.APPROVAL,
    params=DeleteFilesParams,
    preview=preview_delete_files,
    summary=(
        "Kullanıcı klasörlerindeki, kalıba uyan dosyaları Geri Dönüşüm Kutusu'na gönderir "
        "(silme, temizleme istekleri)."
    )
)

register_tool(
    name="move_files",
    description=(
        "Kullanıcı klasörlerinden birindeki, kalıba uyan DOSYALARI başka bir kullanıcı klasörüne "
        "(veya alt klasörüne) taşır. Klasörleri taşımaz. Tek seferde en fazla 100 dosya. Hedef "
        "klasör önceden var olmalı; yoksa önce create_folder ile oluştur. Hedefte aynı adda dosya "
        "varsa o dosya atlanır, üzerine yazılmaz. Her kullanımda kullanıcıya hangi dosyaların "
        "nereye taşınacağı gösterilir ve onay istenir. 'moved' taşınanları, 'skipped' atlananları "
        "gösterir. Dosya taşımak için run_powershell kullanma."
    ),
    func=move_files,
    risk_level=RiskLevel.APPROVAL,
    params=MoveFilesParams,
    preview=preview_move_files,
    summary="Kullanıcı klasörlerindeki, kalıba uyan dosyaları başka bir kullanıcı klasörüne taşır."
)