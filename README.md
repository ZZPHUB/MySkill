# MySkill

OpenCode 自定义 Skill 的源文件仓库。真实 Skill 文件只保存在这里，OpenCode 全局技能目录中的同名条目是指向本仓库的软链接。

## 目录结构

```text
MySkill/
├── README.md
├── .gitignore
├── Scripts/
│   └── RestoreSkills.sh
└── Skills/
    ├── AskAgain/
    │   ├── SKILL.md
    │   └── Scripts/
    ├── AskRate/
    │   └── SKILL.md
    ├── GetPaper/
    │   ├── SKILL.md
    │   ├── References/
    │   └── Scripts/
    └── ReadPaper/
        ├── SKILL.md
        ├── References/
        └── Scripts/
```

| Skill | 用途 |
|---|---|
| `AskAgain` | 误关 question 后，按原问题和选项重新弹出 |
| `AskRate` | 汇报当前任务的实施进度、剩余步骤和阻塞点 |
| `GetPaper` | 用真实浏览器检索、下载论文并归档到 Zotero |
| `ReadPaper` | 读论文并生成带原文页码索引的 Zotero 中文笔记 |

## 换机恢复

```sh
git clone git@github.com:ZZPHUB/MySkill.git ~/Workspace/MySkill
cd ~/Workspace/MySkill
./Scripts/RestoreSkills.sh
```

脚本会为 `Skills/` 下的每个技能在 OpenCode 全局技能目录建立软链接。默认目标是 `$XDG_CONFIG_HOME/opencode/skills`，未设置时是 `~/.config/opencode/skills`。

如果目标位置已有同名技能，脚本默认报错；确认要替换时：

```sh
./Scripts/RestoreSkills.sh --Force
```

原来的条目会移动到 `.Backup-<时间戳>/`。

### 选项

| 选项 | 说明 |
|---|---|
| `--Target DIR` | 指定目标目录 |
| `--Force` | 备份并替换冲突条目 |
| `--DryRun` | 只打印操作，不修改文件 |
| `--Help` | 显示帮助 |

也可以用环境变量 `OpenCodeSkillsDir` 覆盖目标目录。

### 手动恢复

```sh
mkdir -p ~/.config/opencode/skills
ln -s ~/Workspace/MySkill/Skills/AskAgain ~/.config/opencode/skills/AskAgain
ln -s ~/Workspace/MySkill/Skills/AskRate ~/.config/opencode/skills/AskRate
ln -s ~/Workspace/MySkill/Skills/GetPaper ~/.config/opencode/skills/GetPaper
ln -s ~/Workspace/MySkill/Skills/ReadPaper ~/.config/opencode/skills/ReadPaper
```

## 新增 Skill

1. 在 `Skills/<SkillName>/SKILL.md` 写入技能。
2. 运行 `./Scripts/RestoreSkills.sh`，或 `--Force` 替换已有链接。
3. 提交到 Git。

Skill 的 ID 由目录名决定，调用时使用 `@<SkillName>`。

## 移动仓库后

如果仓库路径变了，旧软链接会失效。进入新路径重新运行：

```sh
./Scripts/RestoreSkills.sh --Force
```

## 命名约定

- 仓库内自己的目录、文件名、变量、函数使用大驼峰（PascalCase）。
- 固定例外：`SKILL.md`、`README.md`、`.gitignore`、Git 分支 `main`，以及 OpenCode 固定路径 `~/.config/opencode/skills`。
- 外部契约保持原样，例如 Zotero API 字段和 CLI 参数。

## 安全

- 不要提交 `ZoteroLocalApi.json`、API Key 或其他凭据。
- `GetPaper` 和 `ReadPaper` 都从 `~/.config/opencode/ZoteroLocalApi.json` 读取 Zotero 配置，该文件在本仓库之外。
- `--Force` 生成的 `.Backup-<时间戳>/` 是隐藏目录，OpenCode 会跳过它。
