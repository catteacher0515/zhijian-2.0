# 知涧 2.0 · 本地阅读版

独立 Python 项目。采集 AIHOT 精选与全部动态两份公开 RSS，暂停直接采集 GitHub、OpenAI 和 Hugging Face，原有内容仍在全部动态，未导入旧版。Web 只监听本机 8788。PostgreSQL 17 使用独立的 zhijian-v2 Docker Compose 卷和本机 55438 端口。不要删除数据卷或随意重新生成 .env。

## 本机使用

1. 打开[本机知涧](http://127.0.0.1:8788/)。若重启后未运行，打开[启动知涧](/Users/huapingyu/知涧2.0/启动知涧.command)。脚本使用 Docker Desktop 与 uv，启动数据库、Web 和调度进程。
2. 输入 2–32 个字符的用户名和至少 8 个字符的新密码。点“免费注册并进入”。之后可用同一组账号密码点“登录”。
3. 在“全部动态”点标题或“查看原文”。原站在新标签打开。没有模型凭据也可阅读已入列的内容。外链本身需要原站可达。
4. 需要编辑时，在这台 Mac 上打开[设置本机管理员](/Users/huapingyu/知涧2.0/设置本机管理员.command)，输入已注册的用户名和密码。密码不回显。看到成功提示后刷新[本机知涧](http://127.0.0.1:8788/)，导航会增加“待审稿件”。只有本机操作员能通过命令授予该角色。账号和密码无需回传。
5. 在[待审稿件](http://127.0.0.1:8788/?view=review)核对原文，勾选后点“发布选中稿件”。新动态仅在本机站内可见。重新审核同一网址的新版本才会更新公开内容。
6. 如需整理进展，先在[全部动态](http://127.0.0.1:8788/)查看文章编号。在待审页展开“整理事件与精选”，填写编号、事件名称、进展标题、推荐理由。填写精选日期可同时收录到当期。相同事件名称归为一组，相同进展标题更新已有记录。点“保存进展”后查看事件页。

## 运行与复现

在项目目录操作。首次运行由启动脚本生成本地随机凭据。阅读进程与定时采集分开，未安装开机服务。调度每分钟检查，正常源每小时一次。按标题和作者筛选新工具、玩法与创作经历，按推文编号或规范网址去重，匹配项进入待审。发现页同日优先展示推文。AIHOT 未收录的推文和卡兹克文章不在覆盖范围。锁定单源租约，批次写入与游标推进同一事务。遇到网络或 5xx 最多即时重试两次，持续失败按 5、15、60 分钟延迟。发布按修订确认，分页使用时间和文章 ID。事件和每日精选由编辑维护，未做自动聚类或 AI 评分。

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

先看可用性，再考虑提速。公开部署前还需生产凭据、HTTPS、注册限流、备份和内容撤回机制。当前无外部部署，无 Redis、向量服务、Agent 或模型调用。不要据此声称高并发性能、推荐效果或用户独立实现。
