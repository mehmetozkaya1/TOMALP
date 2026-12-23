from pathlib import Path
import winreg, os
from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal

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


def list_files(folder, subfolder="", pattern="*"):
    for forbidden_pattern in FORBIDDEN_PATTERNS:
        if forbidden_pattern in pattern:
            log_event("rejected", folder=folder, subfolder=subfolder, pattern=pattern, reason="Verilen pattern değeri uygun değil ve belirtilen yolun dışındaki konumlara da erişmeye izin veriyor.")
            raise SecurityError(f"Kalıp içerisinde {FORBIDDEN_PATTERNS} karakterleri bulunamaz!")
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
    params=ListFilesParams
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
    )
)