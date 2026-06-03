#!/usr/bin/env python3
"""
日本の企業サイトでContact Form 7を使用しているサイトを検出し、
連絡先情報をリストアップするプログラム
"""

import argparse
import csv
import json
import logging
import random
import re
import sys
import time
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

try:
    import requests
    from bs4 import BeautifulSoup
except ImportError:
    print("必要なパッケージをインストールしてください:")
    print("  pip install -r requirements-scraper.txt")
    sys.exit(1)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger(__name__)

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0",
]

REQUEST_DELAY_MIN = 2.0
REQUEST_DELAY_MAX = 5.0


@dataclass
class SiteInfo:
    url: str
    company_name: str = ""
    has_cf7: bool = False
    phone: list[str] = field(default_factory=list)
    email: list[str] = field(default_factory=list)
    fax: list[str] = field(default_factory=list)
    address: str = ""
    contact_page: str = ""
    description: str = ""


class CF7Scraper:
    def __init__(self, delay_min: float = REQUEST_DELAY_MIN, delay_max: float = REQUEST_DELAY_MAX):
        self.session = requests.Session()
        self.delay_min = delay_min
        self.delay_max = delay_max

    def _get_headers(self) -> dict:
        return {
            "User-Agent": random.choice(USER_AGENTS),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "ja,en-US;q=0.7,en;q=0.3",
            "Accept-Encoding": "gzip, deflate",
            "Connection": "keep-alive",
        }

    def _polite_delay(self):
        time.sleep(random.uniform(self.delay_min, self.delay_max))

    def _check_robots_txt(self, base_url: str) -> bool:
        try:
            robots_url = urllib.parse.urljoin(base_url, "/robots.txt")
            resp = self.session.get(robots_url, headers=self._get_headers(), timeout=10)
            if resp.status_code == 200:
                text = resp.text.lower()
                if "disallow: /" in text and "user-agent: *" in text:
                    lines = text.split("\n")
                    in_wildcard = False
                    for line in lines:
                        line = line.strip()
                        if line == "user-agent: *":
                            in_wildcard = True
                        elif line.startswith("user-agent:"):
                            in_wildcard = False
                        elif in_wildcard and line == "disallow: /":
                            return False
        except Exception:
            pass
        return True

    def fetch_page(self, url: str, timeout: int = 15) -> Optional[BeautifulSoup]:
        try:
            resp = self.session.get(url, headers=self._get_headers(), timeout=timeout, allow_redirects=True)
            resp.raise_for_status()
            resp.encoding = resp.apparent_encoding or "utf-8"
            return BeautifulSoup(resp.text, "lxml")
        except Exception as e:
            log.warning("ページ取得失敗 %s: %s", url, e)
            return None

    def detect_cf7(self, soup: BeautifulSoup, html_text: str = "") -> bool:
        if not html_text and soup:
            html_text = str(soup)

        cf7_signatures = [
            "wpcf7-form",
            "wpcf7-submit",
            "wpcf7-text",
            "wpcf7-email",
            "wpcf7-textarea",
            "_wpcf7",
            "contact-form-7",
            "/plugins/contact-form-7/",
            "wpcf7-response-output",
        ]
        text_lower = html_text.lower()
        return any(sig in text_lower for sig in cf7_signatures)

    def detect_wordpress(self, soup: BeautifulSoup, html_text: str = "") -> bool:
        if not html_text and soup:
            html_text = str(soup)
        text_lower = html_text.lower()
        wp_signatures = [
            "wp-content",
            "wp-includes",
            "wp-json",
            'name="generator" content="wordpress',
            "/xmlrpc.php",
        ]
        return any(sig in text_lower for sig in wp_signatures)

    def extract_contact_info(self, soup: BeautifulSoup, url: str) -> SiteInfo:
        info = SiteInfo(url=url)
        html_text = str(soup)

        # Company name from <title>
        title_tag = soup.find("title")
        if title_tag:
            title = title_tag.get_text(strip=True)
            for sep in ["|", "｜", "-", "–", "—", ":", "："]:
                if sep in title:
                    info.company_name = title.split(sep)[0].strip()
                    break
            if not info.company_name:
                info.company_name = title.strip()

        # OG site name
        og_name = soup.find("meta", attrs={"property": "og:site_name"})
        if og_name and og_name.get("content"):
            info.company_name = og_name["content"].strip()

        # Description
        desc_tag = soup.find("meta", attrs={"name": "description"})
        if desc_tag and desc_tag.get("content"):
            info.description = desc_tag["content"].strip()[:200]

        text_content = soup.get_text()

        # Phone numbers (Japanese formats)
        phone_patterns = [
            r"(?:TEL|電話|tel|Tel|ＴＥＬ)[：:\s]*([0-9０-９]{2,4}[-ー－][0-9０-９]{2,4}[-ー－][0-9０-９]{3,4})",
            r"(?:TEL|電話|tel|Tel|ＴＥＬ)[：:\s]*(0[0-9]{1,3}[-ー－][0-9]{2,4}[-ー－][0-9]{3,4})",
            r"(?:TEL|電話|tel|Tel|ＴＥＬ)[：:\s]*(0\d{9,10})",
        ]
        for pattern in phone_patterns:
            matches = re.findall(pattern, text_content)
            for m in matches:
                normalized = self._normalize_number(m)
                if normalized and normalized not in info.phone:
                    info.phone.append(normalized)

        if not info.phone:
            general_phone = re.findall(
                r"(0[0-9]{1,3}[-ー－][0-9]{2,4}[-ー－][0-9]{3,4})", text_content
            )
            for m in general_phone:
                normalized = self._normalize_number(m)
                if normalized and normalized not in info.phone and len(normalized) >= 10:
                    info.phone.append(normalized)

        # FAX
        fax_patterns = [
            r"(?:FAX|fax|Fax|ＦＡＸ)[：:\s]*([0-9０-９]{2,4}[-ー－][0-9０-９]{2,4}[-ー－][0-9０-９]{3,4})",
            r"(?:FAX|fax|Fax|ＦＡＸ)[：:\s]*(0[0-9]{1,3}[-ー－][0-9]{2,4}[-ー－][0-9]{3,4})",
        ]
        for pattern in fax_patterns:
            matches = re.findall(pattern, text_content)
            for m in matches:
                normalized = self._normalize_number(m)
                if normalized and normalized not in info.fax:
                    info.fax.append(normalized)

        # Email
        email_pattern = r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}"
        emails_found = re.findall(email_pattern, html_text)
        exclude = {"wpcf7", "example.com", "example.co.jp", "sentry.io", "w3.org", "schema.org", "gravatar.com"}
        for e in emails_found:
            e_lower = e.lower()
            if not any(x in e_lower for x in exclude) and e_lower not in info.email:
                info.email.append(e_lower)

        # Address (Japanese postal code pattern)
        addr_patterns = [
            r"〒?\s*([0-9０-９]{3}[-ー－][0-9０-９]{4})\s*([一-鿿぀-ゟ゠-ヿA-Za-z0-9０-９\-ー－　 ]{5,50})",
            r"((?:東京都|北海道|(?:京都|大阪)府|.{2,3}県)[^\n\r<]{5,60})",
        ]
        for pattern in addr_patterns:
            match = re.search(pattern, text_content)
            if match:
                info.address = re.sub(r"\s+", " ", match.group(0).strip())[:100]
                break

        info.has_cf7 = self.detect_cf7(soup, html_text)
        return info

    def _normalize_number(self, number: str) -> str:
        trans = str.maketrans("０１２３４５６７８９ー－", "0123456789--")
        return number.translate(trans).strip()

    def find_contact_page(self, soup: BeautifulSoup, base_url: str) -> Optional[str]:
        contact_keywords = [
            "contact", "お問い合わせ", "お問合せ", "問い合わせ",
            "inquiry", "otoiawase", "toiawase", "ask",
        ]
        for link in soup.find_all("a", href=True):
            href = link["href"].lower()
            text = link.get_text(strip=True).lower()
            combined = href + " " + text
            if any(kw in combined for kw in contact_keywords):
                full_url = urllib.parse.urljoin(base_url, link["href"])
                if urllib.parse.urlparse(full_url).netloc == urllib.parse.urlparse(base_url).netloc:
                    return full_url
        return None

    def analyze_site(self, url: str) -> Optional[SiteInfo]:
        if not url.startswith("http"):
            url = "https://" + url

        parsed = urllib.parse.urlparse(url)
        base_url = f"{parsed.scheme}://{parsed.netloc}"

        if not self._check_robots_txt(base_url):
            log.info("robots.txtでブロック: %s", base_url)
            return None

        self._polite_delay()

        soup = self.fetch_page(url)
        if not soup:
            return None

        info = self.extract_contact_info(soup, url)

        if not info.has_cf7:
            if self.detect_wordpress(soup):
                contact_url = self.find_contact_page(soup, url)
                if contact_url:
                    self._polite_delay()
                    contact_soup = self.fetch_page(contact_url)
                    if contact_soup:
                        contact_info = self.extract_contact_info(contact_soup, url)
                        if contact_info.has_cf7:
                            info.has_cf7 = True
                            info.contact_page = contact_url
                            if not info.phone:
                                info.phone = contact_info.phone
                            if not info.email:
                                info.email = contact_info.email
                            if not info.address:
                                info.address = contact_info.address

        if not info.has_cf7:
            return None

        if not info.contact_page:
            contact_url = self.find_contact_page(soup, url)
            if contact_url:
                info.contact_page = contact_url

        return info

    def search_google(self, query: str, num_results: int = 20) -> list[str]:
        """Google検索でURLを取得（HTMLパース方式）"""
        urls = []
        seen = set()

        for start in range(0, num_results, 10):
            params = urllib.parse.urlencode({
                "q": query,
                "start": start,
                "num": 10,
                "hl": "ja",
                "gl": "jp",
            })
            search_url = f"https://www.google.com/search?{params}"

            self._polite_delay()
            try:
                resp = self.session.get(
                    search_url,
                    headers={
                        **self._get_headers(),
                        "Referer": "https://www.google.com/",
                    },
                    timeout=15,
                )
                soup = BeautifulSoup(resp.text, "lxml")

                for a_tag in soup.find_all("a", href=True):
                    href = a_tag["href"]
                    # Extract real URL from Google's redirect
                    if href.startswith("/url?"):
                        parsed = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
                        if "q" in parsed:
                            real_url = parsed["q"][0]
                            domain = urllib.parse.urlparse(real_url).netloc
                            if domain and domain not in seen and not any(
                                x in domain for x in ["google.", "youtube.", "wikipedia.", "amazon.", "facebook.", "twitter."]
                            ):
                                seen.add(domain)
                                urls.append(real_url)

            except Exception as e:
                log.warning("Google検索エラー (start=%d): %s", start, e)

            if len(urls) >= num_results:
                break

        return urls[:num_results]

    def run_with_search(self, queries: list[str], max_results: int = 30) -> list[SiteInfo]:
        log.info("Google検索でサイトを収集中...")
        all_urls = []
        seen_domains = set()

        for query in queries:
            log.info("検索クエリ: %s", query)
            urls = self.search_google(query, num_results=max_results)
            for url in urls:
                domain = urllib.parse.urlparse(url).netloc
                if domain not in seen_domains:
                    seen_domains.add(domain)
                    all_urls.append(url)

        log.info("合計 %d サイトを検出", len(all_urls))
        return self._analyze_urls(all_urls)

    def run_with_urls(self, urls: list[str]) -> list[SiteInfo]:
        log.info("指定された %d サイトを分析中...", len(urls))
        return self._analyze_urls(urls)

    def _analyze_urls(self, urls: list[str]) -> list[SiteInfo]:
        results = []
        for i, url in enumerate(urls, 1):
            log.info("[%d/%d] 分析中: %s", i, len(urls), url)
            try:
                info = self.analyze_site(url)
                if info:
                    results.append(info)
                    log.info("  → CF7検出! 会社名: %s", info.company_name or "(不明)")
            except Exception as e:
                log.warning("  → エラー: %s", e)
        return results


