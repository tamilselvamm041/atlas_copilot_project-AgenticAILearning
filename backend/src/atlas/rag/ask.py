"""Retrieve, augment, generate, and verify a grounded answer."""

from __future__ import annotations

import asyncio
import re

from pydantic import BaseModel, Field, ValidationError

from .store import Hit, store

MIN_SCORE = 0.30
CITE = re.compile(r"\[(\d+)\]")


class Answer(BaseModel):
    text: str = Field(description="The answer with [n] citations")
    found: bool = Field(description="False if the sources lack it")


NOT_FOUND = Answer(
    text="I can't find this in the knowledge base.",
    found=False,
)


def cited(text: str) -> set[int]:
    return {int(number) for number in CITE.findall(text)}


def check(answer: Answer, hits: list[Hit]) -> Answer:
    used = cited(answer.text)
    valid = answer.found and used and used <= set(range(1, len(hits) + 1))
    return answer if valid else NOT_FOUND


async def _complete(llm, messages: list[dict]) -> str:
    reply = llm.complete(messages)
    if asyncio.iscoroutine(reply):
        reply = await reply
    if hasattr(reply, "text"):
        return reply.text
    if hasattr(reply, "choices"):
        return reply.choices[0].message.content
    return str(reply)


def render_prompt(question: str, hits: list[Hit]) -> str:
    sources = "\n".join(
        f'<source id="{index}">{hit.chunk.text}</source>'
        for index, hit in enumerate(hits, start=1)
    )
    return (
        "Answer using only the sources below. Cite every claim like [2]. "
        "If the sources do not contain the answer, set found to false and say: "
        "I can't find this in the knowledge base.\n"
        f"{sources}\n"
        f"<question>{question}</question>"
    )


async def ask(
    llm,
    question: str,
    k: int = 4,
    **where,
) -> tuple[Answer, list[Hit]]:
    hits = store.search(question, k=k, **where)
    if not hits or hits[0].score < MIN_SCORE:
        return NOT_FOUND, []
    text = await _complete(
        llm,
        [{"role": "user", "content": render_prompt(question, hits)}],
    )
    try:
        answer = Answer.model_validate_json(text)
    except ValidationError:
        answer = NOT_FOUND
    return check(answer, hits), hits
