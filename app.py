"""app.py —— 网站的“门卫”：接收上传的截图，调用 converter.py，把结果交还给网页。"""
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

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024  # 图片最大 10 MB
ALLOWED = {".png", ".jpg", ".jpeg"}
OUTPUT_FILES = {"ios-screenshot.png", "ContentView.swift", "page.json"}


def fail(message, code=400):
    return jsonify({"error": message}), code


@app.errorhandler(413)
def too_big(_):
    return fail("图片太大了（超过 10 MB），请换一张小一点的。", 413)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/analyze", methods=["POST"])
def analyze():
    """第 1、2 步：保存截图到 uploads/，识别成 JSON 清单。"""
    f = request.files.get("file")
    ext = os.path.splitext(f.filename or "")[1].lower() if f else ""
    if not f or ext not in ALLOWED:
        return fail("请上传 PNG 或 JPG 图片。")
    path = os.path.join(UPLOADS, time.strftime("%Y%m%d-%H%M%S") + ext)
    f.save(path)
    try:
        return jsonify({"data": converter.analyze_image(path)})
    except converter.AnalyzeError as e:
        return fail(str(e))


@app.route("/api/generate", methods=["POST"])
def generate():
    """第 3、4 步：根据 JSON 清单生成 SwiftUI 代码和 iOS 风格图片，存进 outputs/。"""
    data = converter.normalize(request.get_json(silent=True))
    code = converter.to_swiftui(data)
    converter.render_png(data, os.path.join(OUTPUTS, "ios-screenshot.png"))
    with open(os.path.join(OUTPUTS, "ContentView.swift"), "w", encoding="utf-8") as fh:
        fh.write(code)
    with open(os.path.join(OUTPUTS, "page.json"), "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    return jsonify({"data": data, "swift": code})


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
    print("用完后，关闭这个窗口，或按 Ctrl+C，就会停止。")
    threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    app.run(host="127.0.0.1", port=5000)
