"""Rank all article blocks using BM25 with stable ties in article order."""

import math
import re
from collections import Counter
from decimal import Decimal

STOP_WORDS = set(
    "a an and are as at be by for from in is it of on or than that the to was were "
    "with у в на из по до от за что и или как это для чем к при же".split()
)


def tokenize(text):
    for token in re.findall(r"\d+(?:[.,]\d+)?|[^\W\d_]+", text.casefold()):
        if token[0].isdecimal():
            yield format(Decimal(token.replace(",", ".")).normalize(), "f")
        elif token not in STOP_WORDS:
            yield token


def rank_blocks(blocks, query, *, k1=1.2, b=0.75):
    query_terms = set(tokenize(query))
    documents = [
        Counter(tokenize(" ".join((block.get("label", ""), block.get("section", ""), block["text"]))))
        for block in blocks
    ]
    average_length = sum(doc.total() for doc in documents) / len(documents) or 1
    frequency = Counter(term for doc in documents for term in doc if term in query_terms)
    idf = {
        term: math.log1p((len(documents) - count + 0.5) / (count + 0.5))
        for term, count in frequency.items()
    }

    ranked = []
    for block, words in zip(blocks, documents, strict=True):
        normalizer = k1 * (1 - b + b * words.total() / average_length)
        score = sum(
            idf[term] * count * (k1 + 1) / (count + normalizer)
            for term, count in words.items() if term in idf
        )
        ranked.append((block, score))
    return sorted(ranked, key=lambda pair: pair[1], reverse=True)
