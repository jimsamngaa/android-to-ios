"""converter.py —— 三个本领：
1. analyze_image()：把安卓截图交给 Claude 看，得到 JSON 清单
2. to_swiftui()：JSON 清单 -> SwiftUI 代码
3. render_png()：JSON 清单 -> iOS 风格的界面图片
"""
import base64
import io
import json
import os
import urllib.error
import urllib.request
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

TYPES = ("title", "text", "textfield", "button", "toggle", "listitem")
ROW_TYPES = ("textfield", "toggle", "listitem")  # 这三种会合并成一个白色圆角分组
MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5-5")
API_URL = "https://api.anthropic.com/v1/messages"
PROMPT = (
    "这是一张安卓手机截图。请按从上到下的顺序识别界面上的元素，只输出 JSON，不要输出任何其他文字。\n"
    '格式：{"page": "页面名字", "items": [{"type": "类型", "text": "文字"}]}\n'
    "type 只能是这六种之一：title=页面大标题（最多一个）；text=普通说明文字；"
    "textfield=输入框（text 填输入框里的提示文字或标签）；button=按钮；"
    "toggle=开关（text 填开关旁边的文字）；listitem=列表里的一行（text 填这一行的文字）。\n"
    "忽略手机顶部状态栏（时间、电量、信号）和底部的系统导航按钮。文字请照截图原文抄写，不要翻译。"
)


class AnalyzeError(Exception):
    """识别失败。信息会原样显示在网页上。"""


def normalize(data):
    """把任何输入整理成干净的 {"page": ..., "items": [...]}。"""
    if not isinstance(data, dict):
        data = {}
    page = str(data.get("page") or "页面").strip()[:40] or "页面"
    items = []
    for it in (data.get("items") or [])[:40]:
        if isinstance(it, dict):
            kind = it.get("type") if it.get("type") in TYPES else "text"
            items.append({"type": kind, "text": str(it.get("text") or "").strip()[:80]})
    return {"page": page, "items": items}


def _groups(items):
    """连续的输入框/开关/列表项合成一组；其余各自一块。"""
    out = []
    for it in items:
        if it["type"] in ROW_TYPES:
            if out and out[-1][0] == "group":
                out[-1][1].append(it)
            else:
                out.append(("group", [it]))
        else:
            out.append((it["type"], it))
    return out


# ---------------- 第 2 步：识别截图 ----------------
def analyze_image(path):
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not key:
        raise AnalyzeError("还没有设置密钥（ANTHROPIC_API_KEY），请看 README 第三步。没有密钥也可以先点“载入示例”试试。")
    try:
        img = Image.open(path).convert("RGB")
    except OSError:
        raise AnalyzeError("这个文件不是有效的图片，请换一张。")
    img.thumbnail((1568, 1568))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=88)
    body = json.dumps({
        "model": MODEL,
        "max_tokens": 2000,
        "messages": [{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                         "data": base64.b64encode(buf.getvalue()).decode()}},
            {"type": "text", "text": PROMPT},
        ]}],
    }).encode("utf-8")
    req = urllib.request.Request(API_URL, data=body, method="POST", headers={
        "content-type": "application/json", "x-api-key": key, "anthropic-version": "2023-06-01"})
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            reply = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")
        if "credit balance" in detail:
            raise AnalyzeError("账户余额不足，请到 console.anthropic.com 充值后再试。")
        raise AnalyzeError({
            401: "密钥不对，请检查 ANTHROPIC_API_KEY 有没有复制完整。",
            403: "被拒绝访问（403）：密钥没有权限，或当前网络所在地区不被支持。",
            404: "找不到这个模型，请看 README 常见问题里的“换模型”。",
            429: "请求太频繁，或额度用完了，过一会儿再试。",
        }.get(e.code, "识别失败（错误码 %d），请稍后再试。" % e.code))
    except (urllib.error.URLError, TimeoutError):
        raise AnalyzeError("连不上 Claude 服务器，请检查网络；平时靠代理上网的话，先打开代理。")
    text = "".join(b.get("text", "") for b in reply.get("content", []) if b.get("type") == "text")
    try:
        return normalize(json.loads(text[text.find("{"):text.rfind("}") + 1]))
    except ValueError:
        raise AnalyzeError("这次没识别成功（返回的内容不是清单），请再点一次“识别”。")


