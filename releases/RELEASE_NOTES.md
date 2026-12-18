## auto-game-manager 便携版 v0.1.1

解压即用，无需安装 Python。内置独立 Python 3.12 运行时和全部依赖。

### 本版变更

- **修复便携性**：v0.1.0 的 `.venv` 启动器依赖原机器上的绝对 Python 路径，换一台电脑可能无法启动；v0.1.1 改为自带独立 Python 运行时，整个目录可任意移动
- **界面新增「资源下载」页签**：BetterGI、MAA、OneDragon、三月七助手的官方下载链接，以及明日方舟所用雷电模拟器的下载链接
- 清理缓存与冗余文件，压缩包约 22 MB
- 说明文档同步更新

### 使用步骤

1. 下载 `auto-game-manager-portable-v0.1.1.zip`
2. 解压到任意目录，例如 `D:\auto-game-manager`
3. 双击 `启动.bat`，浏览器自动打开 `http://127.0.0.1:8765`
4. 在「设置」页把命令和路径改成自己机器上的实际位置
5. 关闭服务时双击 `停止.bat`

压缩包内附 `安装使用说明.html` 和 `功能介绍与使用说明.html`。

项目地址：https://github.com/lyly513/auto-game-manager
