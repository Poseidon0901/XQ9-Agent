import json
import re
import urllib.parse
from datetime import datetime

import trafilatura
from bs4 import BeautifulSoup
from curl_cffi import requests
from rich.console import Console

from core.logs import get_log_manager
from tools.web_utils import get_domain

TRUSTED_DOMAINS = {
    "github.com",
    "gitlab.com",
    "bitbucket.org",
    "stackoverflow.com",
    "stackexchange.com",
    "reddit.com",
    "medium.com",
    "dev.to",
    "wikipedia.org",
    "wikimedia.org",
    "archive.org",
    "gov",
    "edu",
    "mozilla.org",
    "python.org",
    "pypi.org",
    "npmjs.com",
    "docker.com",
    "kubernetes.io",
    "cnn.com",
    "bbc.com",
    "reuters.com",
    "ap.org",
    "nytimes.com",
    "wsj.com",
    "bloomberg.com",
    "economist.com",
    "nature.com",
    "science.org",
    "arxiv.org",
    "ieee.org",
    "acm.org",
    "springer.com",
    "elsevier.com",
    "jstor.org",
    "google.com",
    "youtube.com",
    "amazon.com",
    "microsoft.com",
    "apple.com",
}

TITLE_SUSPICIOUS_PATTERNS = {
    r"(?i)domain\s*(for\s*sale|is\s*for\s*sale|parking|parked)": 15,
    r"(?i)buy\s*this\s*domain": 15,
    r"(?i)domain\s*name\s*(is\s*for\s*sale|for\s*sale)": 15,
    r"(?i)parked\s*domain": 12,
    r"(?i)coming\s*soon": 8,
    r"(?i)website\s*for\s*sale": 15,
    r"(?i)under\s*construction": 6,
    r"(?i)this\s*domain\s*may\s*be\s*for\s*sale": 15,
    r"(?i)parking\s*page": 12,
    r"(?i)sponsored\s*listings": 10,
    r"(?i)advertisement": 5,
    r"(?i)buy\s*now": 5,
    r"(?i)premium\s*domain": 10,
}

CONTENT_SUSPICIOUS_PATTERNS = {
    r"(?i)domain\s*(for\s*sale|is\s*for\s*sale|parking|parked)": 15,
    r"(?i)buy\s*this\s*domain": 15,
    r"(?i)this\s*domain\s*is\s*for\s*sale": 15,
    r"(?i)domain\s*name\s*is\s*for\s*sale": 15,
    r"(?i)parked\s*domain": 12,
    r"(?i)domain\s*parking": 10,
    r"(?i)this\s*web\s*page\s*is\s*parked": 12,
    r"(?i)the\s*domain\s*is\s*parked": 12,
    r"(?i)sponsored\s*listings": 10,
    r"(?i)click\s*here\s*to\s*purchase": 10,
    r"(?i)buy\s*now\s*domain": 15,
    r"(?i)check\s*availability": 6,
    r"(?i)search\s*for\s*other\s*domains": 5,
    r"(?i)ad\s*by": 5,
    r"(?i)advertisement": 5,
    r"(?i)this\s*website\s*is\s*for\s*sale": 12,
    r"(?i)make\s*an\s*offer": 10,
}

DOMAIN_SALE_PATTERNS = {
    "forsale.godaddy.com": 30,
    "forsale.namecheap.com": 30,
    "sedo.com": 30,
    "afternic.com": 30,
    "dan.com": 30,
}

HIGH_TRUST_TLDS = {".gov", ".edu", ".mil"}
REDIRECT_SALE_SCORE = 20

SUSPICIOUS_DOMAINS = {
    "sedoparking.com": 20,
    "parkingcrew.net": 20,
    "parklogic.com": 20,
    "domainparkingserver.com": 20,
    "parkingpage.com": 18,
    "afternic.com": 18,
    "dan.com": 18,
    "sedo.com": 18,
    "undeveloped.com": 18,
    "bodis.com": 20,
    "above.com": 18,
    "internettraffic.com": 18,
    "domainmarket.com": 18,
    "buydomains.com": 18,
    "hugedomains.com": 18,
    "googlesyndication.com": 10,
    "doubleclick.net": 10,
}

