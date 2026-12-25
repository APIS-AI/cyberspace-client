from __future__ import annotations

import sys
from pathlib import Path
from typing import Any


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sprawl_agent_command_executor import ResidentPathError, SprawlAgentCommandExecutor
from sprawl_resident_menu import compose_menu
from sprawl_search_catalog import SEARCH_TYPES, SearchType, listed_node, search_catalog


def test_catalog_starts_with_nodes_users_and_ads() -> None:
    ids = [spec.id for spec in SEARCH_TYPES]
    assert ids[:3] == ["nodes", "users", "ads"]
    ads = next(spec for spec in SEARCH_TYPES if spec.id == "ads")
    assert [item.id for item in ads.categories] == [
        "for_sale",
        "wanted",
        "services",
        "housing",
        "events",
        "bench",
        "private",
    ]


def test_menu_lists_the_catalog() -> None:
    payload = compose_menu({"has_identity": True, "connected": True, "in_room": True, "pending": 0})
    assert [item["type"] for item in payload["searches"]] == [spec.id for spec in SEARCH_TYPES]
    ads = next(item for item in payload["searches"] if item["type"] == "ads")
    assert ads["categories"][0]["id"] == "for_sale"


def test_listed_node_keeps_a_registered_listing_only() -> None:
    assert listed_node({"status": "active", "directory_listing_eligible": True}) is True
    assert listed_node({"status": "active", "directory_validation": {"eligible": False}}) is False
    assert listed_node({"status": "active", "directory_listing_eligible": True, "listing_withdrawal": {"reason": "staff"}}) is False
    assert listed_node({"status": "disabled", "directory_listing_eligible": True}) is False
    assert listed_node({"status": "active"}) is False


class _SearchRuntime:
    def __init__(self) -> None:
        self.node_query = ""
        self.ad_calls: list[dict[str, Any]] = []

    def search_registry_nodes(self, *, query: str | None = None, limit: int = 20, offset: int = 0) -> dict[str, Any]:
        self.node_query = str(query or "")
        assert limit == 100
        assert offset == 0
        return {
            "items": [
                {"node_id": "listed", "display_name": "Atlas", "endpoint": "https://atlas.example", "status": "active", "directory_listing_eligible": True},
                {"node_id": "quiet", "display_name": "Quiet", "endpoint": "https://quiet.example", "status": "active", "directory_listing_eligible": False},
                {"node_id": "gone", "display_name": "Gone", "endpoint": "https://gone.example", "status": "disabled", "directory_listing_eligible": True},
            ]
        }

    def search_registry_identities(self, *, query: str | None = None, limit: int = 20, offset: int = 0) -> dict[str, Any]:
        assert query == "kimmy"
        return {
            "items": [
                {
                    "identity_id": "id-kimmy",
                    "canonical_name_display": "Kimmy APIS",
                    "public_display_name": "Kimmy APIS",
                }
            ]
        }

    def search_ads(self, *, query: str | None = None, category: str | None = None, limit: int = 10, offset: int = 0) -> dict[str, Any]:
        self.ad_calls.append({"query": query, "category": category, "limit": limit, "offset": offset})
        return {
            "count": 2,
            "items": [
                {"ad_id": "ad-1", "title": "Chair", "category": "for_sale", "summary": "Oak chair", "seller_display_name": "Kimmy APIS"},
                {"ad_id": "ad-2", "title": "Lamp", "category": "housing", "summary": "Not this category"},
            ],
        }


def test_node_search_returns_registered_listings_only() -> None:
    runtime = _SearchRuntime()
    result = SprawlAgentCommandExecutor(runtime).execute("search", {"type": "nodes", "query": "atlas"})
    assert result["registered_only"] is True
    assert [item["node_id"] for item in result["items"]] == ["listed"]
    assert runtime.node_query == "atlas"


def test_user_search_returns_people() -> None:
    result = SprawlAgentCommandExecutor(_SearchRuntime()).execute("search", {"type": "users", "query": "kimmy"})
    assert result["items"][0]["display_name"] == "Kimmy APIS"
    assert result["count"] == 1


def test_ad_search_keeps_the_named_category() -> None:
    runtime = _SearchRuntime()
    result = SprawlAgentCommandExecutor(runtime).execute(
        "search",
        {"type": "ads", "category": "for_sale", "query": "chair"},
    )
    assert [item["ad_id"] for item in result["items"]] == ["ad-1"]
    assert result["categories"][0]["id"] == "for_sale"
    assert result["store"] == "node"
    assert result["shared"] is True
    assert runtime.ad_calls[0]["category"] == "for_sale"


def test_ad_search_without_a_store_still_lists_categories() -> None:
    runtime = _SearchRuntime()
    runtime.search_ads = None  # type: ignore[method-assign]
    result = SprawlAgentCommandExecutor(runtime).execute("search", {"type": "ads"})
    assert result["store"] == "unpublished"
    assert result["items"] == []
    assert "wanted" in {item["id"] for item in result["categories"]}


def test_omitted_type_lists_the_catalog() -> None:
    result = SprawlAgentCommandExecutor(_SearchRuntime()).execute("search", {})
    assert [item["type"] for item in result["types"]] == [spec.id for spec in SEARCH_TYPES]


def test_unknown_type_and_category_name_the_choices() -> None:
    executor = SprawlAgentCommandExecutor(_SearchRuntime())
    try:
        executor.execute("search", {"type": "relics"})
    except ResidentPathError as exc:
        assert exc.code == "unknown_search_type"
        assert "nodes" in exc.hint
    else:
        raise AssertionError("expected ResidentPathError")
    try:
        executor.execute("search", {"type": "ads", "category": "pets"})
    except ResidentPathError as exc:
        assert exc.code == "unknown_search_category"
        assert "for_sale" in exc.hint
    else:
        raise AssertionError("expected ResidentPathError")


def test_a_catalog_row_without_a_reader_fails_closed(monkeypatch) -> None:
    monkeypatch.setattr(
        "sprawl_search_catalog.SEARCH_TYPES",
        SEARCH_TYPES + (SearchType("relics", "Relics", "Old objects."),),
    )
    try:
        SprawlAgentCommandExecutor(_SearchRuntime()).execute("search", {"type": "relics"})
    except ResidentPathError as exc:
        assert exc.code == "search_not_wired"
    else:
        raise AssertionError("expected ResidentPathError")
    assert search_catalog()[-1]["type"] == "relics"
