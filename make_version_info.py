"""Writes version_info.txt, so SDM.exe shows its name and version in Windows."""
from pathlib import Path
from update import number, read

version = read("version.txt")
numbers = number(version) + (0,)
fields = {"CompanyName": "Sajit Hasan", "FileDescription": "Sajit Download Manager",
          "FileVersion": version, "InternalName": "SDM", "OriginalFilename": "SDM.exe",
          "LegalCopyright": "Copyright (c) 2026 Sajit Hasan",
          "ProductName": "Sajit Download Manager", "ProductVersion": version}
strings = ", ".join(f"StringStruct({k!r}, {v!r})" for k, v in fields.items())
Path("version_info.txt").write_text(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers}),
  kids=[StringFileInfo([StringTable('040904B0', [{strings}])]),
        VarFileInfo([VarStruct('Translation', [1033, 1200])])])
""", encoding="utf-8")
