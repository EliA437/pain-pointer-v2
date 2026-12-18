import asyncio
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from beanie import PydanticObjectId
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.models import Analysis, Job, Niche, Post, PostTag
from app.models.analysis import Category, PainPoint
from app.services.llm import get_openai_client, parse_structured, record_usage
from app.worker.handlers import JobPaused, advance, pause_point, save_checkpoint, should_pause

log = logging.getLogger(__name__)

WINDOW_DAYS = 30
MAX_POSTS = 1000
BATCH_SIZE = 50
CONCURRENCY = 4
MAX_FINAL_LABELS = 15
EXAMPLES_PER_PAIN_POINT = 3

ANALYZE_INSTRUCTIONS = (
    "You read Reddit posts from one niche community and find the distinct problems, "
    "frustrations and unmet needs people describe. Be specific: name the concrete problem "
    "(for example 'Cold emails get no replies'), not a broad topic (not 'Marketing'). Group only "
    "near-duplicates of the same problem into one pain point. Give each a short label "
    "(max 6 words), a category, a severity from 1 (minor) to 10 (painful and urgent), and the "
    "numbers of the posts that mention it. Ignore posts that only promote or show off a product "
    "and describe no problem."
)
MERGE_INSTRUCTIONS = (
    f"You are given pain-point labels found in separate batches of posts. Merge only labels that "
    f"describe the same underlying problem, into at most {MAX_FINAL_LABELS} final pain points. "
    f"Keep final labels specific, not broad topics. For each, give a short label (max 6 words), "
    f"a category, and the numbers of the source lines it covers (each line starts with its "
    f"number). Every number should appear in exactly one group."
)


class PainPointOut(BaseModel):
    label: str = Field(description="max 6 words")
    category: Category
    severity: int = Field(ge=1, le=10)
    post_indices: list[int]


class BatchResult(BaseModel):
    pain_points: list[PainPointOut]


class MergedGroup(BaseModel):
    label: str = Field(description="max 6 words")
    category: Category
    source_ids: list[int] = Field(description="numbers of the source lines this group covers")


class MergeResult(BaseModel):
    groups: list[MergedGroup]


@dataclass
class Candidate:
    label: str
    category: Category
    severity: int
    post_ids: set[PydanticObjectId] = field(default_factory=set)


@dataclass
class MergedPoint:
    label: str
    category: Category
    severity: int
    post_ids: set[PydanticObjectId]


def format_numbered(posts: list[Post]) -> str:
    blocks = []
    for i, post in enumerate(posts):
        lines = [f"[{i}] {post.title}"]
        if post.body:
            lines.append(post.body[:500])
        lines += [f"  comment: {c.body[:200]}" for c in post.top_comments[:3]]
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def combine_candidates(
    results: list[tuple[list[Post], BatchResult]],
) -> dict[str, Candidate]:
    """Turn per-batch output into candidates keyed by lowercase label, dropping bad indices."""
    candidates: dict[str, Candidate] = {}
    for posts, result in results:
        for point in result.pain_points:
            ids = {posts[i].id for i in point.post_indices if 0 <= i < len(posts)}
            ids.discard(None)
            if not ids:
                continue
            cand = candidates.setdefault(
                point.label.strip().lower(),
                Candidate(point.label.strip(), point.category, point.severity),
            )
            cand.post_ids |= ids  # type: ignore[arg-type]
            cand.severity = max(cand.severity, point.severity)
    return candidates


def merge_input(candidates: dict[str, Candidate]) -> str:
    """The merge prompt: one numbered line per candidate. Numbers, not label text, are what the
    model hands back, so a reworded label can never fail to match."""
    return "\n".join(f"{i}. {c.label} ({c.category})" for i, c in enumerate(candidates.values(), 1))


def apply_merge(candidates: dict[str, Candidate], merge: MergeResult | None) -> list[MergedPoint]:
    """Group candidates by the model's merge plan; anything it forgot goes to 'Other issues'.

    If the plan covers less than half the candidates it is unusable (one bad response must not
    collapse the whole analysis), so the unmerged labels are used instead.
    """
    keys = list(candidates)
    if merge is None:
        groups = [
            MergedGroup(label=c.label, category=c.category, source_ids=[i])
            for i, c in enumerate(candidates.values(), 1)
        ]
    else:
        groups = merge.groups
    members: dict[int, list[Candidate]] = {i: [] for i in range(len(groups))}
    assigned: set[str] = set()
    for i, group in enumerate(groups):
        for number in group.source_ids:
            if 1 <= number <= len(keys) and keys[number - 1] not in assigned:
                assigned.add(keys[number - 1])
                members[i].append(candidates[keys[number - 1]])
    if merge is not None and len(assigned) * 2 < len(keys):
        return apply_merge(candidates, None)
    leftovers = [c for key, c in candidates.items() if key not in assigned]

    merged = []
    for i, group in enumerate(groups):
        if members[i]:
            merged.append(_combine(group.label, group.category, members[i]))
    if leftovers:
        merged.append(_combine("Other issues", "Other", leftovers))
    merged.sort(key=lambda m: len(m.post_ids), reverse=True)
    return merged


