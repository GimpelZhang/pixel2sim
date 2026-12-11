"""The `retrieve` package: frozen-encoder index and few-shot assembly (P2)."""

from p2s.retrieval.index import Index, build_index, query_image, query_text
from p2s.retrieval.fewshot import assemble, load_examples, select_example

__all__ = ["Index", "build_index", "query_image", "query_text",
           "assemble", "load_examples", "select_example"]
