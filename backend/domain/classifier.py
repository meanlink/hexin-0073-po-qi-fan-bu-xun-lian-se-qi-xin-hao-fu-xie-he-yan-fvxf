from sklearn.feature_extraction import DictVectorizer
from sklearn.naive_bayes import MultinomialNB

from core.errors import DomainError
from domain.words import tokens


def classify(references, candidates):
    labels = [row["cue"] for row in references]
    if any(labels.count(kind) < 3 for kind in ("entry", "pause", "circle")):
        raise DomainError(409, "Need at least three teaching table examples for each cue")
    vector = DictVectorizer()
    features = vector.fit_transform([tokens(row["ordered_marks"]) for row in references])
    model = MultinomialNB(alpha=0.65).fit(features, labels)
    posterior = model.predict_proba(vector.transform([tokens(candidates)]))[0]
    best = int(posterior.argmax())
    return str(model.classes_[best]), float(posterior[best])