REGISTRAR_DOMAINS = {
    "godaddy.com": 15,
    "namecheap.com": 12,
    "namebright.com": 15,
    "epik.com": 15,
    "dynadot.com": 15,
}

URL_SUSPICIOUS_PATTERNS = (
    (r"parking", 5),
    (r"forsale", 8),
    (r"buydomain", 8),
    (r"domainsale", 8),
)

SUSPICIOUS_THRESHOLD = 25
TRUSTED_SUSPICIOUS_THRESHOLD = 50
SAFE_THRESHOLD = 8
MAX_REDIRECTS = 10

CHALLENGE_MARKERS = (
    "just a moment...",
    "cf-chl",
    "cf_chl_opt",
    "challenge-platform",
    "attention required! | cloudflare",
    "checking your browser before accessing",
    "enable javascript and cookies to continue",
)

JS_REDIRECT_PATTERNS = [
    r'(?:^|[;{}])\s*(?:window\.)?location(?:\.href)?\s*=\s*[\'"]([^\'"]+)[\'"]',
    r'(?:^|[;{}])\s*(?:window\.)?location\.(?:replace|assign)\(\s*[\'"]([^\'"]+)[\'"]',
]
JS_SCRIPT_TYPES = {
    "",
    "text/javascript",
    "application/javascript",
    "application/x-javascript",
    "text/ecmascript",
    "application/ecmascript",
    "module",
}
JS_CONDITIONAL_OR_HANDLER_RE = re.compile(
    r"\b(?:if\s*\(|else\b|addEventListener\s*\(|on(?:click|change|submit)\s*=|function\s+\w+\s*\()",
    re.IGNORECASE,
)
MAX_META_REFRESH_SECONDS = 15
MAX_REDIRECT_STUB_TEXT_CHARS = 500
TEXT_MIME_TYPES = {
    "application/json",
    "application/xml",
    "application/xhtml+xml",
    "application/javascript",
    "application/x-javascript",
    "application/yaml",
    "application/x-yaml",
    "application/toml",
}
NON_TEXT_MIME_PREFIXES = ("image/", "audio/", "video/", "font/")

MODULE_NAME = "open_url"
DEFAULT_MAX_CHARS = 15000
TRUNCATION_SUFFIX = "\n\n... [Content truncated]"

log_manager = get_log_manager()


def _is_text_content_type(mime_type: str) -> bool:
    if not mime_type:
        return True
    if mime_type.startswith(NON_TEXT_MIME_PREFIXES):
        return False
    if mime_type.startswith("text/") or mime_type in TEXT_MIME_TYPES:
        return True
    return mime_type.endswith(("+json", "+xml"))


def _extract_response_body(
    response: requests.Response, mime_type: str
) -> tuple[str, str]:
    """Return (title, text) according to response MIME type."""
    is_html = mime_type in ("text/html", "application/xhtml+xml") or (
        not mime_type
        and bool(re.search(r"<!doctype\s+html|<html\b", response.text[:1024], re.IGNORECASE))
    )
    if is_html:
        soup = BeautifulSoup(response.text, "html.parser")
        title = " ".join(soup.title.get_text(" ", strip=True).split()) if soup.title else ""
        return title, extract_text_from_html(response.text, max_chars=None)

    if mime_type == "application/json" or mime_type.endswith("+json"):
        try:
            return "", json.dumps(response.json(), ensure_ascii=False, indent=2)
        except Exception:
            return "", response.text

    return "", response.text


