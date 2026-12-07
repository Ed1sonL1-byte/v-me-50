"""Resolve portrait covers from the source article for each recommended film."""

from collections import OrderedDict, defaultdict
import re
from threading import Lock
from time import monotonic
from urllib.parse import unquote, urlsplit, urlunsplit

import httpx

from ..models import RecommendationResponse


def wikipedia_article(source: str | None) -> tuple[str, str] | None:
    if not source:
        return None
    try:
        url = urlsplit(source)
    except ValueError:
        return None
    if (url.scheme != "https" or not re.fullmatch(r"[a-z][a-z0-9-]*\.wikipedia\.org", url.netloc)
            or not url.path.startswith("/wiki/")):
        return None
    title = unquote(url.path.removeprefix("/wiki/")).replace("_", " ")
    return (url.netloc, title) if title and "|" not in title else None


class WikipediaPosters:
    def __init__(self) -> None:
        self.client = httpx.Client(
            timeout=httpx.Timeout(2.0, connect=1.0),
            headers={"User-Agent": "VMe50/0.1 (student movie recommender; https://github.com/Ed1sonL1-byte/v-me-50)"},
        )
        self._cache: OrderedDict[str, tuple[float, str | None]] = OrderedDict()
        self._lock = Lock()

    def enrich(self, response: RecommendationResponse) -> None:
        pending = defaultdict(list)
        now = monotonic()
        for movie in response.recommendations:
            if movie.poster_url or not re.fullmatch(r"Q[1-9]\d*", movie.movie_id):
                continue
            article = wikipedia_article(movie.source_url)
            if article is None:
                continue
            host, title = article
            with self._lock:
                cached = self._cache.get(movie.movie_id)
                if cached and cached[0] > now:
                    self._cache.move_to_end(movie.movie_id)
                    movie.poster_url = cached[1]
                    continue
            pending[host].append((title, movie))

        for host, movies in pending.items():
            try:
                covers = self._lookup(host, [title for title, _ in movies])
            except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
                continue
            with self._lock:
                for _, movie in movies:
                    movie.poster_url = covers.get(movie.movie_id)
                    self._cache[movie.movie_id] = (now + 3600, movie.poster_url)
                    self._cache.move_to_end(movie.movie_id)
                while len(self._cache) > 512:
                    self._cache.popitem(last=False)

    def _lookup(self, host: str, titles: list[str]) -> dict[str, str]:
        result = self.client.get(f"https://{host}/w/api.php", params={
            "action": "query", "format": "json", "formatversion": 2, "redirects": 1,
            "prop": "pageimages|pageprops", "ppprop": "wikibase_item", "pilicense": "any",
            "pithumbsize": 330, "pilimit": len(titles), "titles": "|".join(titles),
        })
        result.raise_for_status()
        covers = {}
        for page in result.json()["query"]["pages"]:
            image = page.get("thumbnail") or {}
            movie_id = page.get("pageprops", {}).get("wikibase_item")
            width, height = image.get("width", 0), image.get("height", 0)
            if not movie_id or not (0 < width < height):
                continue
            url = urlsplit(image.get("source", ""))
            if url.scheme == "https" and url.netloc == "upload.wikimedia.org":
                covers[movie_id] = urlunsplit((url.scheme, url.netloc, url.path, "", ""))
        return covers

    def close(self) -> None:
        self.client.close()
