"""converter.py —— 核心都在这个文件里。

规则部分（完全不用 AI，结果稳定、可预测）：
  tree_to_json()  安卓 UI 树 XML -> JSON 清单
  CLASS_MAP 等    安卓组件 -> iOS 组件的映射表
  to_swiftui()    JSON 清单 -> SwiftUI 代码（模板 + 规则）
  render_png()    JSON 清单 -> iOS 风格界面图片

AI 部分（可选，只在三种情况补漏，都以 ai_ 开头）：
  ai_screenshot() 只有截图、没有 UI 树时，看图识别
  ai_classify()   遇到映射表里没有的自定义组件时，猜它像 iOS 的哪种组件
  ai_tweak()      用一句话微调，或规则没覆盖的复杂布局
"""
import base64
import importlib.util
import io
import json
import os
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

TYPES = ("navbar", "title", "text", "textfield", "button", "toggle", "listitem", "tabbar", "unknown")
ROW_TYPES = ("textfield", "toggle", "listitem")  # 这三种会合并成一个白色圆角分组

# ===== 映射表：安卓组件类名 -> JSON 类型（再由 JSON 类型对应到 iOS 组件）=====
# navbar=Navigation Bar，tabbar=Tab Bar（TabView），button=Button(.borderedProminent)，
# toggle=Toggle，textfield=TextField，text=Text，list=List 里的行。想支持新组件，往这里加一行。
CLASS_MAP = {
    "Toolbar": "navbar", "MaterialToolbar": "navbar", "ActionBarContainer": "navbar",
    "BottomNavigationView": "tabbar", "NavigationBarView": "tabbar",
    "Button": "button", "AppCompatButton": "button", "MaterialButton": "button", "ImageButton": "button",
    "FloatingActionButton": "button", "ExtendedFloatingActionButton": "button",
    "EditText": "textfield", "AppCompatEditText": "textfield", "TextInputEditText": "textfield",
    "AutoCompleteTextView": "textfield",
    "Switch": "toggle", "SwitchCompat": "toggle", "SwitchMaterial": "toggle", "MaterialSwitch": "toggle",
    "ToggleButton": "toggle", "CheckBox": "toggle", "AppCompatCheckBox": "toggle", "MaterialCheckBox": "toggle",
    "TextView": "text", "AppCompatTextView": "text", "MaterialTextView": "text",
    "RecyclerView": "list", "ListView": "list",
}
# 纯布局容器：没有自己的内容，继续往里找
LAYOUTS = {"FrameLayout", "LinearLayout", "RelativeLayout", "ConstraintLayout", "ViewGroup", "CoordinatorLayout",
           "AppBarLayout", "CardView", "MaterialCardView", "ScrollView", "NestedScrollView", "HorizontalScrollView",
           "ViewPager", "TableLayout", "TableRow", "GridLayout", "DrawerLayout", "LinearLayoutCompat",
           "SwipeRefreshLayout"}
SKIP = {"ImageView", "ProgressBar"}  # 第一版不处理图片
# 底部标签栏的图标：标签文字里含有左边的词，就用右边的 iOS 系统图标
TAB_ICONS = (("首页", "house"), ("home", "house"), ("搜索", "magnifyingglass"), ("search", "magnifyingglass"),
             ("发现", "safari"), ("消息", "message"), ("message", "message"), ("购物", "cart"), ("cart", "cart"),
             ("我的", "person"), ("profile", "person"), ("account", "person"), ("设置", "gearshape"),
             ("setting", "gearshape"))


class AppError(Exception):
    """出错时抛出。信息会原样显示在网页上。"""


def load_env(path):
    """读取 .env 文件里的“名字=值”，放进环境变量。已经设置过的不覆盖。密钥只放在 .env 里，不写进代码。"""
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8-sig", errors="ignore") as fh:
        for line in fh:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def _one_line(s):
    """多行文字（有换行、制表符）会让画图出错，统一压成一行。"""
    return re.sub(r"\s+", " ", str(s or "")).strip()


