"""RAG sobre runbooks.

Se usa TF-IDF (scikit-learn) en lugar de embeddings: funciona sin costo, sin red y es
explicable (se puede ver qué palabras hicieron coincidir). Para producción se cambia por
embeddings + base vectorial sin tocar a los agentes: la interfaz search() es la misma.
"""
import re
import unicodedata
from functools import lru_cache

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from . import config

STOP = """a al algo ante con contra de del desde el en entre es esta este hay la las le lo los mas me mi
muy no o para pero por que se si sin sobre su sus un una uno y ya cuando como donde nos nuestro
nuestra tengo tiene tienen esta estan estoy hola buenas buenos dias gracias favor
error errores falla fallas problema problemas funciona sale nos les desde ayer hoy""".split()


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in text if not unicodedata.combining(ch))


class RunbookIndex:
    def __init__(self, folder=config.RUNBOOKS_DIR):
        self.docs: dict[str, dict] = {}
        self.chunks: list[dict] = []
        for path in sorted(folder.glob("*.md")):
            text = path.read_text(encoding="utf-8")
            title = text.splitlines()[0].lstrip("# ").strip()
            rb_id = title.split("·")[0].strip()
            meta = dict(re.findall(r"^(Servicio|Tipo|Resoluble en primer contacto|Palabras clave):\s*(.+)$", text, re.M))
            self.docs[rb_id] = {"id": rb_id, "title": title, "text": text, **meta}
            for section in re.split(r"\n(?=## )", text):
                self.chunks.append({"id": rb_id, "title": title, "text": section.strip()})
        corpus = [_norm(f"{c['title']} {c['title']} {c['text']}") for c in self.chunks]
        self.vectorizer = TfidfVectorizer(stop_words=STOP, ngram_range=(1, 2), sublinear_tf=True)
        self.matrix = self.vectorizer.fit_transform(corpus)

    def search(self, query: str, k: int = 3) -> list[dict]:
        """Devuelve los runbooks más relevantes (uno por runbook) con su puntaje."""
        scores = cosine_similarity(self.vectorizer.transform([_norm(query)]), self.matrix)[0]
        best: dict[str, float] = {}
        for idx in scores.argsort()[::-1]:
            rb = self.chunks[idx]["id"]
            if rb not in best and scores[idx] > 0:
                best[rb] = float(scores[idx])
            if len(best) >= k:
                break
        return [{"id": rb, "title": self.docs[rb]["title"], "score": round(s, 3),
                 "servicio": self.docs[rb].get("Servicio"),
                 "resoluble_primer_contacto": self.docs[rb].get("Resoluble en primer contacto")}
                for rb, s in best.items()]

    def get(self, rb_id: str) -> str | None:
        doc = self.docs.get(rb_id.strip().upper())
        return doc["text"] if doc else None


@lru_cache(maxsize=1)
def index() -> RunbookIndex:
    return RunbookIndex()
