# RPG Maker 2003 Steam 简体中文化补丁

该仓库是基于[Mirai](https://hackmd.io/@Mirai)在[https://hackmd.io/@Mirai/RPG2003CHTPatch](https://hackmd.io/@Mirai/RPG2003CHTPatch)发布的`RPG Maker 2003(1.12a) Steam 中文化補丁`二次开发的简体中文化补丁——的构建工具。  

如果需要下载构建完成的简体中文化补丁，请访问[Releases](https://github.com/SomiaWhiteRing/RM2003-SC-patch/releases)。

## 功能

- 将繁中 Big5 文本转换为简中 GBK 文本。
- 使用 `tools/sc_glossary.json` 做大陆常用软件/RM 术语替换。
- 转换 Delphi/VCL 字符串、PE 资源、Windows 字符串表和字体 charset。
- 使用 EasyRPG/liblcf 工具结构化转换 `RPG_RT.ldb/.lmt/.lmu`，只修改 LCF 字符串字段。
- 保持 `ultimate_eb.dll`、`ultimate_rt_eb.dll` 原样复制，避免误改 DLL 内部指针表。
- 使用 Inno Setup 生成覆盖式测试安装器。

## 依赖

- Windows
- Python 3.11+
- Inno Setup 6
- innoextract
- EasyRPG liblcf tools: `lcf2xml.exe`、`lcfstrings.exe`
- Python 包：见 `requirements.txt`

安装 Python 依赖：

```powershell
python -m pip install -r requirements.txt
```

下载 EasyRPG LCF 工具：

```powershell
.\scripts\fetch_easyrpg_tools.ps1
```

## 构建流程

1. 准备原繁中 Inno 安装器。

2. 解包 payload：

```powershell
.\scripts\extract_payload.ps1 -Installer "D:\path\to\RPG Maker 2003(1.12a) Steam 中文化補丁.exe"
```

3. 找到解包后的 `ApplicationPath` 目录。通常路径类似：

```text
work_innoextract\reg$HKCU\SOFTWARE\KADOKAWA\rpg2003,ApplicationPath
```

4. 生成简中 payload：

```powershell
$src = '.\work_innoextract\reg$HKCU\SOFTWARE\KADOKAWA\rpg2003,ApplicationPath'
python .\tools\build_simplified_payload.py --source $src --out .\build_sc_payload --report .\build_sc_payload_report.json
```

5. 编译安装器：

```powershell
& "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" .\installer\rpg2003_sc_patch.iss
```

也可以用封装脚本完成第 4 和第 5 步：

```powershell
.\scripts\build_installer.ps1 -Source '.\work_innoextract\reg$HKCU\SOFTWARE\KADOKAWA\rpg2003,ApplicationPath'
```

输出文件位于：

```text
dist\RPG Maker 2003(1.12a) Steam 简体中文化补丁.exe
```

## 目录说明

```text
installer/
  rpg2003_sc_patch.iss      Inno Setup 安装器脚本
scripts/
  build_installer.ps1      生成简中 payload 并调用 Inno Setup 编译
  extract_payload.ps1       用 innoextract 解包原繁中安装器
  fetch_easyrpg_tools.ps1   下载 EasyRPG/liblcf 工具
tools/
  build_simplified_payload.py
  sc_glossary.json
```

## 注意

`tools/sc_glossary.json` 中的术语替换必须保持相同字符数和相同 GBK 字节数。构建脚本会检查这一点，防止改坏固定长度资源。