def normalize(data):
    """把任何输入整理成干净的 {"page": ..., "items": [...]}，不认识的字段会被丢掉。"""
    if not isinstance(data, dict):
        data = {}
    items = []
    for it in (data.get("items") or [])[:40]:
        if not isinstance(it, dict):
            continue
        kind = it.get("type") if it.get("type") in TYPES else "text"
        out = {"type": kind, "text": _one_line(it.get("text"))[:120 if kind == "tabbar" else 80]}
        if it.get("src") in ("tree", "ai"):
            out["src"] = it["src"]  # 记下这一项是规则（tree）还是 AI 给的
        if kind == "navbar" and it.get("back"):
            out["back"] = True
        if kind == "tabbar" and isinstance(it.get("sel"), int) and it["sel"] >= 0:
            out["sel"] = it["sel"]
        if kind == "unknown" and it.get("cls"):
            out["cls"] = str(it["cls"])[:60]
        if kind == "button":
            if isinstance(it.get("radius"), (int, float)) and 0 <= it["radius"] <= 40:
                out["radius"] = int(it["radius"])
            if re.fullmatch(r"#[0-9a-fA-F]{6}", str(it.get("color") or "")):
                out["color"] = it["color"]
        items.append(out)
    return {"page": _one_line(data.get("page"))[:40] or "页面", "items": items}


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


# ================= 规则 1：拿安卓界面（UI 树） =================
def u2_ready():
    return importlib.util.find_spec("uiautomator2") is not None


def dump_device():
    """用 uiautomator2 从已连接的手机读取当前界面：返回 (UI 树 XML 文本, 截图)。纯工具取数据，不用 AI。"""
    try:
        import uiautomator2 as u2
    except ImportError:
        raise AppError("还没有安装 uiautomator2。请看 README 的“用手机直接读取”，或改用“选文件”或“载入示例”。")
    try:
        d = u2.connect()
        return d.dump_hierarchy(), d.screenshot()
    except Exception as e:
        raise AppError("连不上手机：请确认只连了一台手机、已打开 USB 调试，并在手机上点了“允许”。（详细信息：%s）" % str(e)[:150])


# ================= 规则 2：UI 树 -> JSON =================
def _short(n):
    return (n.get("class") or "").split(".")[-1]


def _bounds(n):
    v = [int(x) for x in re.findall(r"\d+", n.get("bounds") or "")][:4]
    return v if len(v) == 4 else [0, 0, 0, 0]


def _area(n):
    l, t, r, b = _bounds(n)
    return max(r - l, 0) * max(b - t, 0)


def _label(n):
    return (n.get("text") or n.get("hint") or n.get("content-desc") or "").strip()


def _texts(n):
    return [t for t in (_label(x) for x in n.iter("node")) if t]


