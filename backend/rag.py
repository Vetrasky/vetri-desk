"""RAG'in 'arama' kısmı: belgeleri parçala, soruya en yakın parçaları BM25 ile bul."""
import math
import re
from collections import Counter


def tokens(text):
    text = text.replace("I", "ı").replace("İ", "i").lower()
    # Türkçe sondan eklemeli: ilk 4 harf basit ve etkili bir kök yaklaşımıdır.
    return [w[:4] for w in re.findall(r"\w+", text) if len(w) > 2]


def chunks(name, content, size=900):
    out, buf = [], ""
    for para in re.split(r"\n\s*\n", content):
        para = para.strip()
        while para:
            piece, para = para[:size], para[size:]
            if buf and len(buf) + len(piece) > size:
                out.append(buf)
                buf = ""
            buf = f"{buf}\n\n{piece}".strip()
    if buf:
        out.append(buf)
    return [{"doc": name, "text": t} for t in out]


def search(query, items, k=4, key=lambda x: x["text"]):
    if not items:
        return []
    docs = [Counter(tokens(key(i))) for i in items]
    avg = sum(sum(d.values()) for d in docs) / len(docs) or 1
    df = Counter(t for d in docs for t in d)
    q = set(tokens(query))
    scored = []
    for item, d in zip(items, docs):
        length = sum(d.values())
        score = sum(
            math.log(1 + (len(docs) - df[t] + 0.5) / (df[t] + 0.5))
            * d[t] * 2.5 / (d[t] + 1.5 * (0.25 + 0.75 * length / avg))
            for t in q if t in d
        )
        if score > 0:
            scored.append((score, item))
    scored.sort(key=lambda x: -x[0])
    return [item for _, item in scored[:k]]
