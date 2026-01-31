import logging
import re
import time
import urllib.parse
from dataclasses import dataclass
from typing import List, Set
from collections import deque
import json

from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.chrome.service import Service


import phonenumbers
from phonenumbers import (
    PhoneNumberMatcher,
    PhoneNumberFormat,
    is_valid_number,
    format_number,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@dataclass
class Result:
    url: str
    emails: List[str]
    phones: List[str]


class Parser:
    def __init__(self, url: str, max_pages: int = 50, delay: float = 1):
        self.url = url
        self.max_pages = max_pages
        self.delay = delay

        self.found_emails: Set[str] = set()
        self.found_phones: Set[str] = set()
        self.queue: deque = deque([self.url])
        self.visited: Set[str] = set()

        self.driver = self.init_driver()

    def init_driver(self):
        options = Options()
        options.add_argument("--headless=new")
        options.add_argument("--disable-gpu")
        options.add_argument("--no-sandbox")
        options.add_argument("--window-size=1920,1080")
        options.add_argument(
            "user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
        )

        service = Service(ChromeDriverManager().install())

        driver = webdriver.Chrome(
            service=service,
            options=options
        )

        driver.set_page_load_timeout(30)
        return driver

    def normalize_url(self, url: str) -> str:
        return urllib.parse.urljoin(self.url, url)

    def check_domain(self, full_url: str) -> bool:
        base = urllib.parse.urlparse(self.url)
        target = urllib.parse.urlparse(full_url)
        return base.netloc.lower() == target.netloc.lower()

    def extract_emails(self, text: str, soup: BeautifulSoup):
        email_pattern = r'\b[A-Z0-9._%+-]+@(?:[A-Z0-9-]+\.)+[A-Z]{2,}\b'
        emails = re.findall(email_pattern, text, re.IGNORECASE)
        self.found_emails.update(emails)

        for link in soup.find_all('a', href=True):
            href = link['href'].lower()
            if href.startswith("mailto:"):
                email = href[7:]
                if re.match(email_pattern, email, re.IGNORECASE):
                    self.found_emails.add(email)

    def extract_phones(self, text: str, soup: BeautifulSoup):
        text = text.replace("\xa0", " ")
        text = re.sub(r"\s+", " ", text)

        for match in PhoneNumberMatcher(text, None):
            num = match.number
            if is_valid_number(num):
                self.found_phones.add(
                    format_number(num, PhoneNumberFormat.INTERNATIONAL)
                )

        for link in soup.find_all("a", href=True):
            href = link["href"]
            if href.lower().startswith("tel:"):
                raw = href[4:].split("?")[0]
                try:
                    num = phonenumbers.parse(raw, "RU")
                    if is_valid_number(num):
                        self.found_phones.add(
                            format_number(num, PhoneNumberFormat.INTERNATIONAL)
                        )
                except phonenumbers.NumberParseException:
                    continue

    def extract_links(self, soup: BeautifulSoup):
        for link in soup.find_all("a", href=True):
            href = link["href"].strip()
            if not href:
                continue

            full_url = self.normalize_url(href)
            if (
                full_url
                and self.check_domain(full_url)
                and full_url not in self.visited
                and full_url not in self.queue
            ):
                self.queue.append(full_url)

    def parse(self) -> Result:
        pages = 0

        try:
            while self.queue and pages < self.max_pages:
                current_url = self.queue.popleft()
                if current_url in self.visited:
                    continue

                self.visited.add(current_url)
                pages += 1

                logger.info(f"{pages}/{self.max_pages}: {current_url}")

                try:
                    self.driver.get(current_url)

                    WebDriverWait(self.driver, 15).until(
                        EC.presence_of_element_located((By.TAG_NAME, "body"))
                    )

                    html = self.driver.page_source
                    soup = BeautifulSoup(html, "html.parser")
                    text = soup.get_text(separator=" ")

                    self.extract_emails(text, soup)
                    self.extract_phones(text, soup)
                    self.extract_links(soup)

                    time.sleep(self.delay)

                except Exception as e:
                    logger.warning(f"Ошибка {current_url}: {e}")

            result = Result(
                url=self.url,
                emails=list(self.found_emails),
                phones=list(self.found_phones),
            )

            with open("result.json", "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "url": self.url,
                        "emails": list(self.found_emails),
                        "phones": list(self.found_phones)
                    },
                    f,
                    ensure_ascii=False,
                    indent=2
                )
            logger.info("Результат был записан в файл result.json")
        finally:
            self.driver.quit()

        return result


if __name__ == "__main__":
    url = input("Введите url: ")
    parser = Parser(url=url)
    parser.parse()
