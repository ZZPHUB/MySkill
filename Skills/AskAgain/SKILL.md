---
name: AskAgain
description: >
  Use when the user accidentally dismissed or closed a question dialog and wants
  the same question asked again. Recovers the most recent question tool call and
  re-asks it with the original prompts, headers, options, and multiple setting.
  Trigger on: "问题关了", "关错了", "重新弹出问题", "再问一次", "刚才的问题",
  "重新问一下", "表单关了", "reopen the question", "ask again",
  "I closed the question by mistake", "question was dismissed".
---

# AskAgain：重新弹出被关闭的 question

用户误关了 `question` 表单后，用**完全相同的内容**重新调用 `question`。

## 目标

- 找到最近一次被取消或误关的 `question` 工具调用。
- 原样保留 `question`、`header`、`options`、`multiple`。
- 用 `question` 工具重新弹出，让用户继续完成原来的选择。

## 流程

### 1. 确认目标

- 默认选当前会话中最近一次未正常完成的 `question`（状态通常是 `error`，表示被 dismiss）。
- 如果最近一次已经正常回答（`completed`），不要重复问；先向用户确认要重开哪一次。
- 用户明确说“上一个”“更早的那个”时，按用户指定的选。

### 2. 取回原始输入

- 优先从当前对话历史里读取上一条 `question` 调用的参数。
- 如果历史里看不到（例如上下文被压缩），在 skill 目录运行：
  ```sh
  python3 Scripts/FindLastQuestion.py --List
  ```
  它会列出最近会话里的 question 候选（Index、时间、状态、标题）。
- 选定后运行：
  ```sh
  python3 Scripts/FindLastQuestion.py --Index N
  ```
  输出可直接作为 `question` 工具输入的 `{"questions": [...]}`。
- 不加 `--Index` 时，脚本会选最近一次未完成的问题；如果全部已完成，则选最近一次。
- 如果当前目录不是 skill 目录，使用：
  ```sh
  python3 ~/.config/opencode/skills/AskAgain/Scripts/FindLastQuestion.py --List
  ```

### 3. 重新调用 `question`

- 把脚本输出的 `questions` 数组原样传给 `question` 工具。
- 多个问题时一次全部重发，保持顺序。
- 不要手动加 “Type your own answer”，`question` 工具会自动加。

### 4. 回答后继续

- 拿到答案后，接回原来的任务继续，不要从头开始。
- 如果用户在关闭后已经在聊天里直接给了答案，直接采用，不再弹。

## 规则

- 不要改写问题措辞，不要增删选项，不要改变顺序。
- 不要编造原始问题里没有的选项。
- 找不到任何 `question` 调用，或无法确定是哪一次时，如实告诉用户，请对方重述；不要猜。
- 一次只重开用户指定的那一次，不要把历史 question 全部弹出。

## 限制

- 关闭后的旧表单已经被取消，无法“恢复”；这里是用相同内容重新发起一个新表单。
- 需要用户先发一条消息触发本 skill（例如 `@AskAgain` 或“刚才的问题关错了，再问一次”），skill 不能监听关闭事件。
- 如果问题发生在另一个会话，当前会话的脚本找不到；需要提供原会话的 `--SessionId`。
