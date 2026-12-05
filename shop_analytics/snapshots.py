import hashlib
from .config import PROJECT_DIR, SOURCE_DIR, SUPPLEMENT_FILE

"""
快照过期检查，避免修改成本或推广数据后，网页可能仍显示旧CSV中的余额
本次不改变计算公式，只增加一个校验：生成结果时的输入文件，与现在是否一致。

file_hash() 可以理解为文件内容的“指纹”。新增、删除、改名或修改纳入检查的文件，都会改变签名。
"""
def file_hash(path) -> str:
    """参数path：一个文件的Path对象；返回文件内容的SHA-256摘要。"""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def input_signature() -> dict:
    """无参数。返回{项目内相对路径: 文件内容摘要}，不是DataFrame。"""
    if not SOURCE_DIR.is_dir():
        raise FileNotFoundError("源数据目录不存在")
    files = [
        path for path in SOURCE_DIR.rglob("*.xlsx")
        if not path.name.startswith("~$")
    ]
    files += [SUPPLEMENT_FILE, PROJECT_DIR / "main.py"]
    files += list((PROJECT_DIR / "shop_analytics").rglob("*.py"))
    return {
        path.relative_to(PROJECT_DIR).as_posix(): file_hash(path)
        for path in sorted(set(files))
    }