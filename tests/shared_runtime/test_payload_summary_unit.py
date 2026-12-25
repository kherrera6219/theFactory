"""Unit tests for shared_runtime.payload_summary and cross-service re-exports."""

from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

from shared_runtime.payload_summary import summarize_mapping, summarize_value

ROOT = Path(__file__).resolve().parents[2]


def test_summarize_value_primitives_and_string_compaction() -> None:
    assert summarize_value(None) is None
    assert summarize_value(True) is True
    assert summarize_value(42) == 42
    assert summarize_value(3.14) == 3.14
    assert summarize_value("  hello   world \n ") == "hello world"

    long_str = "a" * 300
    summarized = summarize_value(long_str)
    assert summarized == ("a" * 240) + "..."


def test_summarize_value_truncates_large_dicts_and_lists() -> None:
    big_dict = {f"k{i}": i for i in range(12)}
    out_dict = summarize_value(big_dict)
    assert isinstance(out_dict, dict)
    assert out_dict["_truncated_keys"] == 4
    assert len(out_dict) == 9  # 8 kept keys + _truncated_keys

    big_list = list(range(10))
    out_list = summarize_value(big_list)
    assert isinstance(out_list, list)
    assert out_list[-1] == {"_truncated_items": 2}
    assert len(out_list) == 9


def test_summarize_value_fallback_and_mapping_helper() -> None:
    class _Opaque:
        def __str__(self) -> str:
            return "opaque-obj"

    assert summarize_value(_Opaque()) == "opaque-obj"
    assert summarize_mapping({"a": "b"}) == {"a": "b"}
    assert summarize_mapping("not-a-dict") == {}
    assert summarize_mapping(None) == {}


def test_pod_worker_and_agent_runtime_share_summarize_value() -> None:
    pod_worker_root = str(ROOT / "services" / "pod-worker")
    agent_runtime_root = str(ROOT / "services" / "agent-runtime")
    for p in (pod_worker_root, agent_runtime_root):
        if p not in sys.path:
            sys.path.insert(0, p)

    helpers = importlib.import_module("pod_worker.logicnode_helpers")
    pod_main = importlib.import_module("pod_worker.main")
    assert helpers.summarize_value is summarize_value
    assert pod_main._summarize_value is summarize_value
    assert pod_main._summarize_mapping is summarize_mapping

    prior_key = os.environ.get("SERVICE_API_KEY")
    os.environ["SERVICE_API_KEY"] = "test-service-key"
    try:
        agent_main = importlib.import_module("agent_runtime.main")
    finally:
        if prior_key is None:
            os.environ.pop("SERVICE_API_KEY", None)
        else:
            os.environ["SERVICE_API_KEY"] = prior_key

    assert agent_main._summarize_value is summarize_value
    assert agent_main._summarize_mapping is summarize_mapping
