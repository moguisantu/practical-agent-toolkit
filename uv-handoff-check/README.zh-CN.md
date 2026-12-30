# Keil 工程交接体检 · 0.1.1

[English](README.md)

**交作业、交付固件或把项目从 Windows 复制到另一台机子前，先跑一次。** 它只检查解压目录里的文件引用、命名和输出路径，不需要安装 Keil、联网或编译，也不会修改项目。

## 直接运行

安装 Python 3.10 或更新版本，在本工具解压目录执行：

```sh
python uvhandoff.py examples/good --fail-on warning
python uvhandoff.py examples/bad --json
python uvhandoff.py examples/good/MDK/Demo.uvprojx --root examples/good
python -m unittest discover -s tests -v
```

实用例子：解压文件夹里有并列的 `MDK-ARM/` 和 `Drivers/`，把整个解压文件夹作为第一个参数；如果只想查一个工程，就指定它的 .uvprojx，并用 `--root` 传整个解压文件夹。这样 `..\Drivers\` 不会被误判为越界。不要直接传 ZIP。

**怎么看结果：** 正常示例 0 项；故障示例有 9 条（2 条错误、7 条警告）。一个可疑输出同时涉及两个目标时会分别标明。退出码 0 表示没达到失败阈值，1 表示有达到阈值的发现，2 表示输入无效、报告不完整。默认 error 才失败；全部警告也要卡住就加 `--fail-on warning`。默认文本方便人看，`--json` 方便 CI 统计。

| 提示 | 意思及处理 |
|---|---|
| missing-file / missing-directory / wrong-kind | 文件或头文件目录未随包交付，或文件/目录类型弄反。按项目相对路径找回；不会靠同名文件猜位置。 |
| case-mismatch / ambiguous-case | 工程写的大小写和实际文件不一致，或同目录有仅大小写不同的两个名字。统一实际文件名和工程引用。Windows 常容忍的写法在另一台机器上可能失败。 |
| machine-path / outside-root | 依赖本机盘符、UNC 网络路径或跑出交接目录。不探测外部位置，不回显这类路径。 |
| dynamic-path / link-skipped | Pack、环境变量或链接依赖需要人工确认，不冒充缺文件。标准的反斜杠、正斜杠和两者混用本身不算错误。 |
| shared-output-dir / output-name-overlap | 两个目标共享显式输出目录，或输出名也重合。先改 Debug/Release 各自的输出目录，再做干净构建。是风险信号，不证明已经覆盖。 |
| object-stem | 不同源码同名主干，可能影响自定义后处理脚本。µVision 可自动给输出编号，**不表示编译一定失败**。 |

**不能代替 Keil 的 Rebuild。** 工具只对分组文件、目标级显式头文件目录和输出配置做检查。不会解析 C 源码、RTE/Pack、链接脚本、芯片宏、逐文件编译选项，不验证编译器、项目 XML Schema、硬件或实车。缺失的生成文件可能要先由构建系统生成。默认目录、复杂继承、路径中自带分号的特殊形式也未模拟；具体支持边界见英文说明。返回 0 不等于“可以烧录”。

**边界及隐私：** 只读取选定包内的工程 XML、目录项和文件属性，不读源码内容，不执行项目内命令，不联网。绝对路径、越界引用不访问，符号链接和 Windows reparse point 不跟随。请选择完整、独立且扫描期间不会被改动的普通目录；不是用来对抗并发文件替换的沙箱。报告可能包含项目名和相对源码路径，对外转发前仍应审阅。工具只接受 UTF‑8 XML，有输入大小、节点和目录数上限。演示是原创的最小结构，不是可烧录的开发板示例。

**和已有工具的区别：** [Arm uv2csolution](https://arm-software.github.io/MDK-Toolbox/04_uv2csolution/) 负责转 CMSIS 工程，我们只检查包是否自洽；[ST 社区的换电脑案例](https://community.st.com/others-stm32-mcus-related-142/cube-mx-and-keil-cannot-read-project-error-70657)只说明交接问题真实存在，并未确认是某种路径错误。[Keil 官方对重名文件的说明](https://www.keil.com/support/man/docs/uv4/uv4_ca_sourcefiles.asp)也是本工具将重名列为提示而非编译错误的原因。没有证据表明这是首个同类工具，或已有第三方用户采用。
