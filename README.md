# 安卓截图转 iOS 界面（Windows 本地版）

把一张安卓手机截图变成三样东西：① 元素清单（JSON）② SwiftUI 代码 ③ iOS 风格的界面图片。
全部在你自己的 Windows 电脑上运行，不需要 Mac，不需要 Xcode。

## 开始之前（只做一次）：安装 Python

1. 打开 https://www.python.org/downloads/ ，下载 Python（3.10 或更新的版本）。
2. 双击安装包。**第一个窗口的最下面，一定要勾上 “Add python.exe to PATH”**，再点 “Install Now”。
3. 装完后，按键盘上的 Win 键，输入 `cmd`，按回车，会出现一个黑色窗口。输入 `python --version` 再按回车，能看到版本号，就说明装好了。

## 第一步：解压，打开黑色命令窗口

1. 右键 `android-to-ios.zip`，选“全部解压缩”，放在好找的地方，比如 `D:\`。
2. 打开解压出来的 `android-to-ios` 文件夹，里面能看到 `app.py` 就对了。
3. 点一下文件夹顶部的地址栏，输入 `cmd`，按回车。会弹出一个黑色窗口，并且已经位于这个文件夹里。

## 第二步：安装需要的两个小工具（只做一次）

在黑色窗口里输入下面这一行，按回车，等它跑完（大约一两分钟）：

```
pip install -r requirements.txt
```

如果提示 “pip 不是内部或外部命令”，改用这一行：

```
python -m pip install -r requirements.txt
```

## 第三步：设置密钥，启动程序

识别截图要请 Claude 来看图，所以需要一个密钥（API Key）。

1. 打开 https://console.anthropic.com ，注册并登录。在 “API Keys” 里点 “Create Key”，复制那串以 `sk-ant-` 开头的密钥。账户里要先充一点余额，按用量收费，识别一张截图通常很便宜。
2. 回到黑色窗口，输入下面这一行（把后半段换成你自己的密钥，前后不要加引号和空格），按回车：

```
set ANTHROPIC_API_KEY=sk-ant-你的密钥
```

3. 再输入下面这一行，按回车：

```
python app.py
```

看到 “已启动！” 就成功了。**这个黑色窗口要一直开着**，关掉它程序就停了。
（窗口里出现 “development server” 的黄色提示是正常的，不用管。）

## 运行起来后，在浏览器打开这个地址

```
http://127.0.0.1:5000
```

一般会自动打开。没有打开的话，把上面这个地址复制到 Chrome 或 Edge 的地址栏。

## 怎么用

1. 左边选一张安卓截图，点“识别这张截图”。
2. 中间会出现识别清单。文字和类型都可以改，改完点“重新生成”。
3. 右边是 iOS 风格的预览图。
4. 下面三个按钮：复制 SwiftUI 代码、下载 SwiftUI 代码文件、下载 iOS 界面截图 PNG。

SwiftUI 代码可以直接粘贴到在线 SwiftUI 预览里查看。第一版只保证登录页、设置页、列表页；地图、图表、复杂动画还没做。

## 下次再用

关掉黑色窗口后，下次重新做“第一步”的第 3 点打开黑色窗口，然后只需要再输入两行：

```
set ANTHROPIC_API_KEY=sk-ant-你的密钥
python app.py
```

想省掉第一行：输入 `setx ANTHROPIC_API_KEY sk-ant-你的密钥`，回车，然后关掉黑色窗口、重新打开一个，以后就只需要输入 `python app.py`。

## 没有密钥，也能先试试

跳过第三步的 1、2 点，直接输入 `python app.py`，打开网页后点“载入示例”，就能看到后面的 SwiftUI 代码和 iOS 预览是怎么生成的。

## 文件夹里都是什么

| 文件 | 作用 |
| --- | --- |
| `app.py` | 网站程序，负责接收截图、返回结果 |
| `converter.py` | 核心：识别截图、生成 SwiftUI 代码、画 iOS 风格图片 |
| `requirements.txt` | 需要安装的小工具清单 |
| `templates/index.html` | 网页 |
| `static/style.css` | 网页的样子 |
| `static/app.js` | 网页上的按钮动作 |
| `uploads/` | 你上传过的截图会存在这里 |
| `outputs/` | 生成结果：`ios-screenshot.png`、`ContentView.swift`、`page.json`（每次生成会覆盖） |

## 常见问题

- **提示 “python 不是内部或外部命令”**：安装 Python 时没勾 “Add python.exe to PATH”。重新运行安装包，选 Modify 或重装，并勾上。
- **提示密钥不对**：回到第三步，重新复制完整的密钥。注意每次新开黑色窗口，都要重新输入 `set` 那一行（或用上面的 `setx`）。
- **提示连不上 Claude 服务器**：检查网络；平时靠代理上网的话，先打开代理再启动。
- **提示端口被占用**：之前的黑色窗口还开着，先把它关掉再启动。
- **识别得不准**：这很正常，在中间手动改文字和类型，再点“重新生成”。
- **想换模型**：先输入 `set ANTHROPIC_MODEL=模型名`，再输入 `python app.py`。默认用的是 `claude-sonnet-5-5`。
- **预览里的字体和真 iPhone 不完全一样**：Windows 没有苹果字体，预览用的是微软雅黑；SwiftUI 代码放到 iPhone 上就是真正的苹果字体。
- **隐私**：识别时，截图会被发送给 Claude。不要上传带有个人隐私或密码的截图。
