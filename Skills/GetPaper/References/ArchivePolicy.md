# 归档策略与提问模板

GetPaper 的归档目标是“放进去以后还能找到”，不是“随便找个分类塞进去”。
本文件给出判断规则、当前库结构提示和 `question` 模板。

> 展示纪律：论文结果表和归档建议表先用普通消息展示（Markdown 在聊天里
> 渲染）；`question` 弹窗只收集编号或动作，不放表格、链接和长文本。

## 1. 先读库，再建议

每次归档前必须重新读分类树（用户会调整分类）：

```sh
python3 Scripts/ZoteroArchive.py tree --samples 2
python3 Scripts/ZoteroArchive.py suggest --meta "$RUN_DIR/meta-1.json"
```

- `tree` 的 `path` 是完整路径，`key` 是 8 位分类 key。
- `samples` 是该分类（含子分类）的样例条目标题，用来判断主题是否一致。
- `suggest` 只是打分助手；最终由 agent 看样例后决定。
- 不要用旧对话里的分类 key；库可能已经变了。

## 2. 当前库的主干（会变，仅作提示）

```text
Research/
  Fields/
    SPH/                        论文主力
      Technique/
        GPU/                    GPU 加速 SPH
          Multi-GPU/            多卡/多节点
          Parallel/             并行策略
        FSI/                    流固耦合
          Ship/                 船舶
          Impact/               砰击/入水
          6DOF/                 六自由度
          MultiRes/             多分辨率
          Rigid-Rigid/
        PST/                    粒子 shifting/正则化
        APR/                    自适应粒子细化
        BC/                     边界条件
        KGC/                    核梯度修正
        Multi-Phase/            多相
        NNPS/                   邻域搜索
        TIC/                    时间积分
        VEM/                    虚拟单元
      DEM-SPH/
        Coupled/                耦合方法
        DEM/                    离散元
      Euler-SPH/
      FPM/
      FV-SPH/
      Polar/
      Review/                   综述
      Theory/                   理论
    WIG/                        地效翼/水面飞行器
      Book/
      Paper/
      Project/
Learn/
  Mechanics/
    CFD/
      FVM/ OPENFOAM/ LBM/ SPH/ gpusph/
    FEM/
    Fluid Mechanics/
    Solid Mechanics/
  Programming/
    CUDA/ HPC/ Kokkos/ OpenCL/ ...
Temp/                           只用于测试，不放正式论文
```

如果论文主题在现有树里没有合适叶子，可以在最接近的父分类下**建议新建**
一个分类，并在 `question` 里说明；不要擅自创建。用户同意后：

```sh
python3 Scripts/ZoteroArchive.py create-collection \
  --name "<新分类名>" --parent "<父分类路径或Key>"
```

测试或误建分类的清理：

```sh
python3 Scripts/ZoteroArchive.py delete-collection --key <CollectionKey>
```

删除分类前确认里面没有正式条目（测试分类应为空）。

## 3. 分类选择规则

按优先级：

1. **看方法，不只看应用**：
   - GPU 加速 SPH → `Research/Fields/SPH/Technique/GPU`（多卡再进 `Multi-GPU`）。
   - SPH-DEM 耦合 → `Research/Fields/DEM-SPH/Coupled`。
   - SPH 船冰/砰击 → `Research/Fields/SPH/Technique/FSI/Ship` 或 `Impact`，
     取决于论文核心是“船”还是“冲击”。
2. **论文 vs 书/教程**：
   - 期刊/会议/预印本 → `Research/...`
   - 教材、手册、课程资料 → `Learn/...`
   - 学位论文 → 按主题进 `Research/...`，除非明显是教科书式综述。
3. **叶子优先**：
   - 已有 `GPU/Multi-GPU` 就不要放父级 `GPU`。
   - 已有 `FSI/Ship` 就不要放 `FSI`。
   - 但不要为了进叶子硬塞；主题不符就放父级或建议新分类。
4. **不要用的分类**：
   - `Temp`：只用于测试。
   - `MySelf`、`Work`、`Others`：不是论文归档区。
   - 顶层 `Learn`/`Research`：不要当垃圾桶。
5. **跨主题**：
   - 方法 + 应用都强时，按“用户以后会按什么找”选。
   - 用户研究 SPH，优先 SPH 分支；应用分类是第二选择。
6. **多篇论文**：
   - 同一批可以分到不同分类；不要为了省事全塞一个。
   - 每篇单独给理由，不要只给一个总理由。

## 4. 标签规则

- 每篇 3–5 个，最多 8 个。
- 优先复用已有标签（大小写不敏感）：

```sh
python3 Scripts/ZoteroArchive.py tags
```

- 推荐维度：
  - 方法：`SPH`、`DEM`、`FSI`、`IBM`、`MPS`
  - 技术：`GPU`、`multi-GPU`、`CUDA`、`MPI`、`OpenMP`、`neighbor search`
  - 应用：`ship`、`ice`、`sloshing`、`dam break`、`water entry`
  - 类型：`review`、`benchmark`、`validation`
- 避免：`paper`、`research`、`2024`、`CFD`（太泛，除非没有更合适的）。
- 不要在 `GPU` 和 `gpu` 之间制造重复；脚本会优先用库里已有写法。
- 中文论文可以用中文标签，但同一概念尽量沿用库里已有标签。

