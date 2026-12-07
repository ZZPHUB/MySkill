# 中文精读笔记 HTML 模板

把下面的 `{{...}}` 替换成实际内容。笔记挂在论文条目下时，`{{AttachmentKey}}`
必须是 **PDF 附件**的 key，不是论文条目的 key。

```html
<h1>精读笔记｜{{Title}}</h1>

<h2>1. 论文信息与一句话结论</h2>
<p><strong>作者</strong>：{{Authors}}</p>
<p><strong>期刊</strong>：{{Journal}}, {{Volume}}, Article {{ArticleNumber}}, {{Year}}</p>
<p><strong>DOI</strong>：{{Doi}}</p>
<p><strong>一句话结论</strong>：{{OneSentenceTakeaway}}</p>

<h2>2. 研究背景：问题是什么</h2>
<p>{{BackgroundOne}}（§{{Section}}, <a href="zotero://open-pdf/library/items/{{AttachmentKey}}?page={{Page}}">p. {{Page}}</a>）</p>
<p>{{BackgroundTwo}}</p>
<p><strong>本文要填的空白</strong>：{{Gap}}</p>

<h2>3. 方法链条</h2>
<p>{{MethodOverview}}（§{{Section}}, <a href="zotero://open-pdf/library/items/{{AttachmentKey}}?page={{Page}}">p. {{Page}}</a>）</p>
<ul>
  <li><strong>步骤 1</strong>：{{StepOne}}（§{{Section}}, <a href="zotero://open-pdf/library/items/{{AttachmentKey}}?page={{Page}}">p. {{Page}}</a>）</li>
  <li><strong>步骤 2</strong>：{{StepTwo}}</li>
  <li><strong>步骤 3</strong>：{{StepThree}}</li>
</ul>

<h2>4. 关键技术 / 算法细节</h2>
<p>{{KeyTechniqueOne}}（§{{Section}}, <a href="zotero://open-pdf/library/items/{{AttachmentKey}}?page={{Page}}">p. {{Page}}</a>）</p>
<p>{{KeyTechniqueTwo}}</p>
<blockquote>“{{ShortQuote}}”<br>—— <a href="zotero://open-pdf/library/items/{{AttachmentKey}}?page={{Page}}">p. {{Page}}</a></blockquote>

<h2>5. 实现与工程细节</h2>
<p>{{Implementation}}（§{{Section}}, <a href="zotero://open-pdf/library/items/{{AttachmentKey}}?page={{Page}}">p. {{Page}}</a>）</p>

<h2>6. 数值实验与结果</h2>
<p><strong>实验设置</strong>：{{Setup}}</p>
<p><strong>主要结果</strong>：{{Results}}</p>
<table>
  <tr><th>指标</th><th>结果</th><th>原文</th></tr>
  <tr>
    <td>{{MetricOne}}</td>
    <td>{{ValueOne}}</td>
    <td><a href="zotero://open-pdf/library/items/{{AttachmentKey}}?page={{Page}}">p. {{Page}}</a></td>
  </tr>
</table>

<h2>7. 附录 / 参数分析</h2>
<p>{{Appendix}}（<a href="zotero://open-pdf/library/items/{{AttachmentKey}}?page={{Page}}">p. {{Page}}</a>）</p>

<h2>8. 贡献与局限</h2>
<p><strong>贡献</strong>：</p>
<ul>
  <li>{{ContributionOne}}</li>
  <li>{{ContributionTwo}}</li>
</ul>
<p><strong>局限</strong>：</p>
<ul>
  <li>{{LimitationOne}}</li>
  <li>{{LimitationTwo}}</li>
</ul>
<p>（§{{Section}}, <a href="zotero://open-pdf/library/items/{{AttachmentKey}}?page={{Page}}">p. {{Page}}</a>）</p>

<h2>9. 关键术语</h2>
<ul>
  <li><strong>{{TermOne}}</strong>：{{DefinitionOne}}</li>
  <li><strong>{{TermTwo}}</strong>：{{DefinitionTwo}}</li>
</ul>
<p>（术语定义位置：<a href="zotero://open-pdf/library/items/{{AttachmentKey}}?page={{Page}}">p. {{Page}}</a>）</p>

<h2>10. 原文索引</h2>
<table>
  <tr><th>章节</th><th>页码</th><th>关键内容</th></tr>
  <tr>
    <td>Abstract</td>
    <td><a href="zotero://open-pdf/library/items/{{AttachmentKey}}?page=1">p. 1</a></td>
    <td>{{IndexAbstract}}</td>
  </tr>
  <tr>
    <td>§{{Section}} {{SectionTitle}}</td>
    <td><a href="zotero://open-pdf/library/items/{{AttachmentKey}}?page={{Page}}">p. {{Page}}</a></td>
    <td>{{IndexMethod}}</td>
  </tr>
  <tr>
    <td>§{{Section}} {{SectionTitle}}</td>
    <td><a href="zotero://open-pdf/library/items/{{AttachmentKey}}?page={{Page}}">p. {{Page}}</a></td>
    <td>{{IndexResults}}</td>
  </tr>
  <tr>
    <td>§{{Section}} Conclusions</td>
    <td><a href="zotero://open-pdf/library/items/{{AttachmentKey}}?page={{Page}}">p. {{Page}}</a></td>
    <td>{{IndexConclusion}}</td>
  </tr>
</table>
```

## 页码引用规范

正文里优先用紧凑格式：

```html
（§4.2, <a href="zotero://open-pdf/library/items/8TFZXT9F?page=8">p. 8</a>）
```

不要写“见第 8 页左右”“大约在方法部分”这种无法定位的引用。页码以
`===== PAGE N =====` 或 `Page-008.png` 的 N 为准，也就是 **PDF 页索引**，
不是期刊印刷页码。

## 原文索引表

至少覆盖：

- 摘要 / 一句话结论
- 方法核心（1–2 条）
- 关键实验 / 数据（1–2 条）
- 结论 / 局限

表格列固定为：**章节 | 页码 | 关键内容**。如果笔记很长，可以在每个二级标题后
重复一个小的“原文位置”链接，而不是只在末尾放表。

## 图片页

如果某页是扫描页，正文里仍然写 `p. N`，但要在笔记末尾加一句：

```html
<p><strong>读取说明</strong>：第 {{Page}} 页为扫描页，由 agent 直接识图读取，
数字与单位已尽量核对。</p>
```

图片页的引文不要标成逐字引用；无法确认时写“据图中文字，……”而不是加引号。

## 公式和符号

Zotero 笔记不渲染 LaTeX。默认用文字解释；必须写公式时使用 Unicode，例如：

- `∇²p = (ρ/Δt) ∇·v*`
- `L = 3`、`I₁ = 5`、`I≥2 = 1`

不要把 `$...$` 或 `\begin{equation}` 直接放进笔记，Zotero 会原样显示。