def _resolve_redirect_url(base_url: str, raw_url: str) -> str | None:
    candidate = raw_url.strip()
    if not candidate or candidate.startswith("#") or "${" in candidate or "{{" in candidate:
        return None
    resolved = urllib.parse.urljoin(base_url, candidate)
    parsed = urllib.parse.urlparse(resolved)
    if parsed.scheme not in ("http", "https"):
        return None
    return resolved


def detect_html_redirect(html: str, base_url: str) -> str | None:
    soup = BeautifulSoup(html, "html.parser")

    meta_refresh = soup.find("meta", attrs={"http-equiv": re.compile(r"refresh", re.IGNORECASE)})
    if meta_refresh:
        content = meta_refresh.get("content", "")
        if isinstance(content, list):
            content = content[0] if content else ""
        delay_match = re.match(r"^\s*(\d+)", content)
        if not delay_match or int(delay_match.group(1)) <= MAX_META_REFRESH_SECONDS:
            match = re.search(r'url\s*=\s*[\'"]?([^\'";]+)', content, re.IGNORECASE)
            if match:
                resolved = _resolve_redirect_url(base_url, match.group(1))
                if resolved:
                    return resolved

    scripts: list[str] = []
    for tag in soup.find_all("script"):
        if tag.get("src"):
            continue
        raw_type = tag.get("type") or ""
        if isinstance(raw_type, list):
            raw_type = raw_type[0] if raw_type else ""
        script_type = raw_type.split(";")[0].strip().lower()
        if script_type in JS_SCRIPT_TYPES:
            script_body = tag.get_text()
            if script_body and script_body.strip():
                scripts.append(script_body)

    if not scripts:
        return None

    for non_visible in soup(["script", "style", "noscript"]):
        non_visible.decompose()
    visible_text = soup.get_text(separator=" ", strip=True)
    if len(visible_text) > MAX_REDIRECT_STUB_TEXT_CHARS:
        return None

    for script_body in scripts:
        cleaned = re.sub(r"/\*[\s\S]*?\*/", "", script_body)
        if JS_CONDITIONAL_OR_HANDLER_RE.search(cleaned):
            continue
        for pattern in JS_REDIRECT_PATTERNS:
            match = re.search(pattern, cleaned, re.IGNORECASE | re.MULTILINE)
            if match:
                resolved = _resolve_redirect_url(base_url, match.group(1))
                if resolved:
                    return resolved

    return None


def is_trusted_domain(domain: str) -> bool:
    if not domain:
        return False
    d = domain.lower()
    if d in TRUSTED_DOMAINS:
        return True
    for trusted in TRUSTED_DOMAINS:
        if d.endswith(f".{trusted}"):
            return True
    for tld in HIGH_TRUST_TLDS:
        if d.endswith(tld):
            return True
    return False


def _match_domain_score(
    domain_lower: str, mapping: dict[str, int]
) -> tuple[str, int] | None:
    for candidate, score in mapping.items():
        if domain_lower == candidate or domain_lower.endswith(f".{candidate}"):
            return candidate, score
    return None


def _best_pattern_match(
    text: str,
    patterns: dict[str, int] | tuple[tuple[str, int], ...],
) -> tuple[str, int] | None:
    items = patterns.items() if isinstance(patterns, dict) else patterns
    best: tuple[str, int] | None = None
    for pattern, score in items:
        if re.search(pattern, text) and (best is None or score > best[1]):
            best = (pattern, score)
    return best