def tree_to_json(xml_text):
    """安卓 UI 树 XML -> (JSON 清单, 提示列表)。全部是规则，不用 AI。"""
    try:
        root = ET.fromstring(xml_text.encode("utf-8") if isinstance(xml_text, str) else xml_text)
    except ET.ParseError:
        raise AppError("这个 XML 读不懂。请确认它是 uiautomator 导出的界面文件（里面有很多 <node ...>）。")
    nodes = list(root.iter("node"))
    if not nodes:
        raise AppError("XML 里没有找到界面元素（<node>）。")
    # 手机可能同时有好几个窗口（状态栏、键盘、悬浮窗……）：只取最大的那个应用窗口，不再只看第一个
    windows = (root.findall("node") if root.tag == "hierarchy" else [root]) or [nodes[0]]
    windows = [w for w in windows if w.get("package") not in ("com.android.systemui", "com.github.uiautomator")] or windows
    main = max(windows, key=_area)
    W, H = _bounds(main)[2] or 1080, _bounds(main)[3] or 2400
    found = []

    def emit(n, kind, text, **extra):
        l, t, r, b = _bounds(n)
        found.append(dict(type=kind, text=text, src="tree", _y=(t + b) / 2, _x=l, **extra))

    def visit(n):
        l, t, r, b = _bounds(n)
        if n.get("package") == "com.android.systemui" or n.get("displayed") == "false" or r <= l or b <= t:
            return  # 手机自己的状态栏/导航条、看不见的、没有大小的，都跳过
        name = _short(n)
        kind = CLASS_MAP.get(name)
        if kind == "navbar":  # 安卓顶部栏 -> iOS Navigation Bar
            back = any(re.search(r"navigate up|back|返回", c.get("content-desc") or "", re.I) for c in n.iter("node"))
            title = next((_label(c) for c in n.iter("node") if CLASS_MAP.get(_short(c)) == "text" and _label(c)), "")
            emit(n, "navbar", title, **({"back": True} if back else {}))
        elif kind == "tabbar":  # 安卓底部导航 -> iOS Tab Bar
            tabs, sel = [], 0
            for c in n.iter("node"):
                label = next(iter(_texts(c)), "") if c.get("clickable") == "true" else ""
                if label:
                    if any(x.get("selected") == "true" or x.get("checked") == "true" for x in c.iter("node")):
                        sel = len(tabs)
                    tabs.append(label)
            emit(n, "tabbar", "|".join(tabs or dict.fromkeys(_texts(n))), sel=sel)
        elif kind == "list":  # 列表：每个直接子节点是一行；带开关的行是 toggle
            for row in n:
                label = next(iter(_texts(row)), "")
                if label:
                    has_switch = any(CLASS_MAP.get(_short(x)) == "toggle" for x in row.iter("node"))
                    emit(row, "toggle" if has_switch else "listitem", label)
        elif kind in ("textfield", "toggle"):
            emit(n, kind, _label(n))
        elif kind == "button":  # Material 按钮等 -> iOS 按钮
            text = _label(n) or next(iter(_texts(n)), "")
            if text:
                emit(n, "button", text)
        elif kind == "text":  # 又宽又能点的文字当按钮，其余当文字
            text = _label(n)
            if text:
                emit(n, "button" if n.get("clickable") == "true" and (r - l) >= W * 0.4 else "text", text)
        elif name in SKIP:
            pass
        elif _label(n) and name not in LAYOUTS:  # 映射表里没有的自定义组件
            emit(n, "unknown", _label(n), cls=name)
        else:  # 普通布局容器：继续往里找
            for c in n:
                visit(c)

    visit(main)
    found.sort(key=lambda it: (it["_y"], it["_x"]))  # 按从上到下排
    items = []
    for it in found:  # 开关前面紧挨着的文字，是开关的名字
        if it["type"] == "toggle" and not it["text"] and items and items[-1]["type"] == "text":
            it["text"] = items.pop()["text"]
        items.append(it)
    first = next((it for it in items if it["type"] == "text"), None)  # 屏幕上方 35% 里的第一段文字当大标题
    if first and first["_y"] < H * 0.35:
        first["type"] = "title"
    for it in items:
        it.pop("_y")
        it.pop("_x")
    if not items:
        raise AppError("没有从这个 UI 树里找到可以转换的元素（游戏或网页画面通常拿不到）。可以改用“只上传截图”，让 AI 来识别。")
    page = next((it["text"] for it in items if it["type"] == "navbar" and it["text"]), "") or \
        next((it["text"] for it in items if it["type"] == "title"), "") or "页面"
    notes = ["规则转换完成：共 %d 项，没有用 AI。" % len(items)]
    unknown = sum(1 for it in items if it["type"] == "unknown")
    if unknown:
        notes.append("有 %d 个组件规则表里没有，先按文字处理（红色）；可以手动改类型，或点“用 AI 猜未知组件”。" % unknown)
    return normalize({"page": page, "items": items}), notes


# ================= AI（可选）：只在三种情况补漏 =================
def ai_ready():
    return bool(os.environ.get("ANTHROPIC_API_KEY", "").strip())


