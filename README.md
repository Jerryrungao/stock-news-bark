# 国内外股市自动化新闻窗口 & 24 小时云端 Bark 推送

自动聚合 **财联社电报、华尔街见闻、东方财富 7x24、新浪财经 7x24、CNBC、Yahoo Finance** 国内外财经快讯，智能识别 **A股/港股/美股/全球宏观**、**重大突发级别**、**利好/利空倾向** 以及 **自选关键词**，并通过 **Bark** 秒级推送到你的 iPhone。

支持两种使用方式：
- **云端 24 小时推送（推荐，不用开电脑）**：托管到免费 GitHub Actions，每 15 分钟自动巡检并推送到 iPhone。
- **电脑桌面新闻窗口**：双击 `启动新闻窗口.bat` 即可打开实时滚动的暗色行情新闻窗口。

---

## ☁️ 3 分钟部署到免费 GitHub Actions（电脑关机也能全天推手机）

### 第 1 步：新建一个 GitHub 仓库并上传本项目
1. 登录 [GitHub](https://github.com) → 点击右上角 **`+`** → **`New repository`**。
2. 仓库名填如 `stock-news-bark`，选 **Private（私有）** 或 **Public（公开）** 都可以（Bark 密钥存在加密 Secrets 里，不会泄露；公开仓库免费分钟数不限，私有仓库每月有 2000 分钟免费额度，每 15 分钟跑一次也完全够用）。
3. 把本项目文件夹里的所有文件上传到该仓库（确保 `.github/workflows/stock-news-bark.yml` 也在里面）。

### 第 2 步：填入你的 iPhone Bark 链接（加密保存）
1. 打开 iPhone 上的 **Bark** App，复制首页的推送链接（例如 `https://api.day.app/你的专属Key/...`）。
2. 在你的 GitHub 仓库页面，点击顶部 **`Settings`** → 左侧 **`Secrets and variables`** → **`Actions`**。
3. 点击绿色的 **`New repository secret`**：
   - **Name**：`BARK_URL`
   - **Secret**：粘贴你复制的 Bark 链接（或只填 Key 也行）
   - 点击 **`Add secret`** 保存。

### 第 3 步：一键测试 iPhone 推送
1. 点击仓库顶部的 **`Actions`** 标签页 → 左侧选中 **`国内外股市新闻定时推送 (Bark)`**。
2. 点击右侧的 **`Run workflow`** → 勾选 **`仅发送一条测试推送到 iPhone`** → 点击绿色 **`Run workflow`**。
3. 等待约 15 秒，你的 iPhone 就会弹出测试通知！之后每 15 分钟它就会全自动运行，即使电脑关机也不会停。

---

## ⚙️ 可选自定义配置（无需改代码）

在 GitHub 仓库 **`Settings` → `Secrets and variables` → `Actions` → 切换到 `Variables` 标签页**，点击 `New repository variable` 即可自定义：

| 变量名 | 默认值 | 说明 |
| --- | --- | --- |
| `PUSH_MIN_IMPORTANCE` | `high` | 推送级别：`high`（仅重大+自选词，推荐）/ `medium`（重大+重要）/ `all`（全部） |
| `PUSH_KEYWORDS` | `美联储,降息,加息,降准,央行,证监会,关税,英伟达,人工智能,半导体,突发` | 你的自选股/行业关键词，命中必推（逗号分隔） |
| `PUSH_MARKETS` | `CN,HK,US,GLOBAL` | 关注的市场范围 |
| `QUIET_HOURS` | 空（全天推送） | 北京时间免打扰时段，例如填 `23:30-07:30` |
| `BARK_SOUND` | `bell` | Bark 提示音：`bell` / `alarm` / `glass` / `minuet` / `default` |
| `MAX_PUSH_PER_RUN` | `5` | 每次巡检最多推送条数（防止刷屏） |
