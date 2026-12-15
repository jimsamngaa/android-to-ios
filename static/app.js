// app.js —— 网页上的所有动作都在这里。
const $ = (id) => document.getElementById(id);
const TYPES = { navbar: "顶部栏", title: "大标题", text: "文字", textfield: "输入框", button: "按钮", toggle: "开关", listitem: "列表项", tabbar: "底部标签栏", unknown: "未识别" };
let data = { page: "", items: [] };
let ready = false;

const say = (id, message, bad) => { $(id).textContent = message; $(id).classList.toggle("error", !!bad); };  // bad=true 显示红字

function changed() {  // 内容一改，之前的验收就作废
  $("accept").checked = false;
  $("json").textContent = JSON.stringify(data, null, 2);
}

// 把 data 画成中间那一排可以修改的行
function showData() {
  $("page").value = data.page;
  const box = $("rows");
  box.innerHTML = "";
  data.items.forEach((item, i) => {
    const row = document.createElement("div");
    row.className = "row" + (item.src === "ai" ? " from-ai" : "") + (item.type === "unknown" ? " unk" : "");
    const select = document.createElement("select");
    for (const k in TYPES) select.add(new Option(TYPES[k], k));
    select.value = item.type;
    select.onchange = () => { item.type = select.value; row.classList.toggle("unk", item.type === "unknown"); changed(); };
    const input = document.createElement("input");
    input.type = "text";
    input.value = item.text;
    input.title = item.type === "tabbar" ? "各个标签用 | 隔开，例如 首页|发现|我的" : "";
    input.oninput = () => { item.text = input.value; changed(); };
    const del = document.createElement("button");
    del.textContent = "×";
    del.title = "删除这一项";
    del.onclick = () => { data.items.splice(i, 1); showData(); };
    row.append(select, input, del);
    box.append(row);
  });
  changed();
}

// 和本地程序（app.py）说话
async function callApi(url, options, seconds = 150) {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), seconds * 1000);
  let res;
  try { res = await fetch(url, { ...options, signal: ctl.signal }); }
  catch (e) {
    throw new Error(e.name === "AbortError"
      ? "本地程序没有回应。请点一下黑色窗口，按一下回车键，再回到网页重试。"
      : "连不上本地程序，请确认黑色窗口还开着。");
  } finally { clearTimeout(timer); }
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.error || "出错了，请再试一次。");
  return body;
}
const post = (url, obj, seconds) => callApi(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(obj) }, seconds);

async function run(id, text, work) {
  say(id, text);
  try { await work(); } catch (e) { say(id, e.message, true); }
}

// 规则：生成 SwiftUI 代码和 iOS 预览图（不用 AI）
let generating = false, again = false;
async function generate() {
  if (generating) { again = true; return; }  // 正在生成时又来了：等这张画完，再按最新内容画一次
  const note = (m, bad) => { say("status2", m, bad); say("status4", m, bad); };  // 结果同时显示在按钮旁边和下面
  if (!data.items.length) return note("清单是空的，没有东西可以生成。请先在左边转换截图或 UI 树，或点“载入示例 UI 树”。", true);
  generating = true;
  $("btn-generate").disabled = true;
  note("生成中…");
  try {
    const body = await post("/api/generate", data, 20);
    data = body.data;
    showData();
    $("code").value = body.swift;
    $("preview").src = "/outputs/ios-screenshot.png?t=" + Date.now();
    $("preview").hidden = false;
    $("placeholder").hidden = true;
    ready = true;
    note("已生成（" + new Date().toLocaleTimeString() + "）。请看一眼预览，没问题再勾选“我亲自看过”。");
  } catch (e) {
    note(e.message, true);
  }
  generating = false;
  $("btn-generate").disabled = false;
  if (again) { again = false; generate(); }
}
$("preview").onerror = () => {
  ready = false;
  say("status2", "预览图没有加载出来，请再点一次“重新生成”。");
  say("status4", "预览图没有加载出来，请再点一次“重新生成”。");
};

async function loaded(body, id) {
  data = body.data;
  if (body.image_url) { $("original").src = body.image_url; $("original").hidden = false; }
  showData();
  say(id, (body.notes || []).join(" "));
  await generate();
}

$("btn-device").onclick = () => run("status1", "正在读取手机…第一次会在手机上安装小工具，请留意手机屏幕。",
  async () => loaded(await callApi("/api/from-device", { method: "POST" }), "status1"));

$("files").onchange = () => {  // 先告诉你会走哪条路
  const files = [...$("files").files];
  const shot = files.find((f) => /\.(png|jpe?g)$/i.test(f.name));
  if (shot) { $("original").src = URL.createObjectURL(shot); $("original").hidden = false; }
  const hasXml = files.some((f) => /\.xml$/i.test(f.name));
  say("status1", !files.length ? "" : hasXml ? "有 UI 树：将用规则转换，不用 AI。" : "只有截图、没有 UI 树：将用 AI 识别（需要密钥）。");
};

$("btn-files").onclick = () => {
  const files = $("files").files;
  if (!files.length) return say("status1", "请先选文件。", true);
  const form = new FormData();
  for (const f of files) form.append("files", f);
  run("status1", "转换中…", async () => loaded(await callApi("/api/from-files", { method: "POST", body: form }), "status1"));
};

$("btn-sample").onclick = () => run("status1", "转换示例…",
  async () => loaded(await callApi("/api/from-sample", { method: "POST" }), "status1"));

$("page").oninput = () => { data.page = $("page").value; changed(); };
$("btn-add").onclick = () => { data.items.push({ type: "text", text: "新文字" }); showData(); };
$("btn-generate").onclick = generate;

// AI 补漏（可选）
$("btn-classify").onclick = () => run("status3", "AI 正在猜…", async () => {
  data = (await post("/api/ai/classify", data)).data;
  showData();
  say("status3", "AI 猜完了。黄色是它改的，请人工确认。");
  await generate();
});
$("btn-tweak").onclick = () => run("status3", "AI 正在修改…", async () => {
  data = (await post("/api/ai/tweak", { data, instruction: $("tweak").value })).data;
  showData();
  say("status3", "AI 改完了。黄色是它改的，请人工确认。");
  await generate();
});

// 复制和下载：必须先由人看过预览并勾选验收
function allowed() {
  if (!ready) { say("status2", "还没有结果，先转换或点“重新生成”。"); return false; }
  if (!$("accept").checked) { say("status2", "请先看一眼右边的预览，确认没问题后，勾选“我亲自看过”。"); return false; }
  return true;
}
$("btn-copy").onclick = async () => {
  if (!allowed()) return;
  try { await navigator.clipboard.writeText($("code").value); }
  catch (e) { $("code").select(); document.execCommand("copy"); }
  say("status2", "已复制。");
};
$("btn-swift").onclick = () => { if (allowed()) location.href = "/outputs/ContentView.swift?download=1"; };
$("btn-png").onclick = () => { if (allowed()) location.href = "/outputs/ios-screenshot.png?download=1"; };

fetch("/api/status").then((r) => r.json()).then((s) => {
  for (const id of ["btn-classify", "btn-tweak"]) $(id).disabled = !s.ai;
  say("status3", s.ai ? "AI 已开启。" : "AI 没有开启（不影响核心功能）。想开启请看 README“可选：开启 AI 补漏”。");
}).catch(() => {});

showData();