def _claude(content, max_tokens=2000):
    """AI 的唯一出口。密钥只从环境变量读（.env 文件会被读进环境变量），代码里没有密钥。"""
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not key:
        raise AppError("没有配置 AI 密钥。核心功能不需要它；想用 AI 补漏，请看 README 的“可选：开启 AI 补漏”。")
    body = json.dumps({"model": os.environ.get("ANTHROPIC_MODEL") or "claude-sonnet-5-5", "max_tokens": max_tokens,
                       "messages": [{"role": "user", "content": content}]}).encode("utf-8")
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=body, method="POST", headers={
        "content-type": "application/json", "x-api-key": key, "anthropic-version": "2023-06-01"})
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            reply = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if "credit balance" in e.read().decode("utf-8", "replace"):
            raise AppError("AI 账户余额不足，请到 console.anthropic.com 充值后再试。")
        raise AppError({
            401: "AI 密钥不对，请检查 .env 里的 ANTHROPIC_API_KEY 有没有复制完整。",
            403: "AI 被拒绝访问（403）：密钥没有权限，或当前网络所在地区不被支持。",
            404: "找不到这个 AI 模型，请看 README 常见问题里的“换模型”。",
            429: "AI 请求太频繁，或额度用完了，过一会儿再试。",
        }.get(e.code, "AI 调用失败（错误码 %d），请稍后再试。" % e.code))
    except (urllib.error.URLError, TimeoutError):
        raise AppError("连不上 AI 服务器，请检查网络；平时靠代理上网的话，先打开代理。")
    return "".join(b.get("text", "") for b in reply.get("content", []) if b.get("type") == "text")


def _json_in(text):
    try:
        return json.loads(text[text.find("{"):text.rfind("}") + 1])
    except ValueError:
        raise AppError("AI 这次返回的内容读不懂，请再试一次。")


SHOT_PROMPT = (
    "这是一张安卓手机截图。请按从上到下的顺序识别界面上的元素，只输出 JSON，不要输出任何其他文字。\n"
    '格式：{"page": "页面名字", "items": [{"type": "类型", "text": "文字"}]}\n'
    "type 只能是这几种之一：navbar=顶部栏（text 填顶部栏标题）；title=页面里的大标题（最多一个）；text=普通说明文字；"
    "textfield=输入框（text 填提示文字或标签）；button=按钮；toggle=开关（text 填开关旁边的文字）；"
    "listitem=列表里的一行（text 填这一行的文字）；tabbar=底部导航栏（text 把各标签用 | 隔开，如 首页|发现|我的）。\n"
    "忽略手机顶部状态栏（时间、电量、信号）和底部的系统导航按钮。文字请照截图原文抄写，不要翻译。"
)


def ai_screenshot(path):
    """AI 情况 1：只有截图、没有 UI 树。截图没有层级信息，才需要 AI 看图认字、认组件。"""
    try:
        img = Image.open(path).convert("RGB")
    except OSError:
        raise AppError("这个文件不是有效的图片，请换一张。")
    img.thumbnail((1568, 1568))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=88)
    data = _json_in(_claude([
        {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                     "data": base64.b64encode(buf.getvalue()).decode()}},
        {"type": "text", "text": SHOT_PROMPT}]))
    for it in data.get("items") or []:
        if isinstance(it, dict):
            it["src"] = "ai"
    data = normalize(data)
    if not data["items"]:
        raise AppError("AI 没有从这张截图里识别出任何元素。请换一张更清晰的截图，或再点一次“开始转换”。")
    return data


