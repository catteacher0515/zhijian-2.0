# 知涧 2.0 · 本地阅读版

[项目定位、独立运行原则与四类机会](/Users/huapingyu/知涧2.0/AGENTS.md)

独立 Python 项目。采集 AIHOT 精选与全部动态两份公开 RSS，暂停直接采集 GitHub、OpenAI 和 Hugging Face，原有内容仍在全部动态，未导入旧版。Web 只监听本机 8788。PostgreSQL 17 使用独立的 zhijian-v2 Docker Compose 卷和本机 55438 端口。不要删除数据卷或随意重新生成 .env。

## 发现需求

[Upwork 实时搜索](http://127.0.0.1:8788/?topic=demand)依赖本人已授权的本机 MCP 客户端，只允许绑定读者主动发起标题或全文搜索。按发布时间返回最多 8 条，不轮询、不申请、不持久化官方结果。当前程序只调用 upwork__find_jobs 的 search 操作。授权保存在仓库外的个人目录，过期时尝试刷新。若撤销授权则需重新连接。下方历史索引独立运行。

[私人线索](http://127.0.0.1:8788/?topic=demand)与每天 10 点的本机任务共用入口。独立 Chrome 通过 Yahoo 搜索 Upwork 公开索引，不使用 Upwork 登录信息，不投标。按职位编号去重，按读者分别在本机保存最近 150 条。首次发现时间不等于发布时间，搜索摘要不能证明仍可申请。检索失败保留已有结果。AIHOT 继续供给分类，首页按标题优先保留实测、视频玩法、创作与变现。

## 赚钱方式的每日更新

[赚钱方式](http://127.0.0.1:8788/?topic=money)按收录时间排序，原帖日期单独标注。登录用户的 macOS LaunchAgent 每日 10:00 运行一次。时区按本机东八区。每天最多新增 3 条，内容不足就少发。Mac 需要登录并联网，必要时会启动 Docker Desktop 和知涧。任务不会唤醒关机的电脑。

每天 10 点保留两组通用搜索，另从[希平名单初筛](/Users/huapingyu/知涧2.0/evidence/xiping/筛选.md)入选的六人中轮查两人，三天覆盖一次。只检查近 30 天公开原帖，按账号核对来源。

[任务入口](/Users/huapingyu/知涧2.0/daily-money.zsh)执行[采集程序](/Users/huapingyu/知涧2.0/zhijian/money.py)。仅选 X 亲历案例，不限 AI。三项均须有原推证据，质量优先于 API 成本，无合格案例不补位。Thread Reader 默认暂停，保留历史。首次打开[登录知涧X](/Users/huapingyu/知涧2.0/登录知涧X.command)，在专用 Chrome 手动登录 X，看到首页后在该窗口按 ⌘Q 退出，等待知涧验证。每天 10 点用本机 Chrome 搜索近 30 天的中英文公开帖子，按原帖链接检查单帖正文，再由 Flash 审核。会话失效需重新登录。以下为手动导入路径。可将同一作者同一产品的多条原推合并，按 [样例](/Users/huapingyu/知涧2.0/evidence/xsearch/cards.json) 整理 JSON 数组。每项含 url、quote、text，同一链接使用同一段连续原文。运行 `.venv/bin/python -m zhijian.xreview 输入路径 --owner 4` 私有投递。导入程序检查作者、链接与引文格式，原文真实性及产品归属由搜索时核实。无需 X 官方 API。本机通过 ZHIJIAN_ANALYSIS_KEY 调用 DeepSeek Flash，筛选可另设 ZHIJIAN_DEEPSEEK_API_KEY。模型提取中文要点并复核，程序逐项匹配原文。仅投递给指定读者。旧 HN 保留在全部动态。

配置在[用户登录任务](/Users/huapingyu/Library/LaunchAgents/local.zhijian.money.plist)，日志见[运行记录](/Users/huapingyu/知涧2.0/evidence/money-daily/schedule.log)。已安装的任务无需重复安装。停用可执行 `launchctl bootout gui/$(id -u)/local.zhijian.money`，并移走该配置以免下次登录重新加载。恢复时将配置放回并执行 `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.zhijian.money.plist`。恢复数据库后需确认任务指定的本机用户编号仍对应同一读者。

## 本机使用

1. 打开[本机知涧](http://127.0.0.1:8788/)。若重启后未运行，打开[启动知涧](/Users/huapingyu/知涧2.0/启动知涧.command)。脚本使用 Docker Desktop 与 uv，启动数据库、Web 和调度进程。
2. 输入 2–32 个字符的用户名和至少 8 个字符的新密码。点“免费注册并进入”。之后可用同一组账号密码点“登录”。
3. 在“全部动态”点标题或“查看原文”。原站在新标签打开。没有模型凭据也可阅读已入列的内容。外链本身需要原站可达。
4. 需要编辑时，在这台 Mac 上打开[设置本机管理员](/Users/huapingyu/知涧2.0/设置本机管理员.command)，输入已注册的用户名和密码。密码不回显。看到成功提示后刷新[本机知涧](http://127.0.0.1:8788/)，导航会增加“待审稿件”。只有本机操作员能通过命令授予该角色。账号和密码无需回传。
5. 在[待审稿件](http://127.0.0.1:8788/?view=review)核对原文，勾选后点“发布选中稿件”。新动态仅在本机站内可见。重新审核同一网址的新版本才会更新公开内容。
6. 如需整理进展，先在[全部动态](http://127.0.0.1:8788/)查看文章编号。在待审页展开“整理事件与精选”，填写编号、事件名称、进展标题、推荐理由。填写精选日期可同时收录到当期。相同事件名称归为一组，相同进展标题更新已有记录。点“保存进展”后查看事件页。

## 运行与复现

在项目目录操作。首次运行由启动脚本生成本地随机凭据。阅读进程与定时采集分开，普通订阅由本机进程负责。普通订阅每日 10:00 和 22:00 采集（东八区）。按标题和作者筛选新工具、玩法与创作经历，按推文编号或规范网址去重，匹配项进入待审。发现页同日优先展示推文。AIHOT 未收录的推文和卡兹克文章不在覆盖范围。锁定单源租约，批次写入与游标推进同一事务。遇到网络或 5xx 最多即时重试两次，持续失败按 5、15、60 分钟延迟。发布按修订确认，分页使用时间和文章 ID。事件和每日精选由编辑维护，未做自动聚类或 AI 评分。

```sh
cd /Users/huapingyu/知涧2.0
./启动知涧.command --no-open
.venv/bin/python -m zhijian.worker --once
.venv/bin/python -m pytest -qs
.venv/bin/ruff check .
```

手动采集会实际访问源，新增内容待审。测试使用随机 PostgreSQL schema，结束自动清理。关停前先核对 evidence/web.pid 和 evidence/worker.pid 对应的进程仍为本项目，再向这两个进程发送 TERM，最后 docker compose stop。不要使用 down -v。

## 数据与证据

[首轮原件目录](/Users/huapingyu/知涧2.0/evidence/first)只留本机。初始空库备份 empty.dump，审核前 raw.dump，验收后 ready.dump。恢复时在新建空库验证，避免覆盖现有数据。

```sh
docker compose exec -T db createdb -U postgres zj_restore_check
docker compose exec -T db pg_restore --exit-on-error -U postgres -d zj_restore_check < evidence/first/ready.dump
docker compose exec -T db psql -U postgres zj_restore_check -c 'SELECT count(*) FROM publications'
```

[代码入口](/Users/huapingyu/知涧2.0/zhijian/worker.py) · [数据结构](/Users/huapingyu/知涧2.0/schema.sql) · [发布](/Users/huapingyu/知涧2.0/zhijian/editor.py) · [阅读与权限](/Users/huapingyu/知涧2.0/zhijian/web.py) · [隔离测试](/Users/huapingyu/知涧2.0/test_reading.py)

先看可用性，再考虑提速。公开部署前还需生产凭据、HTTPS、注册限流、备份和内容撤回机制。当前无外部部署，无 Redis、向量服务或云端模型调用。不要据此声称高并发性能、推荐效果或用户独立实现。

### 赚钱案例的三层阅读

首屏保留收费与收入摘要，商业拆解按买家、付费动机、收费、获客、收入与利润、难复制的条件和迁移机会组织。没有材料的推断项略过。两种投递方式均先提交原推，再按约 1300 字的七问提示生成完整 Markdown。独立补做命令为 `.venv/bin/python -m zhijian.deep_analysis --owner 4`，本机任务在采集前扫描缺失分析。网页搜索仍由 Codex 执行，拆解无需 Codex。私人启发只使用对应读者在本机设置的方向。模型离线时保留原推和事实，下次任务重试。已保存的分析按用户和内容版本复用。
