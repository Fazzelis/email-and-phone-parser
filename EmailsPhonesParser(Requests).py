import logging
import re
import time
import urllib.parse
from dataclasses import dataclass
import requests
from bs4 import BeautifulSoup
from typing import List, Set
from collections import deque
from phonenumbers import is_valid_number, PhoneNumberMatcher, PhoneNumberFormat, format_number
import phonenumbers
import json


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
@dataclass
class Result:
    url: str
    emails: List[str]
    phones: List[str]


class Parser:
    def __init__(
            self,
            url: str,
            max_pages: int = 50,
            delay: float = 1
    ):
        self.url = url
        self.max_pages = max_pages
        self.delay = delay
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows; Windows NT 6.1; WOW64; en-US) Gecko/20100101 Firefox/68.2"
        })
        self.found_emails: Set[str] = set()
        self.found_phones: Set[str] = set()
        self.queue: deque = deque([url])
        self.visited: Set[str] = set()

    def normalize_url(self, url: str) -> str:
        return urllib.parse.urljoin(self.url, url)

    def check_domain(self, full_url: str) -> bool:
        base_parsed = urllib.parse.urlparse(self.url)
        full_url_parsed = urllib.parse.urlparse(full_url)
        if (base_parsed.netloc.lower() == full_url_parsed.netloc.lower()) and (base_parsed.scheme.lower() == full_url_parsed.scheme.lower()):
            return True
        else:
            return False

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
        founded_phones = set()

        for match in PhoneNumberMatcher(text, None):
            number = match.number
            if is_valid_number(number):
                formatted = format_number(number, PhoneNumberFormat.INTERNATIONAL)
                founded_phones.add(formatted)

        for link in soup.find_all('a', href=True):
            href = link['href']
            if href.lower().startswith('tel:'):
                phone_raw = href[4:].split('?')[0]
                try:
                    number = phonenumbers.parse(phone_raw, None)
                    if is_valid_number(number):
                        formatted = format_number(number, PhoneNumberFormat.INTERNATIONAL)
                        founded_phones.add(formatted)
                except phonenumbers.NumberParseException:
                    pass

        self.found_phones.update(founded_phones)

    def extract_links(self, soup: BeautifulSoup):
        for link in soup.find_all('a', href=True):
            href = link['href'].strip()
            if href:
                full_url = self.normalize_url(url=href)
                if full_url and self.check_domain(full_url=full_url) and full_url not in self.visited and full_url not in self.queue:
                    self.queue.append(full_url)

    def parse(self) -> Result:
        pages_visited = 0
        if not self.url:
            return Result(self.url, [], [])
        try:
            while self.queue and pages_visited < self.max_pages:
                current_url = self.queue.popleft()
                if current_url in self.visited:
                    continue
                self.visited.add(current_url)
                pages_visited += 1

                logger.info(f"{pages_visited}/{self.max_pages}: парсинг {current_url}")
                try:
                    resource = self.session.get(current_url, timeout=10)
                    resource.raise_for_status()
                    soup = BeautifulSoup(resource.text, 'html.parser')
                    text_content = soup.get_text()
                    self.extract_emails(text=text_content, soup=soup)
                    self.extract_phones(text=text_content, soup=soup)
                    self.extract_links(soup=soup)
                    time.sleep(self.delay)

                except requests.RequestException as e:
                    logger.warning(f"Ошибка парсинга {current_url}: {e}")
                    continue
                except Exception as e:
                    logger.error(f"Ошибка: {e}")
                    continue
            logger.info(f"Парсинг завершен. Результат:\nurl: {self.url}\nemails: {self.found_emails}\nphones: {self.found_phones}")
        except Exception as e:
            logger.error(f"Ошибка: {e}")

        result = Result(
            url=self.url,
            emails=list(self.found_emails),
            phones=list(self.found_phones)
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
        return result


if __name__ == "__main__":
    url = input("Введите url: ")
    parser = Parser(url=url)
    parser.parse()