def ai_classify(data):
    """AI 情况 2：规则表里没见过的自定义组件，让 AI 猜它更像 iOS 的哪种组件。"""
    data = normalize(data)
    todo = {str(i): it for i, it in enumerate(data["items"]) if it["type"] == "unknown"}
    if not todo:
        raise AppError("没有“未识别”的组件，不需要 AI。")
    allowed = [t for t in TYPES if t not in ("unknown", "navbar", "tabbar")]
    lines = "\n".join("%s: 安卓类名=%s，文字=%s" % (i, it.get("cls", ""), it["text"]) for i, it in todo.items())
    reply = _json_in(_claude([{"type": "text", "text": (
        "下面是安卓界面里“规则表”没见过的自定义组件。请猜每个更像 iOS 的哪种组件，只能从 %s 里选一个。"
        '只输出 JSON，形如 {"3": "button"}。\n%s' % (", ".join(allowed), lines))}], 500))
    for i, kind in reply.items():
        if i in todo and kind in allowed:
            todo[i].update(type=kind, src="ai")
    return data


def ai_tweak(data, instruction):
    """AI 情况 3：用一句话微调（如“把按钮改得再圆一点”），或规则没覆盖的复杂布局。"""
    data = normalize(data)
    instruction = (instruction or "").strip()[:200]
    if not instruction:
        raise AppError("请先写一句要怎么改。")
    prompt = ("下面是界面的 JSON 清单。请按用户的要求修改它，只输出修改后的完整 JSON，不要其他文字。\n"
              "每项可用字段：type（%s）、text；button 还可以有 radius（圆角，0 到 40 的整数）和 color（#RRGGBB）；"
              "navbar 可以有 back（true/false）；tabbar 的 text 用 | 隔开各标签，sel 是选中第几个（从 0 开始）。"
              "不要发明其他字段。\n用户要求：%s\nJSON：%s") % (
        ", ".join(TYPES), instruction, json.dumps(data, ensure_ascii=False))
    new = normalize(_json_in(_claude([{"type": "text", "text": prompt}], 3000)))
    if not new["items"]:
        raise AppError("AI 返回了空清单，已保留原来的内容。请换个说法再试。")
    old = [{k: v for k, v in it.items() if k != "src"} for it in data["items"]]
    for it in new["items"]:  # 被 AI 改过或新加的项，标上 ai，提醒人工确认
        if {k: v for k, v in it.items() if k != "src"} not in old:
            it["src"] = "ai"
    return new


