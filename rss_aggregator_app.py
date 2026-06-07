import feedparser
import os
from dotenv import load_dotenv
from textual.app import App, ComposeResult
from textual.containers import HorizontalGroup, VerticalScroll, Horizontal
from textual.screen import Screen
from textual.widgets import Footer, Header, Static, Button, Input
from html.parser import HTMLParser
from supabase import create_client
import uuid
import requests
from bs4 import BeautifulSoup
import markdownify

load_dotenv()
supabase_url = os.getenv("SUPABASE_URL")
supabase_api_key = os.getenv("SUPABASE_API_KEY")
supabase_client = create_client(supabase_url, supabase_api_key)

cached_webpage_content = dict()

class HTMLStripper(HTMLParser):
    def __init__(self):
        super().__init__()
        self.text = []

    def handle_data(self, d):
        self.text.append(d)

    def get_text(self):
        return ''.join(self.text)


class ArticleScreen(Screen):
    def __init__(self, article_dict: dict):
        super().__init__()
        self.article_dict = article_dict

    def compose(self) -> ComposeResult:
        yield Header()
        yield Footer()
        yield Static(self.article_dict["title"], classes="article-title")
        yield Static(self.article_dict["link"])
        yield Static(self.article_dict["published"])
        yield Static(fetch_full_view(self, self.article_dict["link"]))
        yield Static(self.article_dict["summary"], classes="article-body")
        yield Button("Back", id="back-btn", classes="article-full-view")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "back-btn":
            self.app.pop_screen()


class ArticleBookmarkButton(Button):
    def __init__(self, label: str, article_dict: dict, **kwargs):
        super().__init__(label, **kwargs)
        self.article_dict = article_dict


class ArticleViewButton(Button):
    def __init__(self, label: str, article_dict: dict, **kwargs):
        super().__init__(label, **kwargs)
        self.article_dict = article_dict


class Article(Static):
    def __init__(self, article_id: str = None, title: str = None, link: str = None, published: str = None, summary: str = None):
        super().__init__(id=article_id, classes="article-green")
        self.article_id = article_id
        self.title = title
        self.link = link
        self.published = published
        self.summary = summary

    def compose(self) -> ComposeResult:
        article = {
            "article_id": self.article_id,  # add this
            "title": self.title or "Untitled",
            "link": self.link or "",
            "published": self.published or "",
            "summary": self.summary or "",
        }
        yield Static(article["title"] + '\n\n' + article["link"] + '\n\n' + article["published"] + '\n\n' + article["summary"], classes="article-purple", markup=False)
        with HorizontalGroup():
            yield ArticleViewButton("View", article_dict=article, id=f"view-{self.article_id}")
            yield ArticleBookmarkButton("Bookmark", article_dict=article, id=f"bookmarkButton-{self.article_id}")

class Feed(HorizontalGroup):
    def compose(self) -> ComposeResult:
        rss_sources = []
        default_source = ["https://googleprojectzero.blogspot.com/feeds/posts/default"]
        try:
            rss_feed_sources_response = supabase_client.table("rss_feed_sources").select("*").execute()
            rss_sources = [source["rss_feed_link"] for source in rss_feed_sources_response.data]
            self.notify("✅ Successfully retrieved RSS sources")
        except Exception as e:
            self.notify("❌ Failed to retrieve RSS sources, using default RSS source" + str(e))
            rss_sources = default_source

        with VerticalScroll():
            for link in rss_sources:
                feed = feedparser.parse(link)
                for entry in feed.entries:
                    article_id = "article-" + str(uuid.uuid4())
                    yield Article(article_id=article_id, title=entry.title, link=entry.link, published=entry.published, summary=entry.summary)
        
        with Horizontal(id="input_bar"):
            yield Input(placeholder="Add RSS feed URL...", id="rss_input")
            yield Button("Add RSS Link", id="add_feed_btn")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if isinstance(event.button, ArticleBookmarkButton):
            bookmark_article(self, article_dict=event.button.article_dict)

        if isinstance(event.button, ArticleViewButton):
            self.app.push_screen(ArticleScreen(article_dict=event.button.article_dict))

        if isinstance(event.button.id, "add_feed_btn"):
            input_value = self.query_one("#rss_input", Input).value
            supabase_client.table("rss_feed_sources").upsert(input_value).execute()


class SecurityApp(App):
    """A Textual app to manage stopwatches."""

    CSS_PATH = "app-style.tcss"
    BINDINGS = [("d", "toggle_dark", "Toggle dark mode")]


    def compose(self) -> ComposeResult:
        """Create child widgets for the app."""
        yield Header()
        yield Footer()
        yield Feed()

    def action_toggle_dark(self) -> None:
        """An action to toggle dark mode."""
        self.theme = (
            "textual-dark" if self.theme == "textual-light" else "textual-light"
        )


def strip_html(html: str) -> str:
    s = HTMLStripper()
    s.feed(html)
    return s.get_text()


def bookmark_article(self, article_dict: dict) -> None:
    data = {
        "article_id": article_dict["article_id"],
        "title": article_dict["title"],
        "link": article_dict["link"],
        "published": article_dict["published"],
        "summary": article_dict["summary"],
    }
    try:
        supabase_client.table("bookmarked_articles").upsert(data).execute()
    except Exception as e:
        self.notify("❌ Failed to bookmark article" + str(e))
        return

    self.notify("✅ Article bookmarked")


def fetch_full_view(self, url: str) -> str:
    try:
        return cached_webpage_content[url]
    except KeyError:
        content = fetch_as_markdown(self, url)
        cached_webpage_content[url] = content
        return content


def fetch_as_markdown(self, url: str) -> str:
    try:
        response = requests.get(url, timeout=5, headers={"User-Agent": "Mozilla/5.0"})
    except requests.exceptions.Timeout:
        self.notify("Article too large to load, please view with the provided link 🐘")
        return "bad url"

    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")

    for tag in soup.select("nav, header, footer, script, style, aside, img, video, audio, iframe, svg"):
        tag.decompose()

    content = soup.select_one("article, main, .post-content, .entry-content") or soup.body
    return markdownify.markdownify(str(content), heading_style="ATX", strip=["a"])


app = SecurityApp()
if __name__ == "__main__":
    app.run()