"""絵を描かせる先。環境変数 KESHIN2D_DRAW で選ぶ: codex（既定。Codex CLI）/ openai（OpenAI の画像 API）。
pipeline.py・hairdraw.py・handdraw.py が、同じ呼び方で使う。

openai で使う環境変数: OPENAI_API_KEY（必須）、KESHIN2D_OPENAI_MODEL（省略で gpt-image-2.6-sunburst）、
OPENAI_BASE_URL（省略で https://api.openai.com/v1）"""
import base64, json, os, re, socket, subprocess, sys, urllib.error, urllib.request

import kenv

MODEL = "gpt-image-2.6-sunburst"


def backend():
    b = os.environ.get("KESHIN2D_DRAW") or "codex"
    if b not in ("codex", "openai"):
        sys.exit("KESHIN2D_DRAW は codex か openai にしてください: " + b)
    return b


def require():
    """描く準備ができているかを確かめる。codex なら実行ファイル、openai なら None を返す（足りなければ、ここで止まる）"""
    if backend() == "openai":
        if not os.environ.get("OPENAI_API_KEY"):
            sys.exit("環境変数 OPENAI_API_KEY に、OpenAI の API キーを設定してください。")
        return None
    exe = kenv.codex_exe()
    if not exe:
        sys.exit("Codex CLI が見つかりません。環境変数 CODEX_EXE に codex の実行ファイルを指定してください。")
    return exe


def generate(exe, job, names, out, prompt, timeout):
    """job の中の <名前>.png を見本に渡して描かせ、job/<out>.png に保存させる。記録は job/out.txt。戻り値は、打ち切りや失敗の注記（無ければ空）"""
    log_path = os.path.join(job, "out.txt")
    if exe is None:
        return _openai(job, names, out, prompt, timeout, log_path)
    args = []
    for n in names:
        args += ["-i", n + ".png"]
    try:
        with open(log_path, "wb") as log:
            subprocess.run([exe, "exec", "--skip-git-repo-check", "-s", "workspace-write", "-C", job] + args + ["-"],
                           input=prompt.encode("utf-8"), stdout=log, stderr=subprocess.STDOUT, cwd=job, timeout=timeout)
    except subprocess.TimeoutExpired:
        return "（%d 秒で打ち切り）" % timeout
    return ""


def _options(prompt):
    """大きさと背景は、指示文の言葉に合わせる（決まらないときは API に任せる）"""
    sizes = {w + "x" + h for w, h in re.findall(r"(1024|1536)\s*[×x]\s*(1024|1536)", prompt)}
    clear = re.search(r"背景は、?(本当の)?透過(?!にしない)", prompt)
    return {"size": sizes.pop() if len(sizes) == 1 else "auto", "background": "transparent" if clear else "auto"}


def _openai(job, names, out, prompt, timeout, log_path):
    order = "、".join("%d 枚目 = %s.png" % (i, n) for i, n in enumerate(names, 1))
    images = []
    for n in names:
        with open(os.path.join(job, n + ".png"), "rb") as f:
            images.append({"image_url": "data:image/png;base64," + base64.b64encode(f.read()).decode()})
    body = {"model": os.environ.get("KESHIN2D_OPENAI_MODEL") or MODEL, "images": images, "output_format": "png",
            "prompt": "添付の画像は順に: %s\n\n%s" % (order, prompt), **_options(prompt)}
    url = (os.environ.get("OPENAI_BASE_URL") or "https://api.openai.com/v1").rstrip("/") + "/images/edits"
    req = urllib.request.Request(url, json.dumps(body).encode("utf-8"),
                                 {"Authorization": "Bearer " + os.environ["OPENAI_API_KEY"], "Content-Type": "application/json"})
    note = log = ""
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            res = json.load(r)
        with open(os.path.join(job, out + ".png"), "wb") as f:
            f.write(base64.b64decode(res["data"][0]["b64_json"]))
        log = "model=%s size=%s background=%s usage=%s" % (body["model"], body["size"], body["background"], res.get("usage"))
    except urllib.error.HTTPError as e:
        note = "（API エラー %d）" % e.code
        log = e.read().decode("utf-8", "replace")
    except (socket.timeout, TimeoutError):
        note = "（%d 秒で打ち切り）" % timeout
    except (OSError, ValueError, KeyError, IndexError) as e:
        note = "（API の呼び出しに失敗）"
        log = repr(e)
    with open(log_path, "w", encoding="utf-8") as f:
        f.write(note + log + "\n")
    return note