## 5. 查重与补挂

```sh
python3 Scripts/ZoteroArchive.py check --meta "$RUN_DIR/meta-1.json" --json
```

判断：

| 情况 | 处理 |
|---|---|
| DOI 完全相同，已有 PDF | 跳过，不重复入库 |
| DOI 完全相同，没有 PDF | 问用户是否补挂 PDF |
| 标题相似度 ≥ 0.86，类型相同 | 视为重复，按上面两条处理 |
| 标题相似度 0.72–0.86 | 可能重复，放进 `question` 让用户确认 |
| arXiv 预印本 vs 正式发表版 | DOI 不同，不要自动合并；问用户要哪个版本 |
| 同一论文的不同译本/版本 | 问用户，不要猜 |

补挂：

```sh
python3 Scripts/ZoteroArchive.py attach \
  --item <已有ItemKey> --pdf "$RUN_DIR/paper.pdf" --json
```

`attach` 会创建 `imported_file` 附件并上传；验证 `fileExists` 为 true。

## 6. `question` 模板

### 6.1 选要下载的文献

先在普通消息里展示候选表（作为普通 Markdown 消息发送，不要包在代码块里）：

| # | 标题 | 作者 | 年份 | 期刊/会议 | 引用 | 来源 | 访问 | Zotero |
|---|---|---|---|---|---|---|---|---|
| 1 | [Multi-GPU SPH …](https://doi.org/…) | Morikawa et al. | 2026 | CMAME | 3 | Scholar | DUT | 新 |
| 2 | [GPU SPH …](https://doi.org/…) | Chen et al. | 2024 | Ocean Engineering | 12 | arXiv | OA | 新 |

然后用 `question` 只收集编号：

```text
question({
  questions: [{
    question: "请选择要下载的文献编号（可多选）。",
    header: "选择文献",
    multiple: true,
    options: [
      { label: "1", description: "Morikawa 2026 · DUT" },
      { label: "2", description: "Chen 2024 · OA" },
      { label: "全部下载", description: "下载上表全部 N 篇" }
    ]
  }]
})
```

### 6.2 归档确认

先在普通消息里展示归档建议表（作为普通 Markdown 消息发送，不要包在代码块里）：

| # | 论文 | 建议分类 | 标签 | 理由 |
|---|---|---|---|---|
| 1 | Multi-GPU SPH … | Research/Fields/SPH/Technique/GPU/Multi-GPU | SPH, GPU, multi-GPU | 该分类已有 8 篇同类 |
| 2 | Ship-ice SPH … | Research/Fields/SPH/Technique/FSI/Ship | SPH, ice, ship | 该分类已有 17 篇 |
| 3 | 已在库（ABCD2345） | 跳过 | — | 已有 PDF |

然后用 `question` 只问动作：

```text
question({
  questions: [{
    question: "归档建议见上表，请选择下一步。",
    header: "归档确认",
    multiple: false,
    options: [
      { label: "同意全部", description: "按上表创建条目/补挂/跳过" },
      { label: "逐篇调整", description: "你指定编号和新分类" },
      { label: "先不归档", description: "PDF 留在 /tmp/GetPaper 批次目录" }
    ]
  }]
})
```

### 6.3 重复条目处理

```text
question({
  questions: [{
    question: "《…》已在 Zotero（Key ABCD2345，类型 journalArticle），但没有 PDF。\n" +
      "要把刚下载的 PDF 补挂到已有条目，还是跳过？",
    header: "重复条目",
    multiple: false,
    options: [
      { label: "补挂 PDF", description: "在已有条目下创建 Full Text PDF 附件" },
      { label: "跳过", description: "不修改已有条目" },
      { label: "另建新条目", description: "保留两份记录（一般不推荐）" }
    ]
  }]
})
```

### 6.4 分类调整

```text
question({
  questions: [{
    question: "要改哪几篇？请给编号 + 新分类路径（例如：1 → Research/Fields/SPH/Theory）。",
    header: "调整分类",
    multiple: false,
    options: [
      { label: "我直接输入", description: "在下方输入编号和新路径" },
      { label: "按推荐分类", description: "不改，按原建议归档" }
    ]
  }]
})
```

## 7. 理由怎么写

一句就够，包含“主题 + 同类条目证据”：

- ✅ “主题是 multi-GPU SPH，`GPU/Multi-GPU` 已有 8 篇同类（New multi-GPU
  implementation…、Multi-GPU multi-resolution…）。”
- ✅ “船冰耦合，`FSI/Ship` 已有 17 篇；这篇方法核心是 SPH，不是 DEM。”
- ❌ “看起来像 SPH。”（太模糊）
- ❌ “放 SPH 吧。”（没有证据）

## 8. 批次结束后的检查

- 每篇都有 `item` key 和 `attachment` key。
- `verification.fileExists == true`。
- `children` 里能看到 `application/pdf`。
- 分类路径与用户确认的一致。
- 没有把 `Temp` 当正式分类。
- 没有重复条目。
- 报告里给 `zotero://select/library/items/<Key>`。
