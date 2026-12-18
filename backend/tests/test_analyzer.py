from datetime import UTC, datetime, timedelta

import pytest

from app.models import Analysis, Job, Niche, Post, PostTag
from app.models.post import Comment
from app.services import analyzer
from app.services.analyzer import (
    BatchResult,
    MergedGroup,
    MergeResult,
    PainPointOut,
    apply_merge,
    combine_candidates,
    format_numbered,
)
from tests.fakes import FakeOpenAI


async def seed(user, count=3, **post_kwargs):
    niche = await Niche(user_id=user.id, name="n", subreddits=["SideProject"]).insert()
    job = await Job(user_id=user.id, niche_id=niche.id, kind="analyze").insert()
    posts = []
    for i in range(count):
        posts.append(
            await Post(
                niche_id=niche.id,
                reddit_id=f"p{i}",
                subreddit="SideProject",
                title=f"post {i}",
                score=i,
                created_utc=datetime.now(UTC) - timedelta(hours=i + 1),
                **post_kwargs,
            ).insert()
        )
    return niche, job, posts


def one_batch_answer(schema, _input):
    assert schema is BatchResult
    return BatchResult(
        pain_points=[
            PainPointOut(
                label="Slow onboarding", category="Frustration", severity=7, post_indices=[0, 1]
            ),
            PainPointOut(
                label="Too expensive", category="Cost", severity=4, post_indices=[1, 99, -1]
            ),
        ]
    )


async def test_analysis_is_saved_with_tags_and_usage(user_a):
    niche, job, _posts = await seed(user_a)
    client = FakeOpenAI(one_batch_answer)

    await analyzer.run_analysis(job, client)

    analysis = await Analysis.find_one(Analysis.niche_id == niche.id)
    assert analysis.post_count == 3 and analysis.job_id == job.id
    by_label = {p.label: p for p in analysis.pain_points}
    assert by_label["Slow onboarding"].mentions == 2
    assert by_label["Too expensive"].mentions == 1  # out-of-range indices were dropped
    assert [p.label for p in analysis.pain_points] == ["Slow onboarding", "Too expensive"]
    assert by_label["Slow onboarding"].severity == 7
    assert len(by_label["Slow onboarding"].example_post_ids) == 2

    tags = await PostTag.find(PostTag.analysis_id == analysis.id).to_list()
    assert sorted(t.label for t in tags) == ["Slow onboarding", "Slow onboarding", "Too expensive"]
    stored = {p.created_utc for p in await Post.find(Post.niche_id == niche.id).to_list()}
    assert {t.created_utc for t in tags} <= stored  # tags carry the post's own timestamp

    saved = await Job.get(job.id)
    assert saved.input_tokens == 100 and saved.output_tokens == 20
    assert saved.total == 2 and saved.progress == 2
    assert len(client.calls) == 1  # a single batch with few labels needs no merge call


async def test_rerunning_the_same_job_replaces_the_analysis(user_a):
    niche, job, _ = await seed(user_a)
    client = FakeOpenAI(one_batch_answer)
    await analyzer.run_analysis(job, client)
    await analyzer.run_analysis(job, client)

    assert await Analysis.find(Analysis.niche_id == niche.id).count() == 1
    assert await PostTag.find(PostTag.niche_id == niche.id).count() == 3


async def test_multiple_batches_are_merged(user_a, monkeypatch):
    monkeypatch.setattr(analyzer, "BATCH_SIZE", 2)
    niche, job, posts = await seed(user_a, count=4)

    def answer(schema, text):
        if schema is BatchResult:
            # Each batch finds the same problem under a different name.
            label = "Slow setup" if "post 0" in text else "Onboarding is slow"
            return BatchResult(
                pain_points=[
                    PainPointOut(
                        label=label, category="Frustration", severity=5, post_indices=[0, 1]
                    )
                ]
            )
        assert schema is MergeResult
        assert "Slow setup" in text and "Onboarding is slow" in text
        assert text.startswith("1. ") and "\n2. " in text  # numbered lines
        return MergeResult(
            groups=[
                MergedGroup(
                    label="Slow onboarding",
                    category="Frustration",
                    source_ids=[1, 2],
                )
            ]
        )

    client = FakeOpenAI(answer)
    await analyzer.run_analysis(job, client)

    analysis = await Analysis.find_one(Analysis.niche_id == niche.id)
    assert [(p.label, p.mentions) for p in analysis.pain_points] == [("Slow onboarding", 4)]
    assert len(client.calls) == 3
    assert (await Job.get(job.id)).input_tokens == 300