def save_csv(results: list[SiteInfo], output_path: str):
    with open(output_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow([
            "URL", "会社名", "電話番号", "FAX", "メールアドレス",
            "住所", "お問い合わせページ", "説明",
        ])
        for r in results:
            writer.writerow([
                r.url,
                r.company_name,
                " / ".join(r.phone),
                " / ".join(r.fax),
                " / ".join(r.email),
                r.address,
                r.contact_page,
                r.description,
            ])
    log.info("CSV保存: %s (%d件)", output_path, len(results))


def save_json(results: list[SiteInfo], output_path: str):
    data = [asdict(r) for r in results]
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    log.info("JSON保存: %s (%d件)", output_path, len(results))


def print_results(results: list[SiteInfo]):
    if not results:
        print("\nContact Form 7を使用しているサイトは見つかりませんでした。")
        return

    print(f"\n{'='*80}")
    print(f"  Contact Form 7 使用サイト一覧 ({len(results)}件)")
    print(f"{'='*80}\n")

    for i, r in enumerate(results, 1):
        print(f"--- [{i}] {r.company_name or '(会社名不明)'} ---")
        print(f"  URL:          {r.url}")
        if r.phone:
            print(f"  電話番号:     {', '.join(r.phone)}")
        if r.fax:
            print(f"  FAX:          {', '.join(r.fax)}")
        if r.email:
            print(f"  メール:       {', '.join(r.email)}")
        if r.address:
            print(f"  住所:         {r.address}")
        if r.contact_page:
            print(f"  問合せページ: {r.contact_page}")
        if r.description:
            print(f"  説明:         {r.description[:80]}...")
        print()


def main():
    parser = argparse.ArgumentParser(
        description="日本企業サイトのContact Form 7使用状況を調査",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
使用例:
  # Google検索で自動的にサイトを探す
  python cf7_scraper.py --search

  # 検索クエリをカスタマイズ
  python cf7_scraper.py --search --query "東京 IT企業 お問い合わせ"

  # URLリストを指定
  python cf7_scraper.py --urls urls.txt

  # 単一サイトを分析
  python cf7_scraper.py --site https://example.co.jp

  # 結果をCSVに保存
  python cf7_scraper.py --search --output results.csv
        """,
    )

    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--search", action="store_true", help="Google検索でサイトを自動収集")
    mode.add_argument("--urls", type=str, help="URLリストファイル（1行1URL）")
    mode.add_argument("--site", type=str, help="単一サイトのURLを指定")

    parser.add_argument("--query", type=str, nargs="+", help="検索クエリ（--search時）")
    parser.add_argument("--max-results", type=int, default=30, help="検索結果の最大取得数（デフォルト: 30）")
    parser.add_argument("--output", "-o", type=str, help="出力ファイル（.csv or .json）")
    parser.add_argument("--delay-min", type=float, default=REQUEST_DELAY_MIN, help="リクエスト間の最小待機秒数")
    parser.add_argument("--delay-max", type=float, default=REQUEST_DELAY_MAX, help="リクエスト間の最大待機秒数")
    parser.add_argument("--verbose", "-v", action="store_true", help="詳細ログ")

    args = parser.parse_args()

    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)

    scraper = CF7Scraper(delay_min=args.delay_min, delay_max=args.delay_max)

    if args.search:
        queries = args.query or [
            "日本 企業 お問い合わせ WordPress",
            "日本 会社 contact form 7",
            "株式会社 WordPress お問い合わせフォーム",
            "日本 IT企業 WordPress サイト",
        ]
        results = scraper.run_with_search(queries, max_results=args.max_results)

    elif args.urls:
        url_file = Path(args.urls)
        if not url_file.exists():
            log.error("ファイルが見つかりません: %s", args.urls)
            sys.exit(1)
        urls = [line.strip() for line in url_file.read_text().splitlines() if line.strip() and not line.startswith("#")]
        results = scraper.run_with_urls(urls)

    elif args.site:
        info = scraper.analyze_site(args.site)
        results = [info] if info else []

    print_results(results)

    if args.output:
        output_path = args.output
        if output_path.endswith(".json"):
            save_json(results, output_path)
        else:
            if not output_path.endswith(".csv"):
                output_path += ".csv"
            save_csv(results, output_path)

    return 0 if results else 1


if __name__ == "__main__":
    sys.exit(main())
