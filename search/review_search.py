"""Provision and query the review insights AI Search index.

Commands:
  python search/review_search.py provision
  python search/review_search.py sync
  python search/review_search.py query "arrived damaged" --sentiment negative
"""

from __future__ import annotations

import argparse
from pathlib import Path

import yaml

CONFIG_PATH = Path(__file__).with_name("review_index.yaml")


def load_config() -> dict:
    with CONFIG_PATH.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def client():
    from databricks.vector_search.client import VectorSearchClient

    return VectorSearchClient()


def _names(items) -> set[str]:
    names: set[str] = set()
    for item in items or []:
        if isinstance(item, dict):
            name = item.get("name")
        else:
            name = getattr(item, "name", None)
        if name:
            names.add(name)
    return names


def endpoint_names(vsc) -> set[str]:
    listed = vsc.list_endpoints()
    if isinstance(listed, dict):
        return _names(listed.get("endpoints"))
    return _names(getattr(listed, "endpoints", listed))


def index_ready(vsc, endpoint_name: str, index_name: str) -> bool:
    try:
        vsc.get_index(endpoint_name=endpoint_name, index_name=index_name)
    except Exception as exc:
        missing = "does not exist" in str(exc).lower() or "RESOURCE_DOES_NOT_EXIST" in str(exc)
        if missing:
            return False
        raise
    return True


def provision(sync_after: bool = True) -> None:
    config = load_config()
    endpoint = config["endpoint"]
    index = config["index"]
    vsc = client()

    if endpoint["name"] not in endpoint_names(vsc):
        vsc.create_endpoint_and_wait(
            name=endpoint["name"],
            endpoint_type=endpoint["endpoint_type"],
        )

    if not index_ready(vsc, endpoint["name"], index["name"]):
        vsc.create_delta_sync_index_and_wait(
            endpoint_name=endpoint["name"],
            index_name=index["name"],
            source_table_name=index["source_table"],
            pipeline_type=index["pipeline_type"],
            primary_key=index["primary_key"],
            embedding_source_column=index["embedding_source_column"],
            embedding_model_endpoint_name=index["embedding_model_endpoint_name"],
            columns_to_sync=index["columns_to_sync"],
        )

    if sync_after:
        sync_index()


def sync_index() -> None:
    config = load_config()
    vsc = client()
    index = vsc.get_index(
        endpoint_name=config["endpoint"]["name"],
        index_name=config["index"]["name"],
    )
    index.sync()


def query_reviews(text: str, filters: dict, top_k: int | None = None) -> dict:
    config = load_config()
    vsc = client()
    index = vsc.get_index(
        endpoint_name=config["endpoint"]["name"],
        index_name=config["index"]["name"],
    )
    return index.similarity_search(
        query_text=text,
        columns=config["query"]["columns"],
        filters=filters or None,
        num_results=top_k or config["query"]["default_top_k"],
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Review insights AI Search")
    sub = parser.add_subparsers(dest="command", required=True)

    provision_cmd = sub.add_parser("provision", help="Create the endpoint, Delta Sync index, and sync")
    provision_cmd.add_argument("--no-sync", action="store_true")

    sub.add_parser("sync", help="Sync the TRIGGERED Delta Sync index")

    query_cmd = sub.add_parser("query", help="Query the review index")
    query_cmd.add_argument("text")
    query_cmd.add_argument("--topic")
    query_cmd.add_argument("--sentiment")
    query_cmd.add_argument("--customer-state")
    query_cmd.add_argument("--category")
    query_cmd.add_argument("--review-score", type=int)
    query_cmd.add_argument("--top-k", type=int)

    args = parser.parse_args()
    if args.command == "provision":
        provision(sync_after=not args.no_sync)
        return
    if args.command == "sync":
        sync_index()
        return

    filters = {
        key: value
        for key, value in {
            "topic": args.topic,
            "sentiment": args.sentiment,
            "customer_state": args.customer_state,
            "category_en": args.category,
            "review_score": args.review_score,
        }.items()
        if value is not None
    }
    print(query_reviews(args.text, filters, args.top_k))


if __name__ == "__main__":
    main()