async def test_no_posts_gives_a_clear_error(user_a):
    niche = await Niche(user_id=user_a.id, name="n", subreddits=["SideProject"]).insert()
    job = await Job(user_id=user_a.id, niche_id=niche.id, kind="analyze").insert()
    with pytest.raises(ValueError, match="collect"):
        await analyzer.run_analysis(job, FakeOpenAI(one_batch_answer))


def test_apply_merge_sends_forgotten_labels_to_other_issues():
    cands = {
        "a": analyzer.Candidate("A", "Cost", 3, set()),
        "b": analyzer.Candidate("B", "Broken", 9, set()),
    }
    from beanie import PydanticObjectId

    cands["a"].post_ids = {PydanticObjectId()}
    cands["b"].post_ids = {PydanticObjectId(), PydanticObjectId()}
    merged = apply_merge(
        cands,
        MergeResult(groups=[MergedGroup(label="Money", category="Cost", source_ids=[1])]),
    )
    assert [(m.label, m.category, len(m.post_ids)) for m in merged] == [
        ("Other issues", "Other", 2),
        ("Money", "Cost", 1),
    ]


def test_identical_labels_across_batches_are_combined():
    from beanie import PydanticObjectId

    p1, p2 = PydanticObjectId(), PydanticObjectId()
    posts1 = [Post.model_construct(id=p1)]
    posts2 = [Post.model_construct(id=p2)]
    cands = combine_candidates(
        [
            (
                posts1,
                BatchResult(
                    pain_points=[
                        PainPointOut(label="Bugs", category="Broken", severity=3, post_indices=[0])
                    ]
                ),
            ),
            (
                posts2,
                BatchResult(
                    pain_points=[
                        PainPointOut(label="bugs", category="Broken", severity=8, post_indices=[0])
                    ]
                ),
            ),
        ]
    )
    assert len(cands) == 1
    only = next(iter(cands.values()))
    assert only.post_ids == {p1, p2} and only.severity == 8


def test_format_numbered_truncates_and_limits_comments():
    post = Post.model_construct(
        title="T",
        body="x" * 900,
        top_comments=[Comment(body=f"c{i}", score=1) for i in range(5)],
    )
    text = format_numbered([post, post])
    assert text.startswith("[0] T") and "[1] T" in text
    assert "x" * 500 in text and "x" * 501 not in text
    assert text.count("comment:") == 6


def test_a_mostly_unusable_merge_falls_back_to_the_unmerged_labels():
    from beanie import PydanticObjectId

    cands = {
        key: analyzer.Candidate(key.upper(), "Cost", 3, {PydanticObjectId()}) for key in "abcd"
    }
    # The model returned numbers that match nothing (e.g. it answered with its own numbering).
    bad = MergeResult(
        groups=[MergedGroup(label="Everything", category="Cost", source_ids=[91, 92])]
    )
    merged = apply_merge(cands, bad)
    assert sorted(m.label for m in merged) == ["A", "B", "C", "D"]  # not one 'Other issues' blob


def test_merge_input_numbers_each_candidate():
    cands = {
        "a": analyzer.Candidate("A", "Cost", 1, set()),
        "b": analyzer.Candidate("B", "Broken", 1, set()),
    }
    assert analyzer.merge_input(cands) == "1. A (Cost)\n2. B (Broken)"
