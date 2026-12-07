"""Preview recently released movies or selected Wikidata Q IDs."""

import argparse
import csv
import json
import re
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path

import httpx
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
WIKIDATA = "https://www.wikidata.org/w/api.php"
WIKIPEDIA = "https://en.wikipedia.org/w/api.php"
WIKIDATA_QUERY = "https://query-next.wikidata.org/sparql"
MAX_DISCOVERY_CANDIDATES = 50
USER_AGENT = "V-Me-50-MoviePreview/0.1 (https://github.com/Ed1sonL1-byte/v-me-50)"


class PlotParagraphs(HTMLParser):
    """Keep paragraph text and omit citation markers from a plot section."""

    def __init__(self):
        super().__init__()
        self.paragraphs = []
        self.current = None
        self.in_footnote = False

    def handle_starttag(self, tag, attrs):
        if tag == "p":
            self.current = []
        elif tag == "sup":
            self.in_footnote = True

    def handle_endtag(self, tag):
        if tag == "p" and self.current is not None:
            text = " ".join("".join(self.current).split())
            if text:
                self.paragraphs.append(text)
            self.current = None
        elif tag == "sup":
            self.in_footnote = False

    def handle_data(self, data):
        if self.current is not None and not self.in_footnote:
            self.current.append(data)


def api(client, url, **params):
    response = client.get(url, params={"format": "json", "formatversion": 2, **params})
    response.raise_for_status()
    result = response.json()
    if "error" in result:
        raise ValueError(f"Wikimedia API: {result['error']['info']}")
    return result


def claim_values(entity, prop):
    return [
        claim["mainsnak"]["datavalue"]["value"]
        for claim in entity.get("claims", {}).get(prop, [])
        if claim["rank"] != "deprecated" and "datavalue" in claim["mainsnak"]
    ]


def first_release_date(entity):
    dates = [value["time"][1:11] for value in claim_values(entity, "P577")
             if value["precision"] >= 11 and value["time"].startswith("+")]
    return min(dates, default=None)


def discover_movie_ids(client, start_date, end_date):
    """Find a bounded set of films with a recent release and an English article."""
    before = end_date + timedelta(days=1)
    query = f"""
        SELECT ?film (MAX(?release) AS ?latest) WHERE {{
            ?film wdt:P577 ?release .
            FILTER("{start_date}T00:00:00Z"^^xsd:dateTime <= ?release &&
                   ?release < "{before}T00:00:00Z"^^xsd:dateTime)
            ?film wdt:P31/wdt:P279* wd:Q11424 .
            ?article schema:about ?film ;
                     schema:isPartOf <https://en.wikipedia.org/> .
        }}
        GROUP BY ?film
        ORDER BY DESC(?latest) ?film
        LIMIT {MAX_DISCOVERY_CANDIDATES}
    """
    response = client.get(
        WIKIDATA_QUERY, params={"query": query, "timeout": "20s"},
        headers={"Accept": "application/sparql-results+json"},
    )
    response.raise_for_status()
    bindings = response.json()["results"]["bindings"]
    return [row["film"]["value"].rsplit("/", 1)[-1] for row in bindings]


def release_window_entities(entities, start_date, end_date):
    """Screen on the earliest recorded full date before spending calls on plots."""
    eligible = []
    for entity in entities:
        release = first_release_date(entity)
        if release and start_date.isoformat() <= release <= end_date.isoformat():
            eligible.append((release, entity))
    eligible.sort(key=lambda item: (item[0], item[1]["id"]), reverse=True)
    return [entity for _, entity in eligible]


def load_plot(client, article_title):
    article = api(client, WIKIPEDIA, action="parse", page=article_title, prop="sections|revid")["parse"]
    section = next((section for section in article["sections"]
                    if section.get("line", "").strip().casefold() in {"plot", "synopsis"}), None)
    if section is None:
        return None
    revision = article["revid"]
    fragment = api(client, WIKIPEDIA, action="parse", oldid=revision, section=section["index"],
                   prop="text")["parse"]["text"]
    parser = PlotParagraphs()
    parser.feed(fragment)
    parser.close()
    plot = "\n\n".join(parser.paragraphs)
    if not plot:
        return None
    return plot, revision, section["line"]


