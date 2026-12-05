from pathlib import Path

# 统一管理项目路径

# config.py 位于项目下的shop_analytics 文件夹中
PROJECT_DIR = Path(__file__).resolve().parent.parent

SOURCE_DIR = PROJECT_DIR / "源数据报表"
SUPPLEMENT_FILE = PROJECT_DIR / "补充资料.xlsx"
OUTPUT_DIR = PROJECT_DIR / "分析输出"
