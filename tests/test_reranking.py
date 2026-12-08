import numpy as np
import pytest

from v_me_50.adapters.reranking import QUERY_PROMPT, QwenCandidateReranker
from v_me_50.errors import ModelUnavailable
from v_me_50.models import Movie


class Encoder:
    def __init__(self):
        self.calls = []

    def encode(self, texts, **options):
        self.calls.append((texts, options))
        if options['prompt'] == QUERY_PROMPT:
            return np.array([[1, 0]], dtype=np.float32)
        return np.array([[1, 0] if text == 'Family reunion.' else [0, 1] for text in texts])


def movies():
    return [Movie(movie_id='Q1', title='Space', plot='Space exploration.', similarity=0.9),
            Movie(movie_id='Q2', title='Family', plot='Family reunion.', similarity=0.8)]


def test_reranks_using_qwen_vectors_without_mutating_bge_results():
    encoder = Encoder()
    source = movies()
    result = QwenCandidateReranker(model=encoder).rerank('Family reunion', source)
    assert [movie.movie_id for movie in result] == ['Q2', 'Q1']
    assert result[0].similarity == pytest.approx(1)
    assert source[0].similarity == 0.9
    assert result[0].plot == source[1].plot
    assert encoder.calls[0][1]['prompt'] == ''
    assert encoder.calls[1][1]['prompt'] == QUERY_PROMPT


def test_cached_plots_are_reused_but_edited_plots_are_reencoded():
    encoder = Encoder()
    reranker = QwenCandidateReranker(model=encoder)
    source = movies()
    reranker.rerank('Family reunion', source)
    reranker.rerank('A different query', list(reversed(source)))
    assert len(encoder.calls) == 3
    source[0].plot = 'Family reunion.'
    reranker.rerank('Family reunion', source)
    assert encoder.calls[3][0] == ['Family reunion.']


@pytest.mark.parametrize('vectors', [np.zeros((2, 2)), np.full((2, 2), np.nan), np.ones((1, 2))])
def test_bad_embeddings_raise_model_unavailable(vectors):
    class BrokenEncoder:
        def encode(self, *_args, **_kwargs):
            return vectors
    with pytest.raises(ModelUnavailable):
        QwenCandidateReranker(model=BrokenEncoder()).rerank('Family reunion', movies())


def test_empty_results_do_not_load_the_optional_model():
    reranker = QwenCandidateReranker(model_name='unused-model')
    assert reranker.rerank('Family reunion', []) == []
    assert reranker._model is None


def test_load_failure_is_safe_and_can_be_retried(monkeypatch):
    import sentence_transformers
    encoder = Encoder()
    loads = []

    def load(*args, **kwargs):
        loads.append((args, kwargs))
        if len(loads) == 1:
            raise RuntimeError('private-local-path')
        return encoder

    monkeypatch.setattr(sentence_transformers, 'SentenceTransformer', load)
    reranker = QwenCandidateReranker()
    with pytest.raises(ModelUnavailable, match='temporarily unavailable'):
        reranker.rerank('Family reunion', movies())
    reranker.rerank('Family reunion', movies())
    reranker.rerank('Another query', movies())
    assert len(loads) == 2
    assert encoder.max_seq_length == 8192