def prepare_movie(client, entity, known_qids, known_external_ids):
    qid = entity["id"]
    tmdb = claim_values(entity, "P4947")
    imdb = claim_values(entity, "P345")
    external_ids = {("tmdb_id", value) for value in tmdb} | {("imdb_id", value) for value in imdb}
    if qid in known_qids or external_ids & known_external_ids:
        print(f"Skipped {qid}: already in the catalog.")
        return None

    article = entity.get("sitelinks", {}).get("enwiki", {}).get("title")
    release_date = first_release_date(entity)
    plot_source = load_plot(client, article) if article else None
    if not release_date or not plot_source:
        print(f"Skipped {qid}: requires a Wikidata release date and an English Wikipedia plot.")
        return None

    plot, revision, section = plot_source
    property_groups = {"genres": ["P136"], "actors": ["P161", "P725"], "directors": ["P57"]}
    grouped_ids = {
        field: list(dict.fromkeys(value["id"] for prop in props
                                  for value in claim_values(entity, prop)))[:15]
        for field, props in property_groups.items()
    }
    person_and_genre_ids = sorted({item for group in grouped_ids.values() for item in group})
    labels = {}
    if person_and_genre_ids:
        response = api(client, WIKIDATA, action="wbgetentities", ids="|".join(person_and_genre_ids),
                       props="labels", languages="en")
        labels = {item: data["labels"]["en"]["value"] for item, data in response["entities"].items()
                  if "en" in data.get("labels", {})}
    runtime = next((int(float(value["amount"])) for value in claim_values(entity, "P2047")
                    if value["unit"].endswith("/Q7727")), None)

    known_qids.add(qid)
    known_external_ids.update(external_ids)
    return {
        "movie_id": qid,
        "title": entity.get("labels", {}).get("en", {}).get("value", article),
        "release_year": int(release_date[:4]),
        "plot": plot,
        **{field: [labels[item] for item in group if item in labels] for field, group in grouped_ids.items()},
        "runtime_minutes": runtime,
        "source_url": f"https://en.wikipedia.org/wiki/Special:PermanentLink/{revision}",
        "dataset_revision": f"enwiki:{revision}",
        "provenance": {
            "wikidata_url": f"https://www.wikidata.org/wiki/{qid}",
            "wikidata_revision": entity.get("lastrevid"),
            "first_recorded_release_date": release_date,
            "wikidata_license": "CC0 1.0",
            "plot_article": article,
            "plot_section": section,
            "plot_license": "CC BY-SA 4.0",
            "plot_license_url": "https://creativecommons.org/licenses/by-sa/4.0/",
            "plot_changes": "Extracted plot paragraphs as plain text with citation markers omitted.",
        },
    }


