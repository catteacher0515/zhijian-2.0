"""Local selection for AIHOT's public RSS. No requests to linked sites."""

import re
from html.parser import HTMLParser
from urllib.parse import urlsplit

CHANNELS = {
    "hot": "https://aihot.news/feed.xml",
    "stream": "https://aihot.news/feed/all.xml",
}
TOPICS = {
    "x": "推特",
    "money": "赚钱方式",
    "tool": "产品与工具",
    "play": "有趣玩法",
    "maker": "创作实录",
    "khazix": "卡兹克",
}


class Original(HTMLParser):
    def __init__(self):
        super().__init__()
        self.href = None
        self.url = None

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.href = dict(attrs).get("href")

    def handle_endtag(self, tag):
        if tag == "a":
            self.href = None

    def handle_data(self, data):
        if self.href and data.strip() == "阅读原文":
            self.url = self.href


def classify(title, author):
    if not re.search("融资|财报|估值|股价|收购", title) and re.search(
        "赚钱|变现|月入|接单|副业|首单|第一桶金|付费用户|首位客户|摆摊|卖出|盈利模式|生意经|月收入|首次付费",
        title,
    ):
        return "money"
    if "数字生命卡兹克" in author:
        return "maker" if re.search("复原|做出|创作|作品|变现", title) else "play"
    if re.search(
        "融资|收购|估值|财报|离职|辞职|人事|监管|诉讼|行业报告|研究[：表]|论文|基准测试|跑分|泄露|系统卡|漏洞|投资|预测|排行榜|裁员|股价|训练集|封禁|资助|峰会|起诉|企业级|数据平台|高并发工作流|数据工程",
        title,
    ):
        return None
    if re.search(
        "创作者|独立开发|一人公司|个人开发|赚到|做出|做了个|我的作品|从零|复盘|背后的故事|如何用.+做",
        title,
    ):
        return "maker"
    if re.search(
        "玩法|演示|工作流|实测|教程|使用方法|实时改歌|音频概览|提示词|代查|一键|手把手|用.+做|制作视频|生成视频|生成音乐|拍电影|复刻|动作大片",
        title,
    ):
        return "play"
    if re.search(
        "论文|数据中心|芯片|模型权重|推理内核|交互模型|发布.{0,28}模型|训练|团队|企业|平台战略|多模态模型|Bench|INTELLECT-",
        title,
        re.IGNORECASE,
    ):
        return None
    if re.search(
        "插件|工具|上线|新功能|全量开放|开放体验|上架|全球推送|语音输入|推出.{0,16}(应用|命令|助手)|开源项目|发布.{0,12}(应用|软件|编辑器)|新增.{0,12}(功能|模式)",
        title,
    ):
        return "tool"
    return None


def extract(item, title):
    parser = Original()
    body = item.get("summary", "")
    parser.feed(body)
    if not parser.url:
        raise ValueError("missing original")
    url = parser.url
    u = urlsplit(url)
    author = item.get("author_detail", {}).get("name", "")[:80]
    handle = None
    if u.hostname in {"x.com", "www.x.com", "twitter.com", "www.twitter.com"}:
        m = re.fullmatch(r"/([a-zA-Z0-9_]{1,15})/status/([0-9]+)/?", u.path)
        if not m:
            raise ValueError("bad tweet")
        handle, post = m.groups()
        url = f"https://x.com/{handle}/status/{post}"
    topic = classify(title, author)
    return (
        url,
        body.split("🔗")[0],
        {"topic": topic, "byline": author, "handle": handle, "via": item.link},
    )
