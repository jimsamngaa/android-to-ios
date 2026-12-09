// app.js —— 网页上的所有动作都在这里。
const $ = (id) => document.getElementById(id);
const TYPES = { title: "标题", text: "文字", textfield: "输入框", button: "按钮", toggle: "开关", listitem: "列表项" };
const SAMPLE = {
  page: "登录",
  items: [
    { type: "title", text: "欢迎回来" },
    { type: "textfield", text: "邮箱" },
    { type: "textfield", text: "密码" },
    { type: "button", text: "登录" },
    { type: "text", text: "忘记密码？" },
  ],
};
let data = { page: "", items: [] };
let ready = false;

function say(id, message) { $(id).textContent = message; }
function refreshJson() { $("json").textContent = JSON.stringify(data, null, 2); }

// 把 data 画成中间那一排可以修改的行
function showData() {
  $("page").value = data.page;
  const box = $("rows");
  box.innerHTML = "";
  data.items.forEach((item, i) => {
    const row = document.createElement("div");
    row.className = "row";
    const select = document.createElement("select");
    for (const k in TYPES) select.add(new Option(TYPES[k], k));
    select.value = item.type;
    select.onchange = () => { item.type = select.value; refreshJson(); };
    const input = document.createElement("input");
    input.type = "text";
    input.value = item.text;
    input.oninput = () => { item.text = input.value; refreshJson(); };
    const del = document.createElement("button");
    del.textContent = "×";
    del.title = "删除这一项";
    del.onclick = () => { data.items.splice(i, 1); showData(); };
    row.append(select, input, del);
    box.append(row);
  });
  refreshJson();
}

// 和本地程序（app.py）说话
async function callApi(url, options) {
  let res;
  try { res = await fetch(url, options); }
  catch (e) { throw new Error("连不上本地程序，请确认黑色窗口还开着。"); }
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.error || "出错了，请再试一次。");
  return body;
}

// 第 3、4 步：生成 SwiftUI 代码和 iOS 预览图
async function generate() {
  say("status2", "生成中…");
  try {
    const body = await callApi("/api/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    data = body.data;
    showData();
    $("code").value = body.swift;
    $("preview").src = "/outputs/ios-screenshot.png?t=" + Date.now();
    $("preview").hidden = false;
    $("placeholder").hidden = true;
    ready = true;
    say("status2", "已生成。");
  } catch (e) {
    say("status2", e.message);
  }
}

$("file").onchange = () => {
  const f = $("file").files[0];
  if (!f) return;
  $("original").src = URL.createObjectURL(f);
  $("original").hidden = false;
  say("status1", "已选好，点“识别这张截图”。");
};

// 第 1、2 步：上传并识别
$("btn-analyze").onclick = async () => {
  const f = $("file").files[0];
  if (!f) return say("status1", "请先选一张截图。");
  const form = new FormData();
  form.append("file", f);
  $("btn-analyze").disabled = true;
  say("status1", "识别中，大约十几秒…");
  try {
    const body = await callApi("/api/analyze", { method: "POST", body: form });
    data = body.data;
    showData();
    say("status1", "识别完成，中间可以修改。");
    await generate();
  } catch (e) {
    say("status1", e.message);
  }
  $("btn-analyze").disabled = false;
};

$("page").oninput = () => { data.page = $("page").value; refreshJson(); };
$("btn-add").onclick = () => { data.items.push({ type: "text", text: "新文字" }); showData(); };
$("btn-sample").onclick = () => { data = JSON.parse(JSON.stringify(SAMPLE)); showData(); generate(); };
$("btn-generate").onclick = generate;

$("btn-copy").onclick = async () => {
  const code = $("code").value;
  if (!code) return say("status2", "还没有代码，先点“重新生成”。");
  try { await navigator.clipboard.writeText(code); }
  catch (e) { $("code").select(); document.execCommand("copy"); }
  say("status2", "已复制。");
};

function download(name) {
  if (!ready) return say("status2", "还没有结果，先点“重新生成”。");
  location.href = "/outputs/" + name + "?download=1";
}
$("btn-swift").onclick = () => download("ContentView.swift");
$("btn-png").onclick = () => download("ios-screenshot.png");

showData();
