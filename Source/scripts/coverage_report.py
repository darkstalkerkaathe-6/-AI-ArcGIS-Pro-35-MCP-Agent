"""Run the bundled R coverage report in its own process."""

import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory


def find_rscript():
    configured = os.environ.get("AUTOMATIC_ARCGIS_RSCRIPT")
    if configured:
        path = Path(configured)
        if not path.is_absolute() or not path.is_file() or path.name.lower() != "rscript.exe":
            raise ValueError("AUTOMATIC_ARCGIS_RSCRIPT 必须指向现有的 Rscript.exe 绝对路径。")
        return str(path)
    found = shutil.which("Rscript")
    if found:
        return found
    import winreg
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, r"SOFTWARE\R-core\R") as key:
                home, _ = winreg.QueryValueEx(key, "InstallPath")
        except OSError:
            continue
        executable = Path(home) / "bin" / "Rscript.exe"
        if executable.is_file():
            return str(executable)
    raise FileNotFoundError("找不到 Rscript。请安装 Windows 版 R 和 ggplot2，或配置 AUTOMATIC_ARCGIS_RSCRIPT。")


def render(result):
    destination = Path(result["folder"])
    script = Path(__file__).with_name("coverage_report.R")
    with TemporaryDirectory(prefix="r-report-", dir=destination) as scratch:
        staging = Path(scratch)
        shutil.copyfile(script, staging / "report.R")
        for key, name in (("category_summary", "categories.csv"), ("range_summary", "ranges.csv")):
            source = Path(result[key]).read_text(encoding="utf-8-sig")
            (staging / name).write_text(source, encoding="utf-8", newline="")
        process = subprocess.run(
            [find_rscript(), "--vanilla", "report.R"],
            cwd=staging, capture_output=True, encoding="utf-8", errors="replace",
            timeout=180, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if process.returncode == 20:
            raise RuntimeError("R 已找到，但缺少 ggplot2。请在 R 中运行 install.packages('ggplot2')。")
        if process.returncode:
            raise RuntimeError("R 图表生成失败：" + (process.stderr or process.stdout).strip()[-1200:])
        ranges = sorted(staging.glob("ranges-*.png"))
        categories = sorted(staging.glob("categories-*.png"))
        versions = staging / "r-session.txt"
        generated = [*ranges, *categories, versions]
        if not ranges or not categories or not all(path.is_file() and path.stat().st_size for path in generated):
            raise RuntimeError("R 未生成完整的统计图和版本记录。")
        report = destination / "r-report"
        report.mkdir()
        for path in generated:
            shutil.copyfile(path, report / path.name)
    return {
        "category_charts": [str(report / path.name) for path in categories],
        "range_charts": [str(report / path.name) for path in ranges],
        "session_info": str(report / versions.name),
    }
