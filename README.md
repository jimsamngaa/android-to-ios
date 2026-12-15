# 安卓截图转 iOS 界面 v1.1.2（Windows 本地版）

把安卓界面变成：① 元素清单（JSON）② SwiftUI 代码 ③ iOS 风格的界面图片。全部在你自己的 Windows 电脑上运行，不需要 Mac，不需要 Xcode。

## 核心不用 AI

| 步骤 | 做法 | 用 AI 吗 |
| --- | --- | --- |
| 拿安卓界面结构 | 用 uiautomator2 从手机读取真实的 UI 树（或选一个导出的 XML 文件） | 不用 |
| UI 树转 JSON | 规则（`converter.py` 里的 `tree_to_json`） | 不用 |
| 安卓组件转 iOS 组件 | 映射表（见下面“映射表”） | 不用 |
| JSON 转 SwiftUI 代码 | 模板 + 规则 | 不用 |
| 画 iOS 风格图片 | 规则（Pillow 画图） | 不用 |

AI 只在下面 3 种情况补漏，是可选的，要你自己点按钮才会用：

1. **只有截图、没有 UI 树**：截图没有层级信息，才让 AI 看图认字、认组件（选文件时只选了图片就会这样）。
2. **映射表里没有的自定义组件**：点“用 AI 猜未知组件”。
3. **一句话微调**：例如“把保存按钮改得再圆一点”，也可以用来处理规则没覆盖的复杂布局。

AI 给的、改的内容，在中间清单里会标成黄色。**最终“像不像 iOS、能不能用”必须由你亲眼看一遍**：勾选“我亲自看过预览”之后，才能复制和下载。

## 开始之前（只做一次）：安装 Python

1. 打开 https://www.python.org/downloads/ ，下载 Python（3.10 或更新的版本）。
2. 双击安装包。**第一个窗口的最下面，一定要勾上 “Add python.exe to PATH”**，再点 “Install Now”。
3. 装完后，按键盘上的 Win 键，输入 `cmd`，按回车，会出现一个黑色窗口。输入 `python --version` 再按回车，能看到版本号，就说明装好了。

## 第一步：解压，打开黑色命令窗口