# ================= 规则 3：JSON -> SwiftUI（模板 + 规则）=================
def _q(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ") + '"'


def _ind(lines, n):
    return [" " * n + l for l in lines]


def _icon(name):
    low = name.lower()
    return next((v for k, v in TAB_ICONS if k in low), "circle")


def _color(h):
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return "Color(red: %.3f, green: %.3f, blue: %.3f)" % (r, g, b)


def to_swiftui(data):
    data = normalize(data)
    items = data["items"]
    navbar = next((i for i in items if i["type"] == "navbar"), None)
    tabbar = next((i for i in items if i["type"] == "tabbar"), None)
    title = next((i["text"] for i in items if i["type"] == "title"), "")
    states, blocks, nf, nt = [], [], 0, 0
    if navbar and title:  # 有顶部栏时，大标题放在列表最上面
        blocks.append(["Section {", "    Text(%s)" % _q(title), "        .font(.largeTitle)", "        .bold()",
                       "        .listRowBackground(Color.clear)", "}"])
    for kind, part in _groups(items):
        if kind in ("title", "navbar", "tabbar"):
            continue
        if kind in ("text", "unknown"):
            note = ["    // 未识别的安卓组件 %s，先按文字处理" % part.get("cls", "")] if kind == "unknown" else []
            blocks.append(["Section {"] + note + ["    Text(%s)" % _q(part["text"]), "        .font(.subheadline)",
                                                  "        .foregroundColor(.secondary)",
                                                  "        .listRowBackground(Color.clear)", "}"])
        elif kind == "button":
            mods = ["    .buttonStyle(.borderedProminent)", "    .controlSize(.large)"]
            if "radius" in part:
                mods.append("    .buttonBorderShape(.roundedRectangle(radius: %d))" % part["radius"])
            if "color" in part:
                mods.append("    .tint(%s)" % _color(part["color"]))
            blocks.append(["Section {", "    Button(action: {}) {", "        Text(%s)" % _q(part["text"]),
                           "            .frame(maxWidth: .infinity)", "    }"] + mods +
                          ["    .listRowBackground(Color.clear)", "}"])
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
    inner = []
    for n, b in enumerate(blocks):
        if n:
            inner.append("")
        inner += b
    page = ["NavigationStack {", "    List {"] + _ind(inner, 8) + [
        "    }", "    .listStyle(.insetGrouped)", "    .navigationTitle(%s)" % _q(navbar["text"] if navbar else (title or data["page"]))]
    if navbar:
        page.append("    .navigationBarTitleDisplayMode(.inline)")  # 安卓顶部栏 -> iOS 小标题导航栏
    page.append("}")
    if tabbar:  # 安卓底部导航 -> iOS Tab Bar：当前页放在选中的标签里，其他标签先放占位文字
        tabs = [t.strip() for t in tabbar["text"].split("|") if t.strip()] or ["首页"]
        sel = min(tabbar.get("sel", 0), len(tabs) - 1)
        states.insert(0, "@State private var tab = %d" % sel)
        body = ["TabView(selection: $tab) {"]
        for i, t in enumerate(tabs):
            body += _ind(page if i == sel else ["Text(%s)" % _q(t)], 4)
            body += ["    .tabItem { Label(%s, systemImage: %s) }" % (_q(t), _q(_icon(t))), "    .tag(%d)" % i]
        body.append("}")
    else:
        body = page
    lines = ["import SwiftUI", "", "struct ContentView: View {"] + _ind(states, 4) + ([""] if states else []) + \
        ["    var body: some View {"] + _ind(body, 8) + ["    }", "}", ""]
    return "\n".join(lines)


# ================= 规则 4：画 iOS 风格界面图片 =================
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
    items = data["items"]
    navbar = next((i for i in items if i["type"] == "navbar"), None)
    tabbar = next((i for i in items if i["type"] == "tabbar"), None)
    title = next((i["text"] for i in items if i["type"] == "title"), "")
    img = Image.new("RGB", (390 * S, 844 * S), (242, 242, 247))
    d = ImageDraw.Draw(img)
    BLACK, GRAY, HINT, WHITE, BLUE = (0, 0, 0), (108, 108, 112), (196, 196, 199), (255, 255, 255), (0, 122, 255)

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
    if navbar:  # iOS Navigation Bar：标题居中，可有返回
        if navbar.get("back"):
            d.line([(24 * S, 68 * S), (17 * S, 76 * S), (24 * S, 84 * S)], fill=BLUE, width=int(2.5 * S), joint="curve")
            text(30, 76, "返回", 17, BLUE)
        text(195, 76, fit(navbar["text"], 17, 220, True), 17, BLACK, True, "mm")
        y = 106
    if title or not navbar:  # 大标题（没有顶部栏时，用页面名）
        text(20, y + 20, fit(title or data["page"], 34, 350, True), 34, BLACK, True)
        y += 58
    for kind, part in _groups(items):
        if kind in ("title", "navbar", "tabbar"):
            continue
        if kind in ("text", "unknown"):
            for line in wrap(part["text"], 15, 350):
                text(20, y + 10, line, 15, GRAY)
                y += 20
            y += 12
        elif kind == "button":
            fill = tuple(int(part["color"][k:k + 2], 16) for k in (1, 3, 5)) if "color" in part else BLUE
            box(16, y, 374, y + 50, min(part.get("radius", 14), 25), fill)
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
    if tabbar:  # iOS Tab Bar：贴在底部，选中的标签是蓝色（图标先用方块占位）
        tabs = [t.strip() for t in tabbar["text"].split("|") if t.strip()] or [" "]
        sel = min(tabbar.get("sel", 0), len(tabs) - 1)
        d.rectangle([0, 761 * S, 390 * S, 844 * S], fill=(249, 249, 249))
        d.line([(0, 761 * S), (390 * S, 761 * S)], fill=(210, 210, 214), width=S // 2)
        for i, t in enumerate(tabs):
            cx, col = 390 * (i + 0.5) / len(tabs), (BLUE if i == sel else (142, 142, 147))
            box(cx - 11, 770, cx + 11, 792, 6, col)
            text(cx, 806, fit(t, 10, 390 / len(tabs) - 8), 10, col, False, "mm")
    # 手机外观：时间、信号、电量、灵动岛、底部横条（最后画，盖在内容上面）
    text(40, 30, "9:41", 16, BLACK, True)
    for i in range(4):
        box(296 + i * 5, 35 - (4 + 2 * i), 299 + i * 5, 35, 1, BLACK)
    box(326, 24, 350, 35, 3, BLACK)
    box(135, 11, 255, 45, 17, BLACK)
    box(128, 831, 262, 836, 2, BLACK)
    img.resize((780, 1688), Image.Resampling.LANCZOS).save(path, "PNG")


# ================= 示例：一份安卓 UI 树（没有手机也能试）=================
SAMPLE_XML = """<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>
<hierarchy rotation="0">
<node class="android.widget.FrameLayout" package="com.demo" bounds="[0,0][1080,2400]">
<node class="android.widget.FrameLayout" package="com.android.systemui" text="12:00" bounds="[0,0][1080,100]"/>
<node class="android.widget.LinearLayout" package="com.demo" bounds="[0,100][1080,2280]">
<node class="androidx.appcompat.widget.Toolbar" bounds="[0,100][1080,260]">
<node class="android.widget.ImageButton" content-desc="Navigate up" clickable="true" bounds="[0,100][160,260]"/>
<node class="android.widget.TextView" text="账号设置" bounds="[200,150][700,210]"/>
</node>
<node class="android.widget.TextView" text="个人资料" bounds="[48,300][600,400]"/>
<node class="com.demo.FancyBanner" text="升级会员，享更多权益" clickable="true" bounds="[48,420][1032,620]"/>
<node class="android.widget.EditText" text="昵称" bounds="[48,660][1032,780]"/>
<node class="android.widget.EditText" text="邮箱" bounds="[48,800][1032,920]"/>
<node class="androidx.recyclerview.widget.RecyclerView" bounds="[0,960][1080,1380]">
<node class="android.widget.LinearLayout" bounds="[0,960][1080,1100]"><node class="android.widget.TextView" text="接收通知" bounds="[48,990][500,1070]"/><node class="android.widget.Switch" checked="true" bounds="[900,990][1032,1070]"/></node>
<node class="android.widget.LinearLayout" bounds="[0,1100][1080,1240]"><node class="android.widget.TextView" text="修改密码" bounds="[48,1130][500,1210]"/></node>
<node class="android.widget.LinearLayout" bounds="[0,1240][1080,1380]"><node class="android.widget.TextView" text="语言" bounds="[48,1270][500,1350]"/></node>
</node>
<node class="com.google.android.material.button.MaterialButton" text="保存" clickable="true" bounds="[48,1640][1032,1780]"/>
</node>
<node class="com.google.android.material.bottomnavigation.BottomNavigationView" bounds="[0,2280][1080,2400]">
<node class="android.widget.FrameLayout" clickable="true" bounds="[0,2280][360,2400]"><node class="android.widget.TextView" text="首页" bounds="[100,2340][260,2380]"/></node>
<node class="android.widget.FrameLayout" clickable="true" bounds="[360,2280][720,2400]"><node class="android.widget.TextView" text="发现" bounds="[460,2340][620,2380]"/></node>
<node class="android.widget.FrameLayout" clickable="true" selected="true" bounds="[720,2280][1080,2400]"><node class="android.widget.TextView" text="我的" bounds="[820,2340][980,2380]"/></node>
</node>
</node>
</hierarchy>"""
