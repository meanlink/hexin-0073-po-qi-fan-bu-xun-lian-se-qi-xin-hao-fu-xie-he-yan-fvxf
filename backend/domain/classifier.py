import logging

from sklearn.feature_extraction import DictVectorizer
from sklearn.naive_bayes import MultinomialNB

from core.errors import DomainError
from domain.words import tokens

log = logging.getLogger(__name__)
MIN_EXAMPLES_PER_CUE = 3
CONFIDENCE_THRESHOLD = 0.75
ALPHA = 0.65

# Process-local cache keyed by an immutable plate version and its content fingerprint.
# Each plate trains at most once per worker/API process; new plates add fresh entries.
_MODEL_CACHE: dict[tuple[str, str], tuple[DictVectorizer, MultinomialNB]] = {}
_CACHE_LIMIT = 32


def _build(references):
    labels = [row["cue"] for row in references]
    if any(labels.count(kind) < MIN_EXAMPLES_PER_CUE for kind in ("entry", "pause", "circle")):
        raise DomainError(409, "Need at least three teaching table examples for each cue")
    vector = DictVectorizer()
    features = vector.fit_transform([tokens(row["ordered_marks"]) for row in references])
    model = MultinomialNB(alpha=ALPHA).fit(features, labels)
    return vector, model


def model_for(plate_code, fingerprint, references):
    key = (plate_code, fingerprint)
    cached = _MODEL_CACHE.get(key)
    if cached is None:
        log.info("Training cue classifier for plate %s (%d references)", plate_code, len(references))
        cached = _build(references)
        if len(_MODEL_CACHE) >= _CACHE_LIMIT:
            _MODEL_CACHE.pop(next(iter(_MODEL_CACHE)))
        _MODEL_CACHE[key] = cached
    return cached


def classify(references, candidates, plate_code, fingerprint):
    vector, model = model_for(plate_code, fingerprint, references)
    posterior = model.predict_proba(vector.transform([tokens(candidates)]))[0]
    best = int(posterior.argmax())
    return str(model.classes_[best]), float(posterior[best])
