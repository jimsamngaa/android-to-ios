"""app.py —— 网站的“门卫”：接收请求，调用 converter.py，把结果交还给网页。"""
import json
import os
import threading
import time
import webbrowser

from flask import Flask, jsonify, render_template, request, send_from_directory

import converter

BASE = os.path.dirname(os.path.abspath(__file__))
UPLOADS = os.path.join(BASE, "uploads")
OUTPUTS = os.path.join(BASE, "outputs")
os.makedirs(UPLOADS, exist_ok=True)
os.makedirs(OUTPUTS, exist_ok=True)
converter.load_env(os.path.join(BASE, ".env"))  # AI 密钥放在 .env 里（可选）

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024  # 上传最大 20 MB
IMAGES = (".png", ".jpg", ".jpeg")
OUTPUT_FILES = {"ios-screenshot.png", "ContentView.swift", "page.json"}


def fail(message, code=400):
    return jsonify({"error": message}), code


@app.errorhandler(converter.AppError)
def app_error(e):
    return fail(str(e))


@app.errorhandler(413)
def too_big(_):
    return fail("文件太大了（超过 20 MB），请换一个小一点的。", 413)


def new_name(ext):
    return time.strftime("%Y%m%d-%H%M%S-") + os.urandom(2).hex() + ext


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/status")
def status():
    return jsonify({"ai": converter.ai_ready(), "u2": converter.u2_ready()})


def result(data, notes, image_name=None):
    return jsonify({"data": data, "notes": notes, "image_url": "/uploads/" + image_name if image_name else None})


@app.route("/api/from-files", methods=["POST"])
def from_files():
    """选了 XML：规则转换（不用 AI）。只有截图：才用 AI（情况 1）。"""
    xml_path = shot_path = None
    for f in request.files.getlist("files"):
        ext = os.path.splitext(f.filename or "")[1].lower()
        if ext == ".xml" or ext in IMAGES:
            path = os.path.join(UPLOADS, new_name(ext))
            f.save(path)
            if ext == ".xml":
                xml_path = path
            else:
                shot_path = path
    shot_name = os.path.basename(shot_path) if shot_path else None
    if xml_path:
        with open(xml_path, "rb") as fh:
            data, notes = converter.tree_to_json(fh.read())
        return result(data, notes, shot_name)
    if shot_path:
        data = converter.ai_screenshot(shot_path)
        return result(data, ["只有截图、没有 UI 树，这一步用了 AI。黄色是 AI 给的，请人工确认。"], shot_name)
    return fail("请选择 UI 树 XML 文件，或者 PNG/JPG 截图。")


@app.route("/api/from-device", methods=["POST"])
def from_device():
    xml, shot = converter.dump_device()
    name = new_name(".png")
    shot.save(os.path.join(UPLOADS, name))
    with open(os.path.join(UPLOADS, name[:-4] + ".xml"), "w", encoding="utf-8") as fh:
        fh.write(xml)
    data, notes = converter.tree_to_json(xml)
    return result(data, notes, name)


@app.route("/api/from-sample", methods=["POST"])
def from_sample():
    data, notes = converter.tree_to_json(converter.SAMPLE_XML)
    return result(data, notes)


@app.route("/api/ai/classify", methods=["POST"])
def ai_classify():
    return jsonify({"data": converter.ai_classify(request.get_json(silent=True))})


@app.route("/api/ai/tweak", methods=["POST"])
def ai_tweak():
    body = request.get_json(silent=True) or {}
    return jsonify({"data": converter.ai_tweak(body.get("data"), body.get("instruction"))})


@app.route("/api/generate", methods=["POST"])
def generate():
    """规则：JSON 清单 -> SwiftUI 代码 + iOS 风格图片，存进 outputs/。"""
    data = converter.normalize(request.get_json(silent=True))
    code = converter.to_swiftui(data)
    converter.render_png(data, os.path.join(OUTPUTS, "ios-screenshot.png"))
    with open(os.path.join(OUTPUTS, "ContentView.swift"), "w", encoding="utf-8") as fh:
        fh.write(code)
    with open(os.path.join(OUTPUTS, "page.json"), "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    return jsonify({"data": data, "swift": code})


@app.route("/uploads/<name>")
def uploads(name):
    if os.path.splitext(name)[1].lower() not in IMAGES:
        return fail("没有这个文件。", 404)
    return send_from_directory(UPLOADS, name)


@app.route("/outputs/<name>")
def outputs(name):
    """显示或下载 outputs/ 里的结果（加 ?download=1 就是下载）。"""
    if name not in OUTPUT_FILES:
        return fail("没有这个文件。", 404)
    resp = send_from_directory(OUTPUTS, name, as_attachment=bool(request.args.get("download")))
    resp.headers["Cache-Control"] = "no-store"
    return resp


if __name__ == "__main__":
    url = "http://127.0.0.1:5000"
    print("已启动！请在浏览器打开：" + url)
    print("AI 补漏：" + ("已开启" if converter.ai_ready() else "未开启（不影响核心功能）"))
    print("用完后，关闭这个窗口，或按 Ctrl+C，就会停止。")
    threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    app.run(host="127.0.0.1", port=5000)
