#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""教材内容查询工具。

优先调用本地教材 MCP（默认 http://127.0.0.1:8080/mcp）：
  1. initialize
  2. notifications/initialized
  3. tools/call -> get_textbook_content

MCP 不可用、超时、返回错误或未命中时，自动切换到互联网检索，
返回公开可查的教材目录、单元位置与教材分析摘录，并标注来源。

只使用标准库；输出 UTF-8。用法示例：

  python scripts/textbook_tool.py --stage 初中 --grade 八年级 --subject 物理 \
      --textbook-version 人教版 --semester 上册 --chapter "第五章 透镜及其应用" --json

  python scripts/textbook_tool.py --stage 初中 --grade 8 --subject 道德与法治 \
      --semester 上册 --chapter "9 树立总体国家安全观"
"""

from __future__ import annotations

import argparse
import base64
import html as html_lib
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

DEFAULT_MCP_URL = os.environ.get("TEXTBOOK_MCP_URL", "http://127.0.0.1:8080/mcp")
DEFAULT_MCP_TIMEOUT = float(os.environ.get("TEXTBOOK_MCP_TIMEOUT", "15"))
DEFAULT_WEB_TIMEOUT = float(os.environ.get("TEXTBOOK_WEB_TIMEOUT", "12"))
WEB_ENABLED = os.environ.get("TEXTBOOK_WEB_FALLBACK", "1") != "0"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)

CN_DIGITS = {"一": "1", "二": "2", "三": "3", "四": "4", "五": "5",
             "六": "6", "七": "7", "八": "8", "九": "9", "十": "10"}


class McpError(RuntimeError):
    """MCP 调用失败。"""


# --------------------------------------------------------------------------
# MCP 客户端
# --------------------------------------------------------------------------

def _parse_sse(raw: str) -> list[dict]:
    """把 SSE 或普通 JSON 响应统一解析成 JSON 对象列表。"""
    raw = raw.strip()
    if not raw:
        return []
    if raw.startswith("{") or raw.startswith("["):
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise McpError(f"响应不是合法 JSON：{exc}") from exc
        return data if isinstance(data, list) else [data]

    events, current = [], []
    for line in raw.splitlines():
        if line.startswith("data:"):
            current.append(line[5:].lstrip())
        elif not line.strip() and current:
            events.append("\n".join(current))
            current = []
    if current:
        events.append("\n".join(current))

    parsed = []
    for event in events:
        if event.strip() in ("", "[DONE]"):
            continue
        try:
            data = json.loads(event)
        except json.JSONDecodeError:
            continue
        parsed.append(data)
    return parsed


def _post(url: str, payload: dict, session_id: str | None,
          timeout: float) -> tuple[list[dict], str | None]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "User-Agent": f"textbook-tool/1.0 ({USER_AGENT})",
    }
    if session_id:
        headers["Mcp-Session-Id"] = session_id
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", errors="replace")
            new_session = response.headers.get("Mcp-Session-Id") or session_id
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise McpError(f"HTTP {exc.code}：{detail}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise McpError(f"无法连接 MCP：{exc}") from exc
    return _parse_sse(raw), new_session


def _pick_response(messages: list[dict], request_id: int) -> dict:
    for message in messages:
        if message.get("id") == request_id:
            return message
    if messages:
        return messages[-1]
    raise McpError("MCP 返回空响应")


def call_mcp(args: argparse.Namespace) -> dict:
    """调用教材 MCP，返回规范化后的结果。"""
    init_id, call_id = 1, 2
    messages, session = _post(
        args.mcp_url,
        {
            "jsonrpc": "2.0",
            "id": init_id,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "textbook-tool", "version": "1.0"},
            },
        },
        None,
        args.timeout,
    )
    init = _pick_response(messages, init_id)
    if "error" in init:
        raise McpError(f"initialize 失败：{init['error']}")

    # 标准 MCP 握手；部分轻量服务端不接受该通知，失败不影响后续调用。
    try:
        _post(args.mcp_url, {"jsonrpc": "2.0", "method": "notifications/initialized"},
              session, args.timeout)
    except McpError:
        pass

    tool_args = {
        "stage": args.stage,
        "grade": normalize_grade(args.grade),
        "subject": args.subject,
        "semester": args.semester or args.volume,
        "chapter": args.chapter or args.lesson_title,
    }
    tool_args = {key: value for key, value in tool_args.items() if value}

    messages, _ = _post(
        args.mcp_url,
        {
            "jsonrpc": "2.0",
            "id": call_id,
            "method": "tools/call",
            "params": {"name": "get_textbook_content", "arguments": tool_args},
        },
        session,
        args.timeout,
    )
    response = _pick_response(messages, call_id)
    if "error" in response:
        raise McpError(f"tools/call 失败：{response['error']}")

    result = response.get("result") or {}
    if result.get("isError"):
        raise McpError("工具返回 isError=true")

    normalized = normalize_mcp_result(result, tool_args)
    normalized["source"] = f"MCP get_textbook_content（{args.mcp_url}）"
    return normalized


def normalize_mcp_result(result: dict, tool_args: dict) -> dict:
    texts: list[str] = []
    for block in result.get("content") or []:
        if isinstance(block, dict) and block.get("type") == "text" and block.get("text"):
            texts.append(block["text"])
        elif isinstance(block, str):
            texts.append(block)
    structured = result.get("structuredContent")

    payload = None
    for text in texts:
        try:
            payload = json.loads(text)
            break
        except json.JSONDecodeError:
            continue

    output: dict = {
        "status": "ok",
        "mode": "mcp",
        "request": tool_args,
        "source": f"MCP get_textbook_content（{DEFAULT_MCP_URL}）",
    }
    if isinstance(structured, dict) and structured:
        output["data"] = structured
    if isinstance(payload, dict):
        output["data"] = payload
        status = str(payload.get("status", "")).lower()
        if status in {"not_found", "partial", "error"}:
            output["status"] = status
    elif isinstance(payload, list):
        output["data"] = payload
    elif texts:
        output["content_text"] = "\n\n".join(texts).strip()
    else:
        output["status"] = "not_found"
        output["note"] = "MCP 返回为空"
    return output


def mcp_failed(result: dict) -> bool:
    if result.get("status") in {"error", "not_found"}:
        return True
    if result.get("status") == "partial":
        return False
    data = result.get("data")
    if isinstance(data, dict):
        if not data:
            return True
        meaningful = {k: v for k, v in data.items() if k not in {"status", "source", "request"}}
        if not meaningful:
            return True
    text = result.get("content_text")
    return text is not None and len(text.strip()) < 20


# --------------------------------------------------------------------------
# 联网回退
# --------------------------------------------------------------------------

class PageText(HTMLParser):
    """抽取网页正文块，跳过脚本、样式、导航与页脚。"""

    SKIP = {"script", "style", "noscript", "nav", "header", "footer", "form", "aside"}
    KEEP = {"p", "li", "h1", "h2", "h3", "td"}

    def __init__(self) -> None:
        super().__init__()
        self.depth = 0
        self.buffer: list[str] = []
        self.blocks: list[str] = []
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in self.SKIP:
            self.depth += 1
        elif tag == "title":
            self._in_title = True

    def handle_endtag(self, tag: str) -> None:
        if tag in self.SKIP and self.depth:
            self.depth -= 1
        elif tag == "title":
            self._in_title = False
        elif tag in self.KEEP:
            self._flush()

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data.strip()
            return
        if self.depth:
            return
        self.buffer.append(data)

    def _flush(self) -> None:
        text = re.sub(r"\s+", " ", "".join(self.buffer)).strip()
        if len(text) >= 20:
            self.blocks.append(text)
        self.buffer = []

    def close(self) -> None:
        super().close()
        self._flush()


def fetch(url: str, timeout: float) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                                   "Accept-Language": "zh-CN,zh;q=0.9"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        charset = response.headers.get_content_charset() or "utf-8"
        return response.read().decode(charset, errors="replace")


def decode_bing_link(url: str) -> str:
    """还原 Bing 跳转链接里的真实地址。"""
    if "bing.com/ck/a" not in url:
        return url
    match = re.search(r"[?&]u=a1([^&]+)", url)
    if not match:
        return url
    token = match.group(1)
    token += "=" * (-len(token) % 4)
    try:
        return base64.urlsafe_b64decode(token).decode("utf-8", errors="ignore")
    except Exception:
        return url


def bing_search(query: str, timeout: float) -> list[dict]:
    url = "https://www.bing.com/search?" + urllib.parse.urlencode(
        {"q": query, "setlang": "zh-CN", "ensearch": "0"}
    )
    page = fetch(url, timeout)
    results = []
    for chunk in re.split(r'<li class="b_algo"', page)[1:6]:
        link = re.search(r'<h2[^>]*>\s*<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', chunk, re.S)
        if not link:
            continue
        href = html_lib.unescape(link.group(1))
        title = re.sub(r"<[^>]+>", "", link.group(2))
        snippet_match = re.search(r"<p[^>]*>(.*?)</p>", chunk, re.S)
        snippet = re.sub(r"<[^>]+>", "", snippet_match.group(1)) if snippet_match else ""
        results.append({
            "title": html_lib.unescape(title).strip(),
            "url": decode_bing_link(href),
            "snippet": html_lib.unescape(re.sub(r"\s+", " ", snippet)).strip(),
        })
    return results


def sogou_search(query: str, timeout: float) -> list[dict]:
    """中文检索优先用搜狗：直链多、教材目录类结果召回较好。"""
    url = "https://www.sogou.com/web?" + urllib.parse.urlencode({"query": query})
    page = fetch(url, timeout)
    if "antispider" in page or "请输入验证码" in page or "访问过于频繁" in page:
        raise McpError("搜狗触发访问限制")
    results = []
    for chunk in re.split(r'<div class="vrwrap"', page)[1:8]:
        link = re.search(r'<h3[^>]*>\s*<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', chunk, re.S)
        if not link:
            continue
        href = html_lib.unescape(link.group(1))
        if href.startswith("/link"):
            href = "https://www.sogou.com" + href
        title = re.sub(r"<[^>]+>", "", link.group(2))
        snippet_match = re.search(r'<div[^>]+summary[^>]*>(.*?)</div>', chunk, re.S)
        snippet = re.sub(r"<[^>]+>", "", snippet_match.group(1)) if snippet_match else ""
        if not title.strip() or title.strip() in {"其他人还搜了"}:
            continue
        results.append({
            "title": html_lib.unescape(title).strip(),
            "url": href,
            "snippet": html_lib.unescape(re.sub(r"\s+", " ", snippet)).strip(),
        })
    return results


GOOD_DOMAINS = ("pep.com.cn", "smartedu.cn", "mypep.cn", "dzkbw.com",
                "renjiaoshe.com", "51jiaoxi.com", "zxxk.com", "21cnjy.com",
                "sxsxksw.com", "jiaoxi")
BAD_DOMAINS = ("baike.baidu.com", "zhidao.baidu.com", "wenku.so.com",
               "docin.com", "book118.com", "renrendoc.com", "so.com")


def rank_results(results: list[dict], terms: list[str]) -> list[dict]:
    """按关键词命中、来源类型和是否站点首页排序，过滤明显无关项。"""
    ranked = []
    for item in results:
        text = f"{item.get('title', '')} {item.get('snippet', '')}"
        value = sum(len(term) for term in terms if term and term in text)
        domain = urllib.parse.urlparse(item.get("url", "")).netloc.lower()
        if any(good in domain for good in GOOD_DOMAINS):
            value += 6
        if any(bad in domain for bad in BAD_DOMAINS):
            value -= 8
        path = urllib.parse.urlparse(item.get("url", "")).path
        if path in ("", "/"):
            value -= 5
        item["_score"] = value
        ranked.append(item)
    ranked.sort(key=lambda item: -item["_score"])
    filtered = [item for item in ranked if item["_score"] > 0]
    return filtered or ranked[:2]


def extract_excerpt(url: str, keywords: list[str], timeout: float,
                    limit: int = 700) -> str:
    try:
        page = fetch(url, timeout)
    except Exception:
        return ""
    parser = PageText()
    try:
        parser.feed(page)
        parser.close()
    except Exception:
        return ""
    blocks = [block for block in parser.blocks if 30 <= len(block) <= 800]
    scored = []
    for block in blocks:
        value = sum(len(keyword) for keyword in keywords if keyword and keyword in block)
        if value:
            scored.append((value, block))
    if not scored:
        return ""
    selected = [block for _, block in sorted(scored, key=lambda item: -item[0])[:5]]
    return " ".join(selected)[:limit]


def chapter_terms(args: argparse.Namespace) -> list[str]:
    source = " ".join(filter(None, [args.chapter, args.lesson_title, args.unit]))
    terms = []
    for word in re.split(r"[\s,，、;；:：]+", source):
        word = word.strip()
        if len(word) >= 2 and word not in terms:
            terms.append(word)
    return terms[:12]


def build_queries(args: argparse.Namespace) -> list[str]:
    edition = args.textbook_version or ""
    grade = args.grade or ""
    subject = args.subject or ""
    semester = args.semester or args.volume or ""
    chapter = args.chapter or args.lesson_title or ""
    unit = args.unit or ""
    topic = chapter or unit
    queries = [
        f"{edition} {grade}{semester}{subject} {topic} 目录 单元",
        f"{edition} {grade}{subject} {topic} 教材分析 单元位置",
        f"{topic} {subject} 教材 课文 例题 教学设计",
    ]
    cleaned = []
    for query in queries:
        query = re.sub(r"\s+", " ", query).strip()
        if query and query not in cleaned:
            cleaned.append(query)
    return cleaned


def web_fallback(args: argparse.Namespace, reason: str) -> dict:
    queries = build_queries(args)
    terms = chapter_terms(args)
    results, errors = [], []

    for index, query in enumerate(queries[:2]):
        found = []
        try:
            found = sogou_search(query, args.web_timeout)
        except Exception as exc:
            errors.append(f"搜狗：{exc}")
        if len(found) < 3:
            try:
                found += bing_search(query, args.web_timeout)
            except Exception as exc:
                errors.append(f"Bing：{exc}")
        for item in found:
            if any(item["url"] == existing["url"] for existing in results):
                continue
            results.append(item)
        if len(results) >= 8:
            break

    results = rank_results(results, terms)[:4]
    for item in results:
        item["excerpt"] = extract_excerpt(item["url"], terms, args.web_timeout)
        item.pop("_score", None)

    if not results:
        return {
            "status": "error",
            "mode": "web",
            "request": request_echo(args),
            "fallback_reason": reason,
            "errors": errors,
            "suggested_queries": queries,
            "next_action": "agent_websearch",
            "note": "MCP 与脚本联网检索均不可用；请用联网搜索按 suggested_queries 检索，或使用教师提供的教材材料，并标注待核对。",
        }

    return {
        "status": "partial",
        "mode": "web",
        "request": request_echo(args),
        "fallback_reason": reason,
        "source": "互联网检索（教材目录/教材分析公开资料）",
        "results": results,
        "errors": errors,
        "suggested_queries": queries,
        "note": "以下为联网检索结果，用于补足教材位置与内容结构；页码、版本与原文需核对，不整段复制教材正文。",
    }


# --------------------------------------------------------------------------
# 其他
# --------------------------------------------------------------------------

def normalize_grade(grade: str | None) -> str:
    if not grade:
        return ""
    grade = grade.strip()
    match = re.fullmatch(r"([一二三四五六七八九十])年级", grade)
    if match:
        return CN_DIGITS[match.group(1)]
    return grade


def request_echo(args: argparse.Namespace) -> dict:
    return {
        "stage": args.stage,
        "grade": args.grade,
        "subject": args.subject,
        "semester": args.semester or args.volume,
        "chapter": args.chapter or args.lesson_title,
    }


def print_text(result: dict) -> None:
    print(f"状态：{result.get('status')}　方式：{result.get('mode')}")
    if result.get("fallback_reason"):
        print(f"MCP 回退原因：{result['fallback_reason']}")
    data = result.get("data")
    if isinstance(data, dict):
        for key, value in data.items():
            if isinstance(value, (dict, list)):
                print(f"{key}：{json.dumps(value, ensure_ascii=False)}")
            else:
                print(f"{key}：{value}")
    if result.get("content_text"):
        print(result["content_text"])
    for item in result.get("results", []):
        print(f"\n- {item.get('title')}\n  {item.get('url')}\n  {item.get('snippet', '')}")
        if item.get("excerpt"):
            print(f"  摘录：{item['excerpt'][:300]}")
    if result.get("note"):
        print(f"\n说明：{result['note']}")
    if result.get("suggested_queries"):
        print("建议检索词：" + "；".join(result["suggested_queries"]))


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="教材内容查询：本地 MCP 优先，失败自动联网检索。")
    parser.add_argument("--stage", default="", help="学段：小学/初中/高中")
    parser.add_argument("--grade", default="", help="年级：8 或 八年级")
    parser.add_argument("--subject", default="", help="学科")
    parser.add_argument("--textbook-version", default="", help="教材版本，如人教版")
    parser.add_argument("--semester", default="", help="册次：上册/下册/必修一")
    parser.add_argument("--volume", default="", help="semester 的别名")
    parser.add_argument("--chapter", default="", help="章节或课题，如“9 树立总体国家安全观”")
    parser.add_argument("--lesson-title", default="", help="chapter 的别名")
    parser.add_argument("--unit", default="", help="单元名称")
    parser.add_argument("--mcp-url", default=DEFAULT_MCP_URL, help="MCP 地址")
    parser.add_argument("--timeout", type=float, default=DEFAULT_MCP_TIMEOUT, help="MCP 超时秒数")
    parser.add_argument("--web-timeout", type=float, default=DEFAULT_WEB_TIMEOUT, help="联网检索超时秒数")
    parser.add_argument("--no-fallback", action="store_true", help="MCP 失败时不联网检索")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--out", default="", help="把结果写入文件")
    return parser.parse_args(argv)


def run(args: argparse.Namespace) -> dict:
    reason = ""
    result = None
    try:
        result = call_mcp(args)
        if mcp_failed(result):
            reason = result.get("note") or f"MCP 状态为 {result.get('status')}，内容为空或不完整"
    except McpError as exc:
        reason = str(exc)

    if reason and not args.no_fallback and WEB_ENABLED:
        return web_fallback(args, reason)

    if result is None:
        return {
            "status": "error",
            "mode": "mcp",
            "request": request_echo(args),
            "fallback_reason": reason,
            "next_action": "agent_websearch",
            "suggested_queries": build_queries(args),
            "note": "MCP 不可用且已禁用联网回退；请联网检索或使用教师提供的教材材料。",
        }
    if reason:
        result["fallback_reason"] = reason
        result["suggested_queries"] = build_queries(args)
    return result


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    result = run(args)
    output = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            handle.write(output)
    if args.json or args.out:
        print(output)
    else:
        print_text(result)
    return 0 if result.get("status") in {"ok", "partial"} else 1


if __name__ == "__main__":
    raise SystemExit(main())