from datetime import UTC, datetime, timedelta

from app.models import Job, Niche, Post, ThemeSnapshot
from app.services import themes
from app.services.themes import ThemeOut, ThemesResult
from tests.fakes import FakeOpenAI


async def seed(user, hours_old=(1, 2, 30)):
    niche = await Niche(user_id=user.id, name="n", subreddits=["SideProject"]).insert()
    job = await Job(user_id=user.id, niche_id=niche.id, kind="themes").insert()
    for i, h in enumerate(hours_old):
        await Post(
            niche_id=niche.id,
            reddit_id=f"p{i}",
            subreddit="SideProject",
            title=f"post {i}",
            created_utc=datetime.now(UTC) - timedelta(hours=h),
        ).insert()
    return niche, job


def answer(_schema, _text):
    return ThemesResult(
        themes=[
            ThemeOut(
                title="Launch fatigue", summary="People are burned out.", post_indices=[0, 1, 7]
            )
        ]
    )


async def test_themes_snapshot_uses_only_the_last_day(user_a):
    niche, job = await seed(user_a)
    client = FakeOpenAI(answer)
    await themes.run_themes(job, client)

    snapshot = await ThemeSnapshot.find_one(ThemeSnapshot.niche_id == niche.id)
    assert snapshot.date == datetime.now(UTC).date()
    assert [(t.title, t.post_count) for t in snapshot.themes] == [("Launch fatigue", 2)]
    # The 30-hour-old post was not sent to the model.
    assert "post 2" not in client.calls[0][1]
    assert (await Job.get(job.id)).input_tokens == 100


async def test_running_again_updates_the_same_day(user_a):
    niche, job = await seed(user_a)
    await themes.run_themes(job, FakeOpenAI(answer))
    await themes.run_themes(
        job,
        FakeOpenAI(
            lambda *_: ThemesResult(themes=[ThemeOut(title="New", summary="s", post_indices=[0])])
        ),
    )
    snapshots = await ThemeSnapshot.find(ThemeSnapshot.niche_id == niche.id).to_list()
    assert len(snapshots) == 1 and [t.title for t in snapshots[0].themes] == ["New"]


async def test_quiet_niche_skips_the_model(user_a):
    niche, job = await seed(user_a, hours_old=(48,))
    client = FakeOpenAI(answer)
    await themes.run_themes(job, client)
    assert client.calls == []
    assert (await ThemeSnapshot.find_one(ThemeSnapshot.niche_id == niche.id)).themes == []