def add_embeddings(movies: list[dict], snapshot: Path) -> None:
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(str(snapshot), device="cpu", local_files_only=True)
    model.max_seq_length = 8192
    vectors = np.asarray(model.encode(
        [movie["plot"] for movie in movies], prompt="", normalize_embeddings=True,
        convert_to_numpy=True, show_progress_bar=False,
    ), dtype=np.float32)
    if (vectors.shape != (len(movies), 1024) or not np.isfinite(vectors).all()
            or not np.allclose(np.linalg.norm(vectors, axis=1), 1.0, atol=1e-4)):
        raise ValueError("BGE-M3 returned invalid movie embeddings.")
    for movie, vector in zip(movies, vectors, strict=True):
        movie["embedding"] = vector.tolist()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("qids", metavar="QID", nargs="*")
    parser.add_argument("--discover", action="store_true", help="Find recent candidates through Wikidata.")
    parser.add_argument("--days", type=int, help="Discovery lookback in days (default: 30).")
    parser.add_argument("--as-of", type=date.fromisoformat, help="Discovery end date, YYYY-MM-DD (default: today).")
    parser.add_argument("--limit", type=int, help="Maximum prepared films in discovery mode (default: 5).")
    parser.add_argument("--catalog", type=Path, default=ROOT / "Data" / "final_dataset.csv")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.discover:
        if args.qids:
            parser.error("Use --discover or supply Q IDs.")
        days = args.days if args.days is not None else 30
        limit = args.limit if args.limit is not None else 5
        if not 1 <= days <= 90 or not 1 <= limit <= 5:
            parser.error("Discovery supports --days 1–90 and --limit 1–5.")
        end_date = args.as_of or date.today()
        if end_date.toordinal() < days or end_date == date.max:
            parser.error("The discovery date is outside the supported calendar range.")
        start_date = end_date - timedelta(days=days - 1)
    else:
        if any(value is not None for value in (args.days, args.as_of, args.limit)):
            parser.error("--days, --as-of, and --limit require --discover.")
        if not 1 <= len(args.qids) <= 5 or not all(re.fullmatch(r"Q[1-9][0-9]*", qid) for qid in args.qids):
            parser.error("Supply one to five Wikidata Q IDs, or use --discover.")
        limit = len(args.qids)
    output_path = args.output or ROOT / "data" / (
        "wikimedia-discovery-preview.json" if args.discover else "wikimedia-preview.json"
    )
    if output_path.exists():
        parser.error("The preview already exists. Choose a new --output path.")
    qids, external_ids = set(), set()
    discovery = None
    try:
        with args.catalog.open(encoding="utf-8-sig", newline="") as source:
            for row in csv.DictReader(source):
                qids.add(row["movie_id"])
                for field in ("tmdb_id", "imdb_id"):
                    value = row[field].strip().removesuffix(".0")
                    if value:
                        external_ids.add((field, value))
        with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=25) as client:
            if args.discover:
                candidate_ids = discover_movie_ids(client, start_date, end_date)
                selected_ids = [qid for qid in dict.fromkeys(candidate_ids) if qid not in qids]
                discovery = {
                    "start_date": start_date.isoformat(), "end_date": end_date.isoformat(),
                    "discovered": len(candidate_ids), "already_in_csv": len(candidate_ids) - len(selected_ids),
                    "candidate_cap": MAX_DISCOVERY_CANDIDATES, "output_cap": limit,
                }
                print(f"Discovered {len(candidate_ids)} Q IDs; {len(selected_ids)} remain after the local ID check.",
                      flush=True)
            else:
                selected_ids = list(dict.fromkeys(args.qids))
            entities = {}
            if selected_ids:
                entities = api(client, WIKIDATA, action="wbgetentities",
                               ids="|".join(selected_ids), redirects="yes",
                               props="info|labels|claims|sitelinks", languages="en",
                               sitefilter="enwiki")["entities"]
            candidates = entities.values()
            if args.discover:
                candidates = release_window_entities(candidates, start_date, end_date)
                discovery["within_first_release_window"] = len(candidates)
            movies = []
            for entity in candidates:
                if "missing" in entity:
                    print(f"Skipped {entity['id']}: Wikidata item not found.")
                    continue
                movie = prepare_movie(client, entity, qids, external_ids)
                if movie is not None:
                    movies.append(movie)
                    if len(movies) == limit:
                        break
        if not movies and not args.discover:
            parser.exit(1, "No new movies with usable plots were found.\n")
        model_revision = None
        if movies:
            cache = ROOT / "Data" / "huggingface-cache" / "hub" / "models--BAAI--bge-m3"
            snapshot = cache / "snapshots" / (cache / "refs" / "main").read_text().strip()
            add_embeddings(movies, snapshot)
            model_revision = snapshot.name
        report = {"stage": "local_wikimedia_preview", "embedding_model": "BAAI/bge-m3",
                  "model_revision": model_revision, "movies": movies}
        if discovery is not None:
            report["discovery"] = discovery
        output_path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
        with output_path.open("x", encoding="utf-8") as output:
            output.write(text + "\n")
    except (httpx.HTTPError, ValueError, OSError) as exc:
        parser.exit(1, f"Preview failed: {exc}\n")
    print(f"Prepared {len(movies)} movies for local review: {output_path}")
    for movie in movies:
        print(f"  {movie['title']} ({movie['release_year']}) | {movie['movie_id']}")


if __name__ == "__main__":
    main()