# ---------------- 第 3 步：生成 SwiftUI 代码 ----------------
def _q(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ") + '"'


def to_swiftui(data):
    data = normalize(data)
    title = next((i["text"] for i in data["items"] if i["type"] == "title"), data["page"])
    states, blocks, nf, nt = [], [], 0, 0
    for kind, part in _groups(data["items"]):
        if kind == "title":
            continue
        if kind == "text":
            blocks.append(["Section {", "    Text(%s)" % _q(part["text"]), "        .font(.subheadline)",
                           "        .foregroundColor(.secondary)", "        .listRowBackground(Color.clear)", "}"])
        elif kind == "button":
            blocks.append(["Section {", "    Button(action: {}) {", "        Text(%s)" % _q(part["text"]),
                           "            .frame(maxWidth: .infinity)", "    }", "    .buttonStyle(.borderedProminent)",
                           "    .controlSize(.large)", "    .listRowBackground(Color.clear)", "}"])
        else:
            rows = []
            for it in part:
                if it["type"] == "textfield":
                    nf += 1
                    states.append('@State private var field%d = ""' % nf)
                    rows.append("    TextField(%s, text: $field%d)" % (_q(it["text"]), nf))
                elif it["type"] == "toggle":
                    nt += 1
                    states.append("@State private var toggle%d = true" % nt)
                    rows.append("    Toggle(%s, isOn: $toggle%d)" % (_q(it["text"]), nt))
                else:
                    rows += ["    HStack {", "        Text(%s)" % _q(it["text"]), "        Spacer()",
                             '        Image(systemName: "chevron.right")', "            .foregroundColor(.secondary)",
                             "    }"]
            blocks.append(["Section {"] + rows + ["}"])
    lines = ["import SwiftUI", "", "struct ContentView: View {"]
    lines += ["    " + s for s in states]
    if states:
        lines.append("")
    lines += ["    var body: some View {", "        NavigationStack {", "            List {"]
    for n, block in enumerate(blocks):
        if n:
            lines.append("")
        lines += ["                " + l for l in block]
    lines += ["            }", "            .listStyle(.insetGrouped)", "            .navigationTitle(%s)" % _q(title),
              "        }", "    }", "}", ""]
    return "\n".join(lines)


# ---------------- 第 4 步：画 iOS 风格界面图片 ----------------
S = 4  # 先放大 4 倍来画，最后缩小，边缘更平滑


@lru_cache(maxsize=None)
def _font(size, bold):
    names = (["msyhbd.ttc", "segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"] if bold
             else ["msyh.ttc", "segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"])
    for name in names:  # 优先用 Windows 自带的微软雅黑，中英文都好看
        try:
            return ImageFont.truetype(name, size * S)
        except OSError:
            continue
    return ImageFont.load_default(size * S)


def render_png(data, path):
    data = normalize(data)
    img = Image.new("RGB", (390 * S, 844 * S), (242, 242, 247))
    d = ImageDraw.Draw(img)
    BLACK, GRAY, HINT, WHITE = (0, 0, 0), (108, 108, 112), (196, 196, 199), (255, 255, 255)

    def box(x0, y0, x1, y1, r, fill):
        d.rounded_rectangle([int(x0 * S), int(y0 * S), int(x1 * S), int(y1 * S)], radius=int(r * S), fill=fill)

    def text(x, y, s, size, fill, bold=False, anchor="lm"):
        d.text((x * S, y * S), s, font=_font(size, bold), fill=fill, anchor=anchor)

    def width(s, size, bold=False):
        return d.textlength(s, font=_font(size, bold)) / S

    def fit(s, size, maxw, bold=False):  # 太长就截断，后面加“…”
        if width(s, size, bold) <= maxw:
            return s
        while s and width(s + "…", size, bold) > maxw:
            s = s[:-1]
        return s + "…"

    def wrap(s, size, maxw):  # 按宽度自动换行
        lines, cur = [], ""
        for ch in s:
            if cur and width(cur + ch, size) > maxw:
                lines.append(cur)
                cur = ch
            else:
                cur += ch
        return lines + [cur] if cur else lines

    y = 62
    title = next((i["text"] for i in data["items"] if i["type"] == "title"), data["page"])
    text(20, y + 20, fit(title, 34, 350, True), 34, BLACK, True)  # iOS 大标题
    y += 58
    for kind, part in _groups(data["items"]):
        if kind == "title":
            continue
        if kind == "text":
            for line in wrap(part["text"], 15, 350):
                text(20, y + 10, line, 15, GRAY)
                y += 20
            y += 12
        elif kind == "button":
            box(16, y, 374, y + 50, 14, (0, 122, 255))
            text(195, y + 25, fit(part["text"], 17, 330, True), 17, WHITE, True, "mm")
            y += 68
        else:
            box(16, y, 374, y + 46 * len(part), 12, WHITE)
            for n, it in enumerate(part):
                cy = y + 46 * n + 23
                if n:
                    d.line([(32 * S, (cy - 23) * S), (374 * S, (cy - 23) * S)], fill=(222, 222, 226), width=S // 2)
                if it["type"] == "textfield":
                    text(32, cy, fit(it["text"], 17, 320), 17, HINT)
                elif it["type"] == "toggle":
                    text(32, cy, fit(it["text"], 17, 250), 17, BLACK)
                    box(310, cy - 15.5, 361, cy + 15.5, 15.5, (52, 199, 89))
                    d.ellipse([int(332 * S), int((cy - 13.5) * S), int(359 * S), int((cy + 13.5) * S)], fill=WHITE)
                else:
                    text(32, cy, fit(it["text"], 17, 300), 17, BLACK)
                    d.line([(354 * S, (cy - 5) * S), (359 * S, cy * S), (354 * S, (cy + 5) * S)],
                           fill=HINT, width=int(2.2 * S), joint="curve")
            y += 46 * len(part) + 18
    # 手机外观：时间、信号、电量、灵动岛、底部横条（最后画，盖在内容上面）
    text(40, 30, "9:41", 16, BLACK, True)
    for i in range(4):
        box(296 + i * 5, 35 - (4 + 2 * i), 299 + i * 5, 35, 1, BLACK)
    box(326, 24, 350, 35, 3, BLACK)
    box(135, 11, 255, 45, 17, BLACK)
    box(128, 831, 262, 836, 2, BLACK)
    img.resize((780, 1688), Image.Resampling.LANCZOS).save(path, "PNG")