def _combine(label: str, category: Category, members: list[Candidate]) -> MergedPoint:
    return MergedPoint(
        label=label.strip(),
        category=category,
        severity=max(m.severity for m in members),
        post_ids=set().union(*(m.post_ids for m in members)),
    )


async def run_analysis(job: Job, client: Any = None) -> None:
    client = client or get_openai_client()
    niche = await Niche.get(job.niche_id)
    if niche is None:
        raise ValueError("Niche no longer exists")

    since = datetime.now(UTC) - timedelta(days=WINDOW_DAYS)
    posts = (
        await Post.find(Post.niche_id == niche.id, Post.created_utc >= since)
        .sort("-num_comments", "-score")
        .limit(MAX_POSTS)
        .to_list()
    )
    if not posts:
        raise ValueError("No posts collected yet; run a collect job first")

    batches = [posts[i : i + BATCH_SIZE] for i in range(0, len(posts), BATCH_SIZE)]

    # A resumed job keeps the batches it already paid for, unless the posts changed since.
    fingerprint = [str(p.id) for p in posts]
    saved: dict[str, Any] = {}
    if job.checkpoint.get("post_ids") == fingerprint:
        saved = dict(job.checkpoint.get("batches", {}))
    reused = {int(i): BatchResult.model_validate(r) for i, r in saved.items()}
    if reused:
        await Job.find_one(Job.id == job.id).update(
            {"$set": {"progress": len(reused), "total": len(batches) + 1}}
        )
    else:
        await Job.find_one(Job.id == job.id).update(
            {
                "$set": {
                    "progress": 0,
                    "total": len(batches) + 1,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "checkpoint": {"post_ids": fingerprint, "batches": {}},
                }
            }
        )

    semaphore = asyncio.Semaphore(CONCURRENCY)

    async def analyze_batch(index: int, batch: list[Post]) -> tuple[list[Post], BatchResult] | None:
        if index in reused:
            return batch, reused[index]
        async with semaphore:
            if await should_pause(job):
                return None
            result, usage = await parse_structured(
                client,
                instructions=ANALYZE_INSTRUCTIONS,
                input=format_numbered(batch),
                schema=BatchResult,
            )
        await record_usage(job, usage)
        await save_checkpoint(job, **{f"batches.{index}": result.model_dump(mode="json")})
        await advance(job)
        return batch, result

    outcomes = await asyncio.gather(*(analyze_batch(i, b) for i, b in enumerate(batches)))
    if any(o is None for o in outcomes):
        raise JobPaused
    results = [o for o in outcomes if o is not None]
    await pause_point(job)
    candidates = combine_candidates(results)

    merge: MergeResult | None = None
    if candidates and (len(batches) > 1 or len(candidates) > MAX_FINAL_LABELS):
        merge, usage = await parse_structured(
            client,
            instructions=MERGE_INSTRUCTIONS,
            input=merge_input(candidates),
            schema=MergeResult,
        )
        await record_usage(job, usage)
    merged = apply_merge(candidates, merge)[:MAX_FINAL_LABELS]
    await advance(job)

    await _save(job, niche, posts, merged)


async def _save(job: Job, niche: Niche, posts: list[Post], merged: list[MergedPoint]) -> None:
    """Replace this job's analysis so a re-run never leaves duplicates behind."""
    assert niche.id is not None and job.id is not None
    previous = await Analysis.find(Analysis.job_id == job.id).to_list()
    for old in previous:
        await PostTag.find(PostTag.analysis_id == old.id).delete()
        await old.delete()

    by_id = {p.id: p for p in posts}
    pain_points = []
    for m in merged:
        tagged = sorted((by_id[i] for i in m.post_ids), key=lambda p: p.score, reverse=True)
        pain_points.append(
            PainPoint(
                label=m.label,
                category=m.category,
                severity=m.severity,
                mentions=len(tagged),
                example_post_ids=[p.id for p in tagged[:EXAMPLES_PER_PAIN_POINT] if p.id],
            )
        )
    pain_points.sort(key=lambda p: p.mentions, reverse=True)

    analysis = await Analysis(
        niche_id=niche.id,
        job_id=job.id,
        model=get_settings().openai_model,
        post_count=len(posts),
        pain_points=pain_points,
    ).insert()

    tags = [
        PostTag(
            niche_id=niche.id,
            post_id=post_id,
            analysis_id=analysis.id,
            label=m.label,
            created_utc=by_id[post_id].created_utc,
        )
        for m in merged
        for post_id in m.post_ids
    ]
    if tags:
        await PostTag.insert_many(tags)
