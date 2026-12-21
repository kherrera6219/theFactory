from __future__ import annotations

from types import SimpleNamespace

from orchestrator import knowledge_lake


def test_keyword_search_scans_beyond_200_rows(monkeypatch):
    seen_limits: list[int] = []

    def _fake_list_knowledge(_settings, _mission_id, *, limit: int):
        seen_limits.append(limit)
        records = [
            {
                "knowledge_id": f"doc-{idx:04d}",
                "content": {
                    "language": "general",
                    "combined_text": f"filler record number {idx}",
                },
            }
            for idx in range(520)
        ]
        records[250] = {
            "knowledge_id": "P25-TARGET",
            "content": {
                "language": "general",
                "combined_text": "cobol fixed decimal mainframe parity fixture",
            },
        }
        records[500] = {
            "knowledge_id": "P50-TARGET",
            "content": {
                "language": "general",
                "combined_text": "rare quantum handbook retrieval marker",
            },
        }
        return records[:limit]

    monkeypatch.setattr(knowledge_lake, "list_knowledge", _fake_list_knowledge)
    settings = SimpleNamespace()

    hits_250 = knowledge_lake._keyword_search(
        settings=settings,
        language_key="general",
        concept_key="cobol fixed decimal parity",
        top_k=3,
    )
    hits_500 = knowledge_lake._keyword_search(
        settings=settings,
        language_key="general",
        concept_key="rare quantum handbook retrieval marker",
        top_k=3,
    )

    assert seen_limits[0] >= 2000
    assert hits_250 and hits_250[0]["knowledge_id"] == "P25-TARGET"
    assert hits_500 and hits_500[0]["knowledge_id"] == "P50-TARGET"