def calculate_suspicious_score(
    title: str,
    snippet: str,
    url: str,
    domain: str | None = None,
    original_url: str | None = None,
    domain_trusted: bool = False,
) -> tuple[int, list[str]]:
    if domain is None:
        domain = get_domain(url)
    if original_url is None:
        original_url = url

    total_score = 0
    details: list[str] = []

    domain_lower = domain.lower()
    url_lower = url.lower()
    original_domain = get_domain(original_url).lower()

    if domain_trusted:
        total_score -= 10
        details.append(f"Trusted domain '{domain}': -10")

    sale_match = _match_domain_score(domain_lower, DOMAIN_SALE_PATTERNS)
    suspicious_match = (
        None if sale_match is not None else _match_domain_score(domain_lower, SUSPICIOUS_DOMAINS)
    )
    if sale_match is not None:
        sale_domain, score = sale_match
        total_score += score
        details.append(f"Domain sale provider '{sale_domain}': +{score}")
    elif suspicious_match is not None:
        suspicious_domain, score = suspicious_match
        total_score += score
        details.append(f"Suspicious domain '{domain}' matches '{suspicious_domain}': +{score}")

    if original_domain != domain_lower:
        if sale_match is not None:
            total_score += REDIRECT_SALE_SCORE
            details.append(
                f"Redirected from '{original_domain}' to domain-sale provider "
                f"'{domain_lower}': +{REDIRECT_SALE_SCORE}"
            )
        elif suspicious_match is not None:
            total_score += REDIRECT_SALE_SCORE
            details.append(
                f"Redirected from '{original_domain}' to suspicious domain "
                f"'{domain_lower}': +{REDIRECT_SALE_SCORE}"
            )
        else:
            registrar_match = _match_domain_score(domain_lower, REGISTRAR_DOMAINS)
            if registrar_match is not None:
                reg_domain, reg_score = registrar_match
                same_registrar = (
                    original_domain == reg_domain
                    or original_domain.endswith(f".{reg_domain}")
                )
                if not same_registrar:
                    total_score += reg_score + REDIRECT_SALE_SCORE
                    details.append(
                        f"Redirected from '{original_domain}' to registrar "
                        f"'{domain_lower}': +{reg_score + REDIRECT_SALE_SCORE}"
                    )

    if title:
        title_match = _best_pattern_match(title, TITLE_SUSPICIOUS_PATTERNS)
        if title_match is not None:
            pattern, score = title_match
            total_score += score
            details.append(f"Title pattern '{pattern}': +{score}")

    if snippet:
        content_match = _best_pattern_match(snippet[:5000], CONTENT_SUSPICIOUS_PATTERNS)
        if content_match is not None:
            pattern, score = content_match
            total_score += score
            details.append(f"Content pattern '{pattern}': +{score}")

    url_match = _best_pattern_match(url_lower, URL_SUSPICIOUS_PATTERNS)
    if url_match is not None:
        pattern, score = url_match
        total_score += score
        details.append(f"URL pattern '{pattern}': +{score}")

    if title:
        if len(title) < 10:
            total_score += 3
            details.append(f"Title too short ({len(title)} chars): +3")
        elif len(title) > 20:
            total_score -= 2
            details.append("Title has reasonable length: -2")

    if snippet and len(snippet) > 200:
        total_score -= 3
        details.append("Content has reasonable length: -3")

    return max(0, total_score), details


def _detect_challenge(html: str, status_code: int) -> bool:
    if status_code not in (403, 503):
        return False
    low = html[:8000].lower()
    return any(marker in low for marker in CHALLENGE_MARKERS)


def _log(url: str, result: dict) -> None:
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines = [
        "",
        "=" * 70,
        f"[{ts}] OPEN URL: {url}",
        "=" * 70,
        f"Status: {result.get('status', 'unknown')}",
    ]
    if result.get("final_url") and result["final_url"] != url:
        lines.append(f"Final URL: {result['final_url']}")
    if "suspicious_score" in result:
        lines.append(f"Suspicious Score: {result['suspicious_score']}")
    if result.get("error"):
        lines.append(f"ERROR: {result['error']}")

    body = result.get("content", "") or ""
    lines.append(f"Content Length: {len(body)} characters")
    if body:
        lines += ["", "-" * 50, "CONTENT:", "-" * 50, body]

    log_manager.write_log(MODULE_NAME, "\n".join(lines) + "\n")