1. 右键 `android-to-ios-v1.1.2.zip`，选“全部解压缩”，放在好找的地方，比如 `D:\`。
2. 打开解压出来的 `android-to-ios-v1.1.2` 文件夹，里面能看到 `app.py` 就对了。
3. 点一下文件夹顶部的地址栏，输入 `cmd`，按回车。会弹出一个黑色窗口，并且已经位于这个文件夹里。

## 第二步：安装需要的小工具（只做一次）

在黑色窗口里输入下面这一行，按回车，等它跑完（可能要几分钟）：

```
pip install -r requirements.txt
```

- 如果提示 “pip 不是内部或外部命令”，改用：`python -m pip install -r requirements.txt`
- 如果最后几行是红色错误，并且提到 `uiautomator2`，先只装最基本的两个，其他功能照样能用（只是不能直接连手机）：`pip install Flask Pillow`

## 第三步：启动程序

在黑色窗口里输入下面这一行，按回车：

```
python app.py
```

看到 “已启动！” 就成功了。**这个黑色窗口要一直开着**，关掉它程序就停了。
（程序运行时，这个窗口里不再刷新内容，这是正常的。）

## 运行起来后，在浏览器打开这个地址

```
http://127.0.0.1:5000
```

一般会自动打开。没有打开的话，把上面这个地址复制到 Chrome 或 Edge 的地址栏。

## 先试一下（不需要手机，也不需要密钥）

点左边的“载入示例 UI 树”。几秒钟后你会看到：中间是规则转出来的清单，右边是 iOS 风格预览（有 Navigation Bar 和 Tab Bar），下面是 SwiftUI 代码。看完预览，勾选“我亲自看过预览”，就可以复制或下载了。

## 怎么拿到安卓界面（三种方式）

**方式 A：从手机直接读取（推荐，最准，不用 AI）**

1. 手机：设置 → 关于手机 → 连续点“版本号”7 次，打开开发者模式。再到“开发者选项”里打开“USB 调试”（小米、OPPO、vivo 等手机还要打开“USB 安装”）。
2. 用数据线连电脑，**只连这一台手机**。手机弹出“允许 USB 调试吗”，点允许。
3. 让手机停在你想转换的那个界面，在网页点“从手机读取当前界面”。第一次会自动在手机上装一个小工具，手机上如果弹窗，请点允许，多等一会儿。

**方式 B：选文件**
已经有 uiautomator 导出的 UI 树 XML 文件，就在“选文件”里选它（可以同时选对应的截图，一起显示在左边），点“开始转换”。这一条也不用 AI。

**方式 C：只有一张截图**
只选截图（PNG/JPG）点“开始转换”，会用 AI 看图识别，需要先开启 AI（见下面）。

## 可选：开启 AI 补漏

不开启也完全能用。要开启的话：

1. 打开 https://console.anthropic.com ，注册并登录，在 “API Keys” 里创建一个密钥，复制它。账户里要先充一点余额，按用量收费。
2. 在黑色窗口（`android-to-ios-v1.1.2` 文件夹里）输入下面两行，每行按一次回车：

```
copy .env.example .env
notepad .env
```

3. 记事本会打开 `.env`。把 `ANTHROPIC_API_KEY=` 后面填上你的密钥（等号后面直接写，不要加引号和空格），保存，关掉记事本。
4. 关掉黑色窗口里正在运行的程序（按 Ctrl+C），重新输入 `python app.py`。启动信息里会显示 “AI 补漏：已开启”。

**密钥只放在 `.env` 里，不要写进代码，不要发给别人，也不要把 `.env` 打包发出去。**

## 映射表（安卓组件 → iOS 组件）

| 安卓组件 | JSON 类型 | iOS / SwiftUI |
| --- | --- | --- |
| Toolbar / MaterialToolbar（顶部栏） | `navbar` | Navigation Bar（`.navigationTitle` + `.inline`） |
| BottomNavigationView（底部导航） | `tabbar` | Tab Bar（`TabView` + `.tabItem`，图标按标签文字自动选系统图标） |
| Button / MaterialButton / FloatingActionButton | `button` | `Button` + `.borderedProminent`（iOS 蓝色按钮） |
| EditText / TextInputEditText | `textfield` | `TextField` |
| Switch / SwitchCompat / CheckBox 等 | `toggle` | `Toggle` |
| TextView | `text` | `Text`（屏幕上方的第一段文字当大标题 `title`） |
| RecyclerView / ListView 的每一行 | `listitem`（带开关的行是 `toggle`） | `List` 里的行（带 `>` 箭头） |
| 没见过的自定义组件 | `unknown`（红色） | 先按 `Text` 处理，可手动改类型，或用 AI 猜 |

想支持新组件：打开 `converter.py`，在最上面的 `CLASS_MAP` 里加一行就行。

## 文件夹里都是什么

| 文件 | 作用 |
| --- | --- |
| `app.py` | 网站程序，负责接收请求、返回结果 |
| `converter.py` | 核心：UI 树转 JSON、映射表、生成 SwiftUI、画 iOS 图片、AI 补漏 |
| `requirements.txt` | 需要安装的小工具清单 |
| `.env.example` | AI 密钥文件的模板（复制成 `.env` 再填） |
| `templates/index.html` | 网页 |
| `static/style.css` | 网页的样子 |
| `static/app.js` | 网页上的按钮动作 |
| `uploads/` | 上传的截图、XML，以及从手机读取的界面会存在这里 |
| `outputs/` | 生成结果：`ios-screenshot.png`、`ContentView.swift`、`page.json`（每次生成会覆盖） |

## 常见问题

- **提示 “python 不是内部或外部命令”**：安装 Python 时没勾 “Add python.exe to PATH”。重新运行安装包，选 Modify 或重装，并勾上。
- **点“从手机读取”提示连不上**：确认只连了一台手机、USB 调试已打开、手机上点了允许；换一根数据线试试。实在不行，先用“载入示例”或“选文件”。
- **提示 5000 端口被占用**：之前的黑色窗口还开着（旧版本的也算），先把它关掉再启动。
- **网页上点了按钮没反应**：先看按钮旁边的提示文字。写着“本地程序没有回应”，就点一下黑色窗口，按一下回车键，再回到网页重试；写着“程序内部出错”，把黑色窗口里最后几行发给我。
- **预览里只有“页面”两个字，其他是空白**：说明清单是空的，还没有转换成功。看左边或按钮旁边的红字提示：只选截图而 AI 没开启，是转换不了的（先开启 AI，或改用“从手机读取”）；也可以先点“载入示例 UI 树”，确认程序本身没问题。
- **AI 提示密钥不对 / 连不上**：检查 `.env` 里的密钥是否完整；平时靠代理上网的话，先打开代理再启动。
- **想换 AI 模型**：在 `.env` 里加一行 `ANTHROPIC_MODEL=模型名`，重启程序。默认用 `claude-sonnet-5-5`。
- **预览里的字体和图标和真 iPhone 不完全一样**：Windows 没有苹果字体，预览用微软雅黑，Tab Bar 图标用方块占位；SwiftUI 代码放到 iPhone 上会是真正的苹果字体和系统图标。
- **隐私**：用 AI 时，截图或清单会发给 Claude；不用 AI 时，所有数据都只在你自己的电脑上。
- **第一版范围**：只保证登录页、设置页、列表页；地图、图表、复杂动画还没做。
