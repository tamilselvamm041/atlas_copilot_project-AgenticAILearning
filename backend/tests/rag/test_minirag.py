import asyncio

from atlas.rag import (
    NOT_FOUND,
    Store,
    ask,
    chunk,
    cited,
    load,
    store,
)


class FakeReply:
    def __init__(self, text: str) -> None:
        self.text = text


class FakeLLM:
    def __init__(self, *texts: str) -> None:
        self.texts = list(texts)
        self.calls = 0

    async def complete(self, messages: list[dict], **kwargs) -> FakeReply:
        self.calls += 1
        if not self.texts:
            raise RuntimeError("FakeLLM should not be called")
        return FakeReply(self.texts.pop(0))


def run(coro):
    return asyncio.run(coro)


def test_chunk_ids_are_stable():
    doc = load()[0]
    assert [item.id for item in chunk(doc)] == [item.id for item in chunk(doc)]


def test_reingest_does_not_duplicate():
    before = len(store.chunks)
    store.add(
        [item for doc in load() if doc["status"] == "published" for item in chunk(doc)]
    )
    assert len(store.chunks) == before


def test_reingest_replaces_existing_document_chunks():
    doc = load()[0]
    original_chunks = chunk(doc)
    replacement = chunk(
        {**doc, "text": "# Fix VPN drops\n\n## Lower the MTU\nSet MTU to 1400."}
    )
    target = Store()
    target.add(original_chunks)
    before = len(target.chunks)
    target.add(replacement)
    ids = [item.id for item in target.chunks if item.meta["doc_id"] == doc["id"]]
    assert ids == [item.id for item in replacement]
    assert len(target.chunks) == before - len(original_chunks) + len(replacement)


def test_finds_the_vpn_guide():
    hits = store.search("VPN drops", k=3)
    assert "kb-42" in [hit.chunk.meta["doc_id"] for hit in hits]


def test_filter_before_cut():
    hits = store.search("reset", k=5, team="identity")
    assert len(hits) == 5
    assert all(hit.chunk.meta["team"] == "identity" for hit in hits)


def test_archived_never_indexed():
    assert all(item.meta["status"] == "published" for item in store.chunks)


def test_cites_real_sources():
    fake = FakeLLM('{"text":"Set the MTU to 1400 [1].","found":true}')
    answer, hits = run(ask(fake, "VPN drops at home"))
    used = cited(answer.text)
    assert used and used <= set(range(1, len(hits) + 1))


def test_rejects_invented_citation():
    fake = FakeLLM('{"text":"Set the MTU to 1400 [9].","found":true}')
    answer, _ = run(ask(fake, "VPN drops at home"))
    assert answer == NOT_FOUND


def test_refuses_off_topic():
    fake = FakeLLM()
    answer, hits = run(ask(fake, "Capital of Mars?"))
    assert answer == NOT_FOUND
    assert hits == []
    assert fake.calls == 0