def _extract_text_with_bs4(html_content: str) -> str:
    soup = BeautifulSoup(html_content, "html.parser")
    for element in soup(["script", "style", "nav", "header", "footer", "aside"]):
        element.decompose()
    text = soup.get_text(separator="\n", strip=True)
    lines = [line.strip() for line in text.split("\n") if line.strip()]
    return "\n".join(lines)


def _truncate_text(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + TRUNCATION_SUFFIX


def extract_text_from_html(
    html_content: str, max_chars: int | None = DEFAULT_MAX_CHARS
) -> str:
    if not html_content or not html_content.strip():
        return ""

    text: str | None
    try:
        text = trafilatura.extract(html_content)
    except Exception:
        text = None

    if text and text.strip():
        lines = [line.strip() for line in text.split("\n") if line.strip()]
        text = "\n".join(lines)
    else:
        text = _extract_text_with_bs4(html_content)

    if max_chars is not None:
        text = _truncate_text(text, max_chars)
    return text


def _quote_preserving_percent(text: str, safe: str) -> str:
    parts = re.split(r"(%[0-9A-Fa-f]{2})", text)
    return "".join(
        part if re.fullmatch(r"%[0-9A-Fa-f]{2}", part) else urllib.parse.quote(part, safe=safe)
        for part in parts
    )


def _fix_wikipedia_url(url: str, console: Console) -> str:
    try:
        parsed = urllib.parse.urlparse(url)
        host = (parsed.hostname or "").lower()
        if host != "wikipedia.org" and not host.endswith(".wikipedia.org"):
            return url
        match = re.search(r"^/wiki/(.+)$", parsed.path)
        if not match:
            return url
        title = match.group(1)
        encoded = _quote_preserving_percent(title, safe="_()-.:/,")
        if encoded == title:
            return url
        fixed = urllib.parse.urlunparse(parsed._replace(path=f"/wiki/{encoded}"))
        console.print(f"[dim]URL fixed:[/dim] {fixed}")
        return fixed
    except Exception as e:
        console.print(f"[dim]URL fix error: {e}[/dim]")
        return url


def _fetch_response(
    session: requests.Session,
    target_url: str,
    original_url: str,
    console: Console,
) -> tuple[requests.Response | None, dict | None]:
    """Fetch a URL and return (response, None), or (None, error_result) on failure."""
    try:
        response = session.get(target_url, timeout=15, allow_redirects=True)
    except requests.exceptions.TooManyRedirects:
        console.print("[red]Too many redirects[/red]")
        result = {
            "url": original_url,
            "error": "Too many redirects",
            "content": "",
            "status": "error",
        }
        _log(original_url, result)
        return None, result

    if response.status_code >= 400:
        if _detect_challenge(response.text, response.status_code):
            console.print(
                f"[red]Blocked by anti-bot challenge[/red] (HTTP {response.status_code})"
            )
            result = {
                "url": original_url,
                "final_url": response.url,
                "error": "Blocked by anti-bot JS challenge (Cloudflare-like). "
                "Try an alternative source; retrying the same URL will not help.",
                "content": "",
                "status": "blocked",
            }
            _log(original_url, result)
            return None, result

        console.print(f"[red]HTTP {response.status_code}:[/red] {response.text[:100]}")
        result = {
            "url": original_url,
            "final_url": response.url,
            "error": f"HTTP {response.status_code}: {response.text[:200]}",
            "content": "",
            "status": "error",
        }
        _log(original_url, result)
        return None, result

    return response, None


def open_url(
    url: str,
    console: Console,
    max_chars: int = DEFAULT_MAX_CHARS,
) -> dict:
    console.print(f"[yellow]Opening URL:[/yellow] {url}")

    original_url = url
    url = _fix_wikipedia_url(url, console)
    if url != original_url:
        console.print(f"[dim]Original: {original_url}[/dim]")
        console.print(f"[dim]Fixed: {url}[/dim]")

    session: requests.Session | None = None
    try:
        session = requests.Session(impersonate="chrome120")
        session.max_redirects = MAX_REDIRECTS

        response, error_result = _fetch_response(session, url, original_url, console)
        if error_result is not None:
            return error_result

        final_url = response.url
        if final_url != url:
            console.print(f"[dim]Redirected to:[/dim] {final_url}")

        redirect_chain = [original_url]
        if final_url != original_url:
            redirect_chain.append(final_url)

        for _ in range(MAX_REDIRECTS):
            ctype = response.headers.get("content-type", "").lower()
            if "text/html" not in ctype:
                break
            redirect_url = detect_html_redirect(response.text, response.url)
            if not redirect_url or redirect_url in redirect_chain:
                if redirect_url in redirect_chain:
                    console.print(f"[red]Redirect loop detected:[/red] {redirect_url}")
                break

            console.print(f"[dim]HTML redirect detected:[/dim] {response.url} → {redirect_url}")
            redirect_chain.append(redirect_url)

            response, error_result = _fetch_response(
                session, redirect_url, original_url, console
            )
            if error_result is not None:
                return error_result

        final_url = response.url
        mime_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
        raw_content = getattr(response, "content", None)
        is_binary_payload = isinstance(raw_content, bytes) and (
            b"\x00" in raw_content[:1024]
            or (not mime_type and raw_content.startswith(b"%PDF-"))
        )
        if not _is_text_content_type(mime_type) or is_binary_payload:
            content_label = mime_type or "binary"
            console.print(f"[yellow]Unsupported non-text content type:[/yellow] {content_label}")
            result = {
                "url": original_url,
                "final_url": final_url,
                "error": f"Unsupported non-text content type: {content_label}",
                "content": "",
                "status": "error",
            }
            _log(original_url, result)
            return result

        final_domain = get_domain(final_url)
        final_domain_trusted = is_trusted_domain(final_domain)
        if final_domain_trusted:
            console.print(f"[green]Domain is trusted:[/green] {final_domain}")

        title, text = _extract_response_body(response, mime_type)

        suspicious_score, score_details = calculate_suspicious_score(
            title=title,
            snippet=text,
            url=final_url,
            domain=final_domain,
            original_url=original_url,
            domain_trusted=final_domain_trusted,
        )

        console.print(f"[dim]Suspicious score: {suspicious_score}[/dim]")
        for detail in score_details:
            console.print(f"[dim]  {detail}[/dim]")

        threshold = TRUSTED_SUSPICIOUS_THRESHOLD if final_domain_trusted else SUSPICIOUS_THRESHOLD
        if suspicious_score >= threshold:
            console.print(
                f"[red]Domain parking detected:[/red] Score {suspicious_score} >= {threshold}"
            )
            result = {
                "url": original_url,
                "final_url": final_url,
                "error": f"This appears to be a domain parking/sale page "
                f"(score: {suspicious_score})",
                "content": "",
                "status": "parking",
                "suspicious_score": suspicious_score,
                "score_details": score_details,
            }
            _log(original_url, result)
            return result

        if suspicious_score >= SAFE_THRESHOLD and not final_domain_trusted:
            console.print(
                f"[yellow]Page has some suspicious indicators:[/yellow] Score {suspicious_score}"
            )
        else:
            console.print(f"[green]Page appears safe:[/green] Score {suspicious_score}")

        text = _truncate_text(text, max_chars)

        result = {
            "url": original_url,
            "final_url": final_url,
            "content": text,
            "status": "success",
            "suspicious_score": suspicious_score,
            "score_details": score_details,
        }
        _log(original_url, result)
        return result

    except requests.exceptions.Timeout:
        console.print("[red]Timeout[/red]")
        result = {"url": original_url, "error": "Timeout", "content": "", "status": "timeout"}
        _log(original_url, result)
        return result
    except Exception as e:
        console.print(f"[red]Open URL failed:[/red] {e!s}")
        result = {"url": original_url, "error": str(e), "content": "", "status": "error"}
        _log(original_url, result)
        return result
    finally:
        if session is not None:
            session.close()
