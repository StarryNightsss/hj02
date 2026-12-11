"""把生成的图保存到本地：远程结果会过期，图本身才是实验证据。"""

import os
import shutil

from .errors import classify

TIMEOUT = 60


def as_image_ref(value):
    """Encode an explicitly selected local artifact for vision/image APIs."""
    import base64
    import mimetypes
    from pathlib import Path
    path = Path(value)
    try:
        local = path.is_file()
    except OSError:
        local = False
    if not local:
        return value
    mime = mimetypes.guess_type(str(path))[0]
    if mime not in ("image/png", "image/jpeg", "image/webp"):
        raise ValueError("Unsupported local image format")
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def _fetch(url, dest):
    import requests
    resp = requests.get(url, timeout=TIMEOUT, stream=True)
    resp.raise_for_status()
    with open(dest, "wb") as f:
        for chunk in resp.iter_content(1 << 15):
            f.write(chunk)


def save(url, dest_dir, stem, retries=2):
    """下载到 dest_dir/stem.<ext>，返回本地路径；失败返回空串。"""
    if not url:
        return ""
    os.makedirs(dest_dir, exist_ok=True)
    from pathlib import Path
    try:
        local = Path(url).is_file()
    except (OSError, ValueError):
        local = False
    if local:
        dest = os.path.join(dest_dir, stem + Path(url).suffix)
        if Path(url).resolve() != Path(dest).resolve():
            shutil.copyfile(url, dest)
        return dest
    if url.startswith("data:image/"):
        import base64
        head, encoded = url.split(",", 1)
        extensions = {"data:image/png;base64": ".png", "data:image/jpeg;base64": ".jpeg", "data:image/webp;base64": ".webp"}
        if head not in extensions:
            return ""
        dest = os.path.join(dest_dir, stem + extensions[head])
        with open(dest, "wb") as f:
            f.write(base64.b64decode(encoded, validate=True))
        return dest
    if url.startswith("file://"):
        src = url[len("file://"):]
        if os.path.exists(src):
            dest = os.path.join(dest_dir, stem + os.path.splitext(src)[1])
            shutil.copyfile(src, dest)
            return dest
        return ""
    ext = ".png" if url.lower().split("?")[0].endswith(".png") else ".jpeg"
    dest = os.path.join(dest_dir, stem + ext)
    for attempt in range(retries + 1):
        try:
            _fetch(url, dest)
            return dest
        except Exception as e:
            if not classify(e, "image").retryable or attempt >= retries:
                return ""
    return ""


def mirror(url, run_dir, stem, base_dir="images"):
    """保存到 run 目录下的 images/ 或 final/，返回相对路径。"""
    path = save(url, os.path.join(run_dir, base_dir), stem)
    if not path:
        return ""
    return os.path.relpath(path, run_dir).replace("\\", "/")
