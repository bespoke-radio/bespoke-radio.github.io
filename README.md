# 独听 · Audience of One

[日本語](README.ja.md)

一档只为一个听众定制的私人电台。这里介绍它背后的整套流程：怎么用 **Claude Duet** 加上 **GitHub Actions / GitHub Pages**，每天自动产出一期播客。

- 订阅地址（播客 App 里“用网址添加”）：`https://bespoke-radio.github.io/feed.xml`
- 网页：`https://bespoke-radio.github.io/`

## 整体是怎么跑起来的

```
听众在 Claude Duet 里聊天、点头确认选题
        │
        ▼
Claude Duet 的定时任务（每天固定时间）── 查资料、写稿 ──► 推送 input/日期-1.txt（需要时再加 -2.txt）
        │
        ▼
GitHub Actions（每天固定时间）
  读 input/ 里当天的稿子 → edge-tts（晓晓）念成 mp3 → 更新 feed.xml 和网页
        │
        ▼
gh-pages 分支 → GitHub Pages 发布 → 播客 App 自动收到新一期
```

### 分工

| 部分 | 负责什么 |
|---|---|
| Claude Duet 主聊天 | 和听众对话：记下喜欢和不喜欢的题材，列候选题给听众挑，只有听众说“要”的题才进清单 |
| Claude Duet 线程 | 真正干活的地方：用多语言资料核实事实、写约 4500 字（约 15 分钟）的稿子、推到仓库 |
| Claude Duet 定时任务 | 每天固定时间提醒线程写第二天的稿；发布前再检查一次当天的稿子在不在，缺了才补写 |
| GitHub Actions | 每天固定时间把稿子变成音频并发布，不需要人守着 |
| GitHub Pages | 托管 mp3、`feed.xml`、网页和文字稿 |

## 文字转语音

中文版目前用 edge-tts（调用微软 Edge 的在线语音合成，免费、不需要密钥），声音是 `zh-CN-XiaoxiaoNeural`（晓晓）。声音、语速、音调都在 `config.toml` 里改。日文版的声音还在挑选。

## 仓库结构

```
input/            每天的稿子：YYYY-MM-DD-1.txt、-2.txt（第一行可写“标题：xxx”）
radio/main.py     读稿 → 生成音频 → 更新网站
radio/tts.py      调用 edge-tts（默认声音 zh-CN-XiaoxiaoNeural）
radio/site.py     生成 feed.xml、首页、单期页面
assets/cover.png  节目封面（3000×3000）
config.toml       节目名、简介、声音、语速等设置
.github/workflows/radio.yml   定时任务（按 cron 设定的时间每天运行）
```

同一天放几份稿子，就会出几期；每期用“日期+时间”做编号，不会互相覆盖。

## 每天的循环

- **选题**：Claude 列候选题，听众可以挑；不挑的话，它会根据以往的内容自己选。也可以设成只做听众点过头的题。
- **写稿**：每天固定时间，从清单里挑一个题，查资料、写稿、推送。题目多时一天两期，少时一期。
- **检查**：发布前检查当天的稿子是否已在仓库，缺了才补。
- **发布**：GitHub Actions 在固定时间自动生成音频并发布，手机上的播客 App 收到新一期。

## RSS 里有什么

播客 App 读的是 `feed.xml`。节目整体和每一期分别带这些内容：

| 内容 | 说明 | 状态 |
|---|---|---|
| 节目名、简介、封面、语言 | 节目整体的信息，来自 `config.toml` 和 `assets/cover.png` | 已上线 |
| 音频 | 每期一个 mp3 | 已上线 |
| 时长 | 显示在单期旁边 | 已上线 |
| 编号 | 第几期，新节目自动往下编，删旧节目也不会重排 | 已上线 |
| 发布时间、唯一 ID | App 靠它们判断哪一期是新的 | 已上线 |
| 单期简介 | 点开单期时看到的几行介绍 | 试做中 |
| 相关链接 | 写在简介底部，只放核实过的官方页面 | 试做中 |
| 章节 | 以 ID3 章节写进 mp3，可以直接跳到某一段 | 试做中 |
| 单期封面 | 和节目封面同一风格，按每期主题画 | 试做中 |
| 同步文字稿 | WebVTT 字幕（`podcast:transcript`）加单期网页，播到哪句亮哪句 | 试做中 |

“试做中”的几项目前只在部分节目上做了，之后会做成每期自动生成。

## 和传统播客比，有什么不同

- **内容只为一个人定做**：选题、深浅、讲法都按这一位听众的口味来，不用迁就大众。
- **随时改，马上见效**：觉得哪里不好，直接在 Claude Duet 里说一句，之后的每一期都会照着改。
- **选题很有弹性**：它会列候选题给你挑；你不想挑也没关系，它会根据以往的内容继续选新题，按时一期一期地出。只有觉得方向不对的时候，你才需要出来指点一下，不用每天盯着。
- **不用自己架服务器**：写稿在 Claude Duet，生成音频在 GitHub Actions，发布在 GitHub Pages，全部是现成的在线服务。

## 想自己搭一套

### 要准备的东西

- 一个 GitHub 账号（免费即可），最好再建一个组织来放这个仓库
- 可以使用 Claude Duet 的 Claude 账号
- 手机上的播客 App（Apple Podcasts、Pocket Casts 等）

### 步骤

1. **建一个 GitHub 组织和仓库**：仓库名用 `组织名.github.io`，网址就是 `https://组织名.github.io/`。公开仓库才能免费用 Pages。
2. **放入这套文件**：把本仓库的文件放进去（不需要带提交历史）。
3. **打开 Actions 的写入权限**：仓库 Settings → Actions → General → Workflow permissions → 选 “Read and write permissions”，保存。
4. **手动跑第一次**：Actions → 选这个工作流 → Run workflow。跑完会出现 `gh-pages` 分支。
5. **打开 Pages**：Settings → Pages → Source 选 “Deploy from a branch”，分支选 `gh-pages`，目录选 `/ (root)`。
6. **订阅**：在播客 App 里用网址添加 `https://组织名.github.io/feed.xml`。Apple Podcasts 在“资料库 → 右上角 … → 通过 URL 关注节目”。
7. **让 Claude Duet 接上**：在 Claude 里连接 GitHub，并在这个组织上安装 Claude GitHub App，Claude 才能往 `input/` 推稿子。然后在 Duet 里建两个定时任务：一个写稿，一个在发布前检查。
8. **告诉 Claude 你的口味**：在 Duet 里聊聊你想听什么、不想听什么，它会记下来，之后的选题和写法都照这个来。

## 之后的计划

- 日文版：另开一个日文订阅（同一套封面风格、单独的简介），日文音频还在挑合适的声音，暂未上线。
- 单期简介、章节、封面、同步文字稿改为每期自动生成。

