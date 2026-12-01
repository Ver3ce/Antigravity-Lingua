# Antigravity Lingua
适用于 Windows 本地 Antigravity 客户端的离线简中补丁，已验证客户端 2.36.0。  

## 快速下载与运行

[下载 Windows x64 便携版 EXE](https://github.com/Ver3ce/Antigravity-Lingua/releases/latest/download/Antigravity-Lingua.exe) · [查看全部版本和 SHA-256 校验值](https://github.com/Ver3ce/Antigravity-Lingua/releases)

保存工作并退出 Antigravity，双击下载的 `Antigravity-Lingua.exe`，确认安装位置后点「一键汉化」。完成后重新打开客户端即可，无需另装 Node.js 或 Python。

## 指哪译哪

1. 在客户端顶部菜单或系统托盘打开「汉化工具 → 开启“指哪译哪”补译模式」，点选英文控件。
2. 选「自己填中文并立即生效」，或收录后点「一键复制给 AI 补译」并发送给本地 AI。
3. 回到控件查看译文。网页 AI 返回的 JSON 可在绿色工具的「漏译补译」页粘贴导入。按 Esc 退出拾取。

## 还原

退出客户端，双击本工具并点「一键还原」。工具会核对官方原版备份，个人补译词典继续保留。

## 常见问题

更新后若桌面或任务栏仍显示旧图标，可按 Win+R 手动运行 `ie4uinit.exe -show` 刷新 Windows 图标缓存。补丁工具和 Antigravity 客户端各用自己的图标。

<details>
<summary>维护命令与验收文档</summary>

在项目根目录运行：

```powershell
python scripts/maintain.py validate-dict
python scripts/maintain.py extract-diff .sandbox/official
python scripts/import-candidates.py triage collected.json
python scripts/import-candidates.py apply reviewed.json --dry-run
python scripts/import-candidates.py apply reviewed.json
python tests/verify.py
python scripts/build.py
```

[人工验收](docs/manual-acceptance.md) · [覆盖率与构建指纹](docs/coverage-report.md) · [官方基线侦察](docs/recon-report.md)
</details>
